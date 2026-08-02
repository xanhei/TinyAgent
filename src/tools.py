import json
import os
import tempfile
import shutil

from src.client import stream_and_parse
from src.workflow import (
    safe_path, propose_task_completion, confirm_task_completion, request_help,
    run_command, read_file, write_file, finalize_scope, SESSION_DIR_NAME
)
from src.interaction import handle_write_file_user_interaction

# --- tool implementations ---
def list_directory(path="."):
    """List files and folders in a directory relative to the current project root."""
    full_path = safe_path(path)
    
    if not os.path.isdir(full_path):
        return {"error": f"Not a directory: {path}"}

    entries = []
    for entry in sorted(os.listdir(full_path)):
        # Exclude dotfiles and known temporary/dependency directories, including .tinyagent
        if entry.startswith(".") or entry in ("node_modules", "__pycache__", "venv", SESSION_DIR_NAME):
            continue
        entry_path = os.path.join(full_path, entry)
        entries.append(entry + ("/" if os.path.isdir(entry_path) else ""))
    return {"path": path, "entries": entries}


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
            "name": "request_help",
            "description": "Call this function when you are stuck and require guidance from the user. Only call this when you are truly stuck. Do not call if you are still able to develop or reason in a productive manner.",
            "parameters": {
                "type": "object",
                "properties": {},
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
            "name": "confirm_task_completion",
            "description": "Call this only after the user has proposed task completion and you agree that the task is complete. Do not call to propose completion yourself or if you are still developing the task.",
            "parameters": {
                "type": "object",
                "properties": {},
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
REFINE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "finalize_scope",
            "description": (
                "Call this once you and the user have enough clarity to begin work. "
                "Do not call this while there are still open questions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path to the file this task will modify"},
                    "scope_summary": {"type": "string", "description": "Concise description of what this task will accomplish"},
                },
                "required": ["path", "scope_summary"],
            },
        },
    },
]


TOOL_FUNCTIONS = {
    "list_directory": list_directory,
    "read_file": read_file,
    "write_file": write_file,
    "request_help": request_help,
    "propose_task_completion": propose_task_completion,
    "confirm_task_completion": confirm_task_completion,
    "run_command": run_command,
}
REFINE_TOOL_FUNCTIONS = {
    "finalize_scope": finalize_scope,
}
            

def _handle_task_completion_user_interaction(tool_call_id, assistant):
    """
    Handles user interaction when the AI proposes task completion.
    Allows user to accept, reject with feedback, or quit/revert.
    """
    while True:
        user_choice = input(f"{assistant}: The AI has proposed completing the task. Accept? (y[es] | n[o] | q[uit]/e[xit] | r[evert]): ").lower()
        if user_choice in ['y', 'yes']:
            return {"status": "accepted", "message": "User accepted task completion."}
        elif user_choice in ['n', 'no']:
            feedback = input("Please provide feedback on why you are rejecting completion: ")
            return {"status": "rejected", "message": f"User rejected task completion with feedback: {feedback}"}
        elif user_choice in ['q', 'quit', 'e', 'exit']:
            return {"status": "quit", "message": "User quit during task completion proposal."}
        elif user_choice in ['r', 'revert']:
            return {"status": "revert", "message": "User reverted during task completion proposal."}
        else:
            print("Invalid choice. Please enter 'y', 'n', 'q/e', or 'r'.")


def run_tool_loop(client, model, messages, task_messages, assistant="AI"):
    """
    Executes a single increment of the AI's task. This function runs until
    a final user decision (accept write_file, accept completion, revert, or exit)
    is made, or until the AI explicitly requests to end the turn.

    Args:
        client: The OpenAI client.
        model (str): The model name to use.
        messages (list): The list of messages for the current conversation.
        assistant (str): The name of the assistant for display purposes.

    Returns:
        tuple: (status, file_path, code_content)
               - status (str): "okay", "complete", "revert", or "exit".
               - file_path (str or None): Path of the file if 'okay' or 'complete', else None.
               - code_content (str or None): Content of the file if 'okay' or 'complete', else None.
    """
    last_modified_code = None
    res = None

    while not res:
        user_message = ""
        system_message = ""
        msg = stream_and_parse(client, model, messages + task_messages, TOOLS)
        if not msg.content and not msg.tool_calls:
            # Model might just send control characters or empty response occasionally, try again
            # Or this could be an indicator that the task is effectively stuck.
            print("AI provided an empty response. Continuing...")
            continue
        
        # Record the assistant's turn in the current messages list
        task_messages.append({
            "role": "assistant",
            "content": msg.content,
            "tool_calls": [{
                "id": tc.id,
                "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                "type": tc.type,
            } for tc in msg.tool_calls],
        })

        if msg.tool_calls:
            tool_messages_for_model = [] # Collect tool results
            
            for tc in msg.tool_calls:
                fn_name = tc.function.name
                args = json.loads(tc.function.arguments or "{}")

                if fn_name == "write_file":
                    # default message
                    tc_content = "Error with write - changes were automatically saved"

                    with tempfile.NamedTemporaryFile(delete=True, suffix=".tmp") as temp_file:
                        original = args["path"]
                        temp_path = temp_file.name
                        shutil.copy2(original, temp_path)

                        status, feedback = handle_write_file_user_interaction(
                            client, model, assistant, messages + task_messages,
                            original, args["content"], TOOLS
                        )

                        if status == "accept":
                            res = {"status": "okay", "path": original}
                            tc_content = "User accepted the write"
                        elif status == "edit":
                            path = original
                            res = {"status": "okay_with_edits", "path": original}
                            tc_content = "User accepted the write, but also applied some of their own changes"
                        elif status == "complete":
                            res = {"status": "complete", "path": None}
                            tc_content = "User accepted the write, and task was marked as complete"
                        elif status == "revert":
                            res = {"status": "revert", "path": None}
                            tc_content = "User rejected the write and decided to revert all changes"
                        elif status == "feedback":
                            shutil.copy2(temp_path, original)
                            user_message = feedback
                            system_message = (
                                "After reviewing your changes, the user has rejected your proposal and restored "
                                f"the original file to {original}. Make a concise acknoledgement of their "
                                "feedback. Then if the feedback is faulty, explain how to the user and use the "
                                "'request_help' tool to ask the user to refine their feedback. Otherwise, use it "
                                "to revise your approach, and start working again on this proposal. Remember to "
                                "stay within the scope of the task, and if you need to regather the file "
                                "contents or other context, use the 'read_file' tool.\n"
                            )
                            tc_content = "User rejected the write, but offered feedback to help refine the next try"
                        else:
                            shutil.copy2(temp_path, original)
                            system_message = (
                                "After reviewing your changes, the user rejected your proposal and "
                                "restored the original file, but they have no feedback to offer. Use the "
                                f"'read_file' tool on {original} and other relevant file to regather "
                                "context. If you are unable to come up with meaningfully different code, "
                                "you may propose the same changes alongside a question about what they "
                                "want to do differently. Make sure your next proposal stays within the "
                                "scope of the task.\n"
                            )
                            tc_content = "User rejected the write with no feedback"
                        
                    # store tool result
                    tool_messages_for_model.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": tc_content,
                    })

                elif fn_name == "propose_task_completion":
                    user_response = _handle_task_completion_user_interaction(tc.id, assistant)
                    tool_messages_for_model.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(user_response),
                    })

                    if user_response["status"] == "accepted":
                        # If user accepts completion, set up res for return after loop exits
                        res = {"status": "complete", "path": None}
                    elif user_response["status"] == "rejected":
                        # User rejected, AI needs to process feedback
                        user_message = (
                            "I do not agree that the task is complete. These are my thoughts on "
                            f"the state of the task: '{user_response["message"]}'\n\n Consider my "
                            "feedback and how it affects the task. If you still believe the task "
                            "is complete, explain why and use the 'propose_task_completion' again. "
                            "Otherwise, use this feedback to continue working on the task in.\n "
                        )
                    elif user_response["status"] == "quit":
                        res = {"status": "exit", "path": None}
                    elif user_response["status"] == "revert":
                        res = {"status": "revert", "path": None}

                elif fn_name == "request_help":
                    tool_messages_for_model.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": "Requesting help so that I can continue",
                    })
                    user_message = input(
                        f"{assistant}: I am currently unsure of what to do. I require "
                        "guidance about what you want in this task/increment to continue "
                        "working (Enter guidance): "
                    )

                else:
                    # Execute other tools (list_directory, read_file, run_command) directly
                    fn = TOOL_FUNCTIONS.get(fn_name)
                    result = fn(**args) if fn else {"error": f"Unknown tool {fn_name}"}
                    tool_messages_for_model.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result),
                    })
                    # print(f"  [tool result] {json.dumps(result)}")
            
            # Append all collected tool messages to the main messages list
            task_messages.extend(tool_messages_for_model)
            if user_message:
                task_messages.append({"role": "user", "content": user_message})
            if system_message:
                task_messages.append({"role": "system", "content": system_message})
            # AI made tool calls, and none of them resulted in a terminal state (write_file accepted, complete, revert, exit)
            # So, the AI should continue its thought process in the next iteration.
            continue
        
        # If no tool calls, it's a direct text response from the AI.
        # The AI is either thinking, asking a question, or already provided its response.
        # We need to let the AI continue its conversation within this increment until a tool call or a terminal state.
        # The AI's content has already been appended to messages during stream_and_parse and messages.append above.
        # If the AI produces content, it can be seen as an interim step.
        # We keep looping to give the AI more turns until it produces a relevant tool call.
        print(f"{assistant}: {msg.content}\n") # Echo AI's thought to the user (if any content)
        if not msg.content:
            # If there's no content and no tool calls, the AI might be stuck or out of ideas.
            print("AI provided no content or tool calls. This might indicate it's stuck. Continuing...")

            help_message = (
                "If you are stuck, use the 'read_file' tool on relevant files to regather "
                "context. You may also review past messages to better understand how far we "
                "have progressed through the task. If you are still stuck after these "
                "actions, you should call the 'request_help' tool so that the user can give "
                "you guidance.\n"
            )
            task_messages.append({"role": "system", "content": help_message})
    
    return res["status"], res["path"]
