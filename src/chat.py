from src.tools import run_tool_loop

def run_chat_loop(client, model, assistant):
    """Interactive terminal chat loop with streaming responses."""
    SYSTEM_PROMPT = (
        "You are a coding assistant with read-only access to a codebase via the "
        "list_directory and read_file tools. Use them to explore and understand "
        "the project before answering questions about it."
    )

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    while True:
        user_input = input("You: ")
        if user_input.lower() in ("quit", "exit"):
            break

        messages.append({"role": "user",  "content": user_input })
        reply = run_tool_loop(client, model, messages)
        print(f"\n{assistant}: {reply}\n")
