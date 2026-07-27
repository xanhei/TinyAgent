import os
import json

# --- root directory setup ---
ROOT_DIR = os.path.abspath(os.getcwd())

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
            for tc in msg.tool_calls:
                fn_name = tc.function.name
                args = json.loads(tc.function.arguments or "{}")
                print(f"  [tool call] {fn_name}({args})")
                fn = TOOL_FUNCTIONS.get(fn_name)
                result = fn(**args) if fn else {"error": f"Unknown tool {fn_name}"}
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result),
                })
            continue  # loop again so the model can use the tool results

        # no tool calls -> final answer
        messages.append({"role": "assistant", "content": msg.content})
        return msg.content
