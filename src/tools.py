import os
import json
import difflib

# --- root directory setup ---
ROOT_DIR = os.path.abspath(os.getcwd())

def generate_diff(old_content, new_content, file_path=""):
    """Generates a unified diff between old and new content."""
    old_lines = old_content.splitlines(keepends=True)
    new_lines = new_content.splitlines(keepends=True)
    return "".join(difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{file_path}", tofile=f"b/{file_path}"))

def safe_path(rel_path):
    """Resolve a path relative to ROOT_DIR and ensure it doesn't escape it."""
    full_path = os.path.abspath(os.path.join(ROOT_DIR, rel_path))
    if not full_path.startswith(ROOT_DIR):
        raise ValueError(f"Path '{rel_path}' escapes the project root.")
    return full_path


# --- tool implementations ---
def list_directory(path="."):
    full_path = safe_path(path)
    if not os.path.isdir(full_path):
        return {"error": f"Not a directory: {path}"}
    entries = []
    for entry in sorted(os.listdir(full_path)):
        if entry.startswith(".") or entry in ("node_modules", "__pycache__", "venv"):
            continue
        entry_path = os.path.join(full_path, entry)
        entries.append(entry + ("/" if os.path.isdir(entry_path) else ""))
    return {"path": path, "entries": entries}

def read_file(path):
    full_path = safe_path(path)
    if not os.path.isfile(full_path):
        return {"error": f"Not a file: {path}"}
    try:
        with open(full_path, "r", encoding="utf-8") as f:
            content = f.read()
        return {"path": path, "content": content}
    except UnicodeDecodeError:
        return {"error": f"Cannot read binary file: {path}"}

def write_file(path, content):
    """Write content to a file relative to the project root."""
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
            "description": "List files and folders in a directory relative to the project root.",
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
            "description": "Read the contents of a file relative to the project root.",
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
            "description": "Write content to a file relative to the project root. This will overwrite the file if it already exists.",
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
]

TOOL_FUNCTIONS = {
    "list_directory": list_directory,
    "read_file": read_file,
    "write_file": write_file,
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
                    # Attempt to read the file's current content for diffing
                    read_result = read_file(path_to_write)
                    if not read_result.get("error"):
                        old_content = read_result.get("content", "")
                    else:
                        # If file doesn't exist, old_content remains empty, which is fine for diff
                        print(f"Note: {path_to_write} does not exist or could not be read. Proceeding with creation/full write.")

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

                    # Await user approval
                    user_feedback = input("Apply this change? (yes/no): ").lower()
                    if user_feedback == "yes":
                        # Execute the actual write_file if approved
                        actual_result = write_file(path_to_write, content_to_write)
                        tool_messages_for_model.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps({"status": "success", "message": f"File {path_to_write} written successfully."}),
                        })
                        print(f"  [tool result] File {path_to_write} written.")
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
