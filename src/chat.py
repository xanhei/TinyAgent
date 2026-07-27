from src.tools import run_tool_loop

def run_chat_loop(client, model, assistant):
    """Interactive terminal chat loop with streaming responses."""
    SYSTEM_PROMPT = (
        "You are a coding assistant with access to a codebase via the "
        "list_directory, read_file, and write_file tools. "
        "Use them to explore, understand, and propose changes to the project. "
        "When you are asked to make a change, use the write_file tool to modify the code."
    )

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    while True:
        user_input = input("You: ")
        if user_input.lower() in ("quit", "exit"):
            break

        messages.append({"role": "user",  "content": user_input })
        reply = run_tool_loop(client, model, messages)
        print(f"\n{assistant}: {reply}\n")
