import os
import shutil
from src.tools import run_tool_loop
from src.workflow import SESSION_DIR, MAIN_ROOT_DIR, delete_session_dir

def run_chat_loop(client, model, assistant):
    """Interactive terminal chat loop with streaming responses."""
    SYSTEM_PROMPT = (
        "You are a coding assistant with access to a codebase via the "
        "list_directory, read_file, and write_file tools. "
        "Use them to explore, understand, and propose changes to the project. "
        "When you are asked to make a change, use the write_file tool to modify the code. "
        "Limit your `write_file` changes to approximately 20-30 lines of code at a time. "
        "After using `write_file`, indicate that you are done with this increment and await feedback. "
        "Break down larger tasks into smaller, self-contained `write_file` calls. "
        "First, use `list_directory` to explore the codebase. Then, use `read_file` "
        "on relevant files to gather context. If you cannot find relevant information, "
        "or are unsure about the task, require more information, or need clarification, "
        "please ask a concise clarifying question from the user to be pointed in the right direction. "
        "Avoid making assumptions or proceeding blindly when in doubt."
    )

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    # Backup initial project files to the session directory
    # This acts as an undo log for the start of the session.
    print(f"Backing up initial project state to: {SESSION_DIR}")
    # Populate SESSION_DIR only if it's empty (or doesn't exist yet)
    if not os.path.exists(SESSION_DIR) or not os.listdir(SESSION_DIR):
        for root, dirs, files in os.walk(MAIN_ROOT_DIR):
            # Skip the .codex directory itself
            if ".codex" in dirs:
                dirs.remove(".codex") # Don't traverse .codex

            # Construct the relative path from MAIN_ROOT_DIR
            relative_path = os.path.relpath(root, MAIN_ROOT_DIR)
            
            # Define target path in SESSION_DIR for backup
            if relative_path == ".":
                target_root = SESSION_DIR
            else:
                target_root = os.path.join(SESSION_DIR, relative_path)
            
            os.makedirs(target_root, exist_ok=True)

            for file in files:
                if file.startswith("."): # Skip hidden files
                    continue
                # Define files to always skip backing up
                # main.py and other non-code files that are part of the assistant's own
                # internal structure rather than the user's project, or large system files.
                if file in ["main.py", "poetry.lock", "pyproject.toml", "README.md"]:
                     continue
                
                # Skip python virtual environments
                if "venv" in root.split(os.sep): 
                    continue

                # Skip contents of .git directory
                if ".git" in root.split(os.sep):
                    continue
                
                shutil.copy2(os.path.join(root, file), os.path.join(target_root, file))

    try:
        while True:
            user_input = input("You: ")
            if user_input.lower() in ("quit", "exit"):
                break

            messages.append({"role": "user",  "content": user_input })
            reply = run_tool_loop(client, model, messages, assistant=assistant) # Pass assistant name
            print(f"\n{assistant}: {reply}\n")
    finally:
        delete_session_dir()
