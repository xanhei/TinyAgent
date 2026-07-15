from openai import OpenAI
import os
import sys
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
]

TOOL_FUNCTIONS = {
    "list_directory": list_directory,
    "read_file": read_file,
}

# --- model setup ---

model = "google/gemini-2.5-flash"
assistant = "Gemini"

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"]
)

SYSTEM_PROMPT = (
    "You are a coding assistant with read-only access to a codebase via the "
    "list_directory and read_file tools. Use them to explore and understand "
    "the project before answering questions about it."
)

messages = [{"role": "system", "content": SYSTEM_PROMPT}]

def run_tool_loop():
    """Handles back-and-forth tool calls until the model produces a final text reply."""
    while True:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=TOOLS,
        )
        msg = response.choices[0].message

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

# --- chat loop ---
def run():
    while True:
        user_input = input("You: ")
        if user_input.lower() in ("quit", "exit"):
            break

        messages.append({"role": "user", "content": user_input})
        reply = run_tool_loop()
        print(f"\n{assistant}: {reply}\n")

# --- main ---
# if len(sys.argv) < 2:
#     print("Usage: python main.py [1|2] (for Gemini Flash 2.5 or Claude Sonnet 4)")
#     sys.exit(1)

# choice = sys.argv[1]
# if choice not in MODEL_MAP:
#     print("Invalid choice. Use 1 or 2.")
#     sys.exit(1)

print(f"Using model: {model}")
print(f"Project root: {ROOT_DIR}\n")
run()
