import json
import os # Keep os for os.path.join

from src.workflow import generate_diff, safe_path, MAIN_ROOT_DIR, revert_all_changes, propose_task_completion, linter
from src.interaction import _handle_write_file_user_interaction # Import the new function

# --- tool implementations ---
def list_directory(path="."):
    """List files and folders in a directory relative to the current project root."""
    full_path = safe_path(path)
    
    if not os.path.isdir(full_path):
        return {"error": f"Not a directory: {path}"}

    entries = []
    for entry in sorted(os.listdir(full_path)):
        if entry.startswith(".") or entry in ("node_modules", "__pycache__", "venv", ".codex"): # Exclude .codex
            continue
        entry_path = os.path.join(full_path, entry)
        entries.append(entry + ("/" if os.path.isdir(entry_path) else ""))
    return {"path": path, "entries": entries}

def read_file(path):
    """Read the contents of a file relative to the current project root."""
    full_path = safe_path(path)

    if not os.path.isfile(full_path):
        return {"error": f"Not a file: {path}"}
    try:
        with open(full_path, "r", encoding="utf-8") as f:
            content = f.read()
        return {"path": path, "content": content}
    except UnicodeDecodeError:
        return {"error": f"Cannot read binary file: {path}"}
    except Exception as e:
        return {"error": f"Failed to read file {path}: {str(e)}"}

def write_file(path, content):
    """Write content to a file relative to the current project root."""
    full_path = safe_path(path)
    try:
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)
        return {"path": path, "status": "success"}
    except Exception as e:
        return {"error": f"Failed to write file {path}: {str(e)}"}


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List files and folders in a directory relative to the current project root.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path, default is '.'"}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the contents of a file relative to the current project root.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path to the file"}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write content to a file relative to the current project root. This will overwrite the file if it already exists.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path to the file"},
                    "content": {"type": "string", "description": "The content to write to the file"}
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "revert_all_changes",
            "description": "Reverts all changes made during the session by restoring files from the initial session backup. Use this to discard all work for the current session.",
            "parameters": {
                "type": "object",
                "properties": {}, # No parameters needed for this function
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_task_completion",
            "description": "Call this when you believe the current task assigned by the user is complete and you are awaiting final confirmation. Do not call this if you are waiting for more information or further instructions.",
            "parameters": {
                "type": "object",
                "properties": {}, # No parameters needed for this function
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Run a shell command and return its standard output and standard error.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "The shell command to execute."}
                },
                "required": ["command"],
            },
        },
    },
]

# --- new tool implementation ---
def run_command(command: str):
    """
    Executes a shell command and captures its stdout and stderr.
    This tool should be used carefully as it allows execution of arbitrary commands.
    """
    import subprocess
    try:
        # Using subprocess.run for better control and capturing output
        # For simplicity, let's assume `sh` is available or similar shell.
        # This will need to be robust based on the execution environment.
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True, # Decode stdout/stderr as text
            cwd=MAIN_ROOT_DIR, # Run commands from the project root
            check=True # Raise an exception for non-zero exit codes
        )
        return {
            "success": True,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
    except subprocess.CalledProcessError as e:
        return {
            "success": False,
            "stdout": e.stdout,
            "stderr": e.stderr,
            "error": f"Command failed with exit code {e.returncode}"
        }
    except Exception as e:
        return {
            "success": False,
            "stdout": "",
            "stderr": str(e),
            "error": f"Failed to execute command: {str(e)}"
        }

TOOL_FUNCTIONS = {
    "list_directory": list_directory,
    "read_file": read_file,
    "write_file": write_file,
    "revert_all_changes": revert_all_changes,
    "propose_task_completion": propose_task_completion,
    "run_command": run_command, # Add the new tool
}

# main tool loop
def run_tool_loop(client, model, messages, assistant="AI"): # Added 'assistant' parameter
    """Handles back-and-forth tool calls until the model produces a final text reply."""
    while True:
        # Instead of directly calling client.chat.completions.create,
        # we'll use a streaming approach for better UX with write_file
        stream = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=TOOLS,
            stream=True, # Enable streaming
        )

        msg = next(stream).choices[0].message
        full_content = ""
        tool_calls = []

        # Process the initial message and stream subsequent chunks
        if msg.tool_calls:
            tool_calls.extend(msg.tool_calls)
        if msg.content:
            full_content += msg.content if msg.content else ""

        for chunk in stream:
            delta = chunk.choices[0].delta
            if delta.tool_calls:
                # Aggregate tool calls
                for new_tc in delta.tool_calls:
                    if new_tc.index is not None and new_tc.index < len(tool_calls):
                        # Append to existing tool_call
                        if new_tc.function.name:
                            tool_calls[new_tc.index].function.name += new_tc.function.name
                        if new_tc.function.arguments:
                            tool_calls[new_tc.index].function.arguments += new_tc.function.arguments
                    else:
                        tool_calls.append(new_tc)
            if delta.content:
                full_content += delta.content

        # Reconstruct the message object with aggregated content and tool calls
        msg.content = full_content
        msg.tool_calls = tool_calls

        if msg.tool_calls:
            # record the assistant's tool-call turn
            messages.append({
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
            })

            # This will store tool messages that will be appended to `messages` later
            # once the user feedback loop for write_file is complete.
            tool_messages_for_model = []

            for tc in msg.tool_calls:
                fn_name = tc.function.name
                args = json.loads(tc.function.arguments or "{}")

                print(f"\n  [tool call] {fn_name}({args})\n")

                if fn_name == "write_file":
                    # Delegate user interaction to helper function
                    tool_response_content = _handle_write_file_user_interaction(
                        client, model, assistant, tc.id, args["path"], args["content"]
                    )
                    tool_messages_for_model.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(tool_response_content),
                    })
                    # If write_file returned with lint errors, we must tell the model to fix it.
                    # If write_file returned with lint errors, we must tell the model to fix it in a loop.
                    lint_attempts = 0
                    MAX_LINT_ATTEMPTS = 3 # Define a maximum number of attempts for the AI to fix linting errors
                    current_content_to_lint = args["content"] # Start with the content AI proposed
                    current_path_to_lint = args["path"]

                    while tool_response_content.get("status") == "applied_with_lint_errors" and lint_attempts < MAX_LINT_ATTEMPTS:
                        lint_attempts += 1
                        print(f"  [Linting Attempt {lint_attempts}/{MAX_LINT_ATTEMPTS}] AI is trying to fix linting errors.")
                        
                        lint_feedback_message = {
                            "role": "user", # Add as user message for AI to process this as a task
                            "content": f"The `write_file` operation on `{current_path_to_lint}` resulted in linting errors. "
                                       f"The user has approved writing the file, but the code does not pass linting. "
                                       f"You MUST use `write_file` to fix these linting errors. Output:\n"
                                       f"{tool_response_content['message']}" # Contains the detailed linting output
                        }
                        
                        # Temporarily add the lint feedback to messages for the AI to react
                        # and then generate a new tool call to fix it.
                        lint_correction_messages = messages + [lint_feedback_message]
                        
                        # The AI should now make a tool call to fix the linting errors
                        print("\nAI is attempting to fix linting errors...\n")
                        lint_fix_stream = client.chat.completions.create(
                            model=model,
                            messages=lint_correction_messages,
                            tools=TOOLS,
                            stream=True,
                        )

                        lint_fix_msg = next(lint_fix_stream).choices[0].message
                        lint_fix_tool_calls = []
                        for chunk in lint_fix_stream:
                            delta = chunk.choices[0].delta
                            if delta.tool_calls:
                                for new_tc in delta.tool_calls:
                                    if new_tc.index is not None and new_tc.index < len(lint_fix_tool_calls):
                                        if new_tc.function.name:
                                            lint_fix_tool_calls[new_tc.index].function.name += new_tc.function.name
                                        if new_tc.function.arguments:
                                            lint_fix_tool_calls[new_tc.index].function.arguments += new_tc.function.arguments
                                    else:
                                        lint_fix_tool_calls.append(new_tc)

                        lint_fix_msg.tool_calls = lint_fix_tool_calls

                        # Expecting a write_file tool call to fix linting
                        if lint_fix_msg.tool_calls:
                            correction_tool_call = lint_fix_msg.tool_calls[0] # Assuming first tool call is the fix
                            if correction_tool_call.function.name == "write_file":
                                correction_args = json.loads(correction_tool_call.function.arguments or "{}")
                                if correction_args.get("path") != current_path_to_lint:
                                     print(f"  [Error] AI attempted to write to {correction_args.get('path')} instead of {current_path_to_lint} during lint fix. Retrying.")
                                     # Force it to retry against the original file
                                     tool_response_content["status"] = "applied_with_lint_errors" 
                                     tool_response_content["message"] = "AI tried to write to wrong file. Please try again to fix linting in the original file."
                                     continue # Continue inner loop for lint fix attempts


                                current_content_to_lint = correction_args["content"] # Update content for next lint check
                                
                                # This time, don't ask for user approval, just apply and re-lint
                                print(f"\n  [tool call] AI fixing lint in {current_path_to_lint}...\n")
                                actual_fix_result = write_file(current_path_to_lint, current_content_to_lint)
                                if actual_fix_result.get("error"):
                                    print(f"  [tool result] Error applying lint fix: {actual_fix_result['error']}")
                                    tool_response_content["status"] = "applied_with_lint_errors" # Keep looping
                                    tool_response_content["message"] = f"Error applying fix: {actual_fix_result['error']}"
                                else:
                                    print(f"  [tool result] Lint fix applied to {current_path_to_lint}. Re-running linter.")
                                    tool_response_content = linter(current_path_to_lint) # Re-lint with new content
                                
                            else:
                                print(f"  [Error] AI called {correction_tool_call.function.name} instead of write_file to fix linting. Retrying.")
                                tool_response_content["status"] = "applied_with_lint_errors" # Keep looping
                                tool_response_content["message"] = "AI called incorrect tool for lint fix."
                        else:
                            print(f"  [Error] AI did not make a tool call to fix linting. Giving up on lint fix for this pass.")
                            tool_response_content["status"] = "lint_fix_failed" # Break out of linting loop


                    # After the linting loop (either passed or max attempts reached)
                    if tool_response_content.get("status") == "applied_with_lint_errors":
                        print(f"  [Linter] Max linting attempts reached for {current_path_to_lint}. Still has errors.")
                        # Append the final result to model in case it needs to know it still has errors
                        messages.append({
                            "role": "system",
                            "content": f"Attempted to fix linting errors in `{current_path_to_lint}` "
                                       f"but failed after {MAX_LINT_ATTEMPTS} attempts. Remaining errors:\n"
                                       f"{tool_response_content['message']}" # Final error message
                        })
                    elif tool_response_content.get("status") == "lint_fix_failed":
                         messages.append({
                            "role": "system",
                            "content": f"AI failed to make a tool call to fix linting errors in `{current_path_to_lint}`."
                        })
                    else: # Linting passed successfully after a fix or initially
                        messages.append({
                            "role": "system",
                            "content": f"Linting successfully passed for `{current_path_to_lint}`."
                        })


                else:
                    # Execute other tools directly as before
                    fn = TOOL_FUNCTIONS.get(fn_name)
                    result = fn(**args) if fn else {"error": f"Unknown tool {fn_name}"}
                    tool_messages_for_model.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result),
                    })
                    print(f"  [tool result] {json.dumps(result)}")
        
            # Now append all collected tool messages to the main messages list
            messages.extend(tool_messages_for_model)
            continue  # loop again so the model can use the tool results

        # no tool calls -> final answer
        messages.append({"role": "assistant", "content": msg.content})
        return msg.content # Returns the final text reply from the model
