import os
import json
import difflib
import uuid
import shutil

# --- root directory setup ---
MAIN_ROOT_DIR = os.path.abspath(os.getcwd())
SESSION_ID = str(uuid.uuid4()) # Unique ID for the current session
SESSION_DIR_NAME = os.path.join(".codex", SESSION_ID) # Relative path for display
SESSION_DIR = os.path.join(MAIN_ROOT_DIR, SESSION_DIR_NAME)
ROOT_DIR = MAIN_ROOT_DIR # All operations will now default to the main project directory

# Create the session backup directory if it doesn't exist
os.makedirs(SESSION_DIR, exist_ok=True)


def generate_diff(old_content, new_content, file_path=""):
    """
    Generates a unified diff between old and new content,
    adjusting file_path for display relative to the main project root.
    """
    old_lines = old_content.splitlines(keepends=True)
    new_lines = new_content.splitlines(keepends=True)
    return "".join(difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{file_path}", tofile=f"b/{file_path}"))

def safe_path(rel_path, base_dir=ROOT_DIR):
    """
    Resolve a path relative to a base_dir and ensure it doesn't escape the MAIN_ROOT_DIR.
    """
    full_path = os.path.abspath(os.path.join(base_dir, rel_path))
    if not full_path.startswith(MAIN_ROOT_DIR):
        raise ValueError(f"Path '{rel_path}' escapes the main project root: {full_path}")
    return full_path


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

def delete_session_dir():
    """Deletes the temporary session directory and all its contents."""
    if os.path.exists(SESSION_DIR) and SESSION_DIR.startswith(os.path.join(MAIN_ROOT_DIR, ".codex")):
        print(f"Deleting session backup directory: {SESSION_DIR}")
        shutil.rmtree(SESSION_DIR)
    else:
        print("Skipping session backup directory deletion: Path is not valid or safe.")

def revert_all_changes():
    """
    Reverts all changes made during the session by copying original files from SESSION_DIR
    back to MAIN_ROOT_DIR.
    """
    reverted_files = []
    errors = []

    for root, _, files in os.walk(SESSION_DIR):
        for file in files:
            backup_full_path = os.path.join(root, file)
            # Construct the relative path from SESSION_DIR
            relative_path = os.path.relpath(backup_full_path, SESSION_DIR)
            main_root_full_path = os.path.join(MAIN_ROOT_DIR, relative_path)

            try:
                # Ensure the target directory exists in MAIN_ROOT_DIR
                os.makedirs(os.path.dirname(main_root_full_path), exist_ok=True)
                shutil.copy2(backup_full_path, main_root_full_path)
                reverted_files.append(relative_path)
            except Exception as e:
                errors.append(f"Failed to revert {relative_path}: {str(e)}")
    
    # After reverting, delete any new files created in MAIN_ROOT_DIR that weren't in initial backup
    # This is a bit more complex and might need separate tracking of created files.
    # For now, this just reverts existing files.

    if errors:
        return {"status": "error", "message": "Some files failed to revert.", "details": errors, "reverted_files": reverted_files}
    
    return {"status": "success", "message": "All changes reverted successfully to session start.", "reverted_files": reverted_files}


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
]

TOOL_FUNCTIONS = {
    "list_directory": list_directory,
    "read_file": read_file,
    "write_file": write_file,
    "revert_all_changes": revert_all_changes,
}


# main tool loop
def run_tool_loop(client, model, messages):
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
                    path_to_write = args["path"]
                    content_to_write = args["content"]
                
                    old_content = ""
                    # Always read current content of the actual file for diffing
                    current_file_read_result = read_file(path_to_write)
                    if not current_file_read_result.get("error"):
                        old_content = current_file_read_result.get("content", "")
                    # else: old_content remains empty, meaning file doesn't exist yet

                    # Generate and display diff
                    diff_output = generate_diff(old_content, content_to_write, path_to_write)
                    if diff_output:
                        print("--- Proposed Change (Diff) ---")
                        print(diff_output)
                        print("----------------------------")
                    else:
                        if old_content == "":
                            print(f"File {path_to_write} will be created with provided content.")
                        else:
                            print(f"No effective change for {path_to_write} (content is identical).")

                    # Await user approval to apply the changes directly
                    user_feedback = input("Apply this change? (yes/no/edit): ").lower() # Offer edit option
                    if user_feedback == "yes":
                        # Write directly to the actual file
                        actual_result = write_file(path_to_write, content_to_write)
                        tool_messages_for_model.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps({"status": "applied", "message": f"File {path_to_write} written successfully."}),
                        })
                        print(f"  [tool result] File {path_to_write} written.")
                    elif user_feedback == "edit":
                        tool_messages_for_model.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps({"status": "edit_requested", "message": f"User requested to manually edit {path_to_write}."}),
                        })
                        print(f"  [tool result] User will manually edit {path_to_write}.")
                        # Instructions for user about how to edit the file:
                        print(f"Please edit the file '{os.path.join(MAIN_ROOT_DIR, path_to_write)}' then type 'continue' to resume.")
                        # This will pause the chat and wait for user to manually edit and then type 'continue'
                        input("Press Enter to continue after editing the file...") # Placeholder for better synchronization
                    else:
                        tool_messages_for_model.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps({"status": "rejected", "message": "User rejected the file write."}),
                        })
                        print(f"  [tool result] File write to {path_to_write} rejected by user.")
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
        return msg.content
