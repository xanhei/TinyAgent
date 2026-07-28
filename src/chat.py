import os
import shutil
from src.tools import run_tool_loop
from src.workflow import SESSION_DIR, MAIN_ROOT_DIR, delete_session_dir, SESSION_ID

def run_chat_loop(client, model, assistant):
    """Interactive terminal chat loop with streaming responses and without history management."""
    
    print("--- Welcome to the TinyAgent AI Assistant ---")
    
    # No history loading, always start fresh.
    messages = []

    while True: # Outer loop to allow starting a new task after completion/exit
        SYSTEM_PROMPT = (
            "You are a coding assistant with access to a codebase via the "
            "list_directory, read_file, and write_file tools. "
            "Use them to explore, understand, and propose changes to the project. "
            "You have access to a `run_command` tool, which can execute shell commands. "
            "Specifically, you are capable of running `flake8` if explicitly instructed by the user, however, "
            "all code you write must be syntactically correct and pass linting checks at every iteration. "
            "Even for incomplete functions, ensure they are temporarily runnable and lint-clean by adding "
            "placeholders like `return None` or empty blocks if necessary. "
            "When performing `write_file` operations, limit your changes to one logical unit at a time, "
            "typically affecting only one specific function or a small, related block of code, "
            "and ideally no more than approximately 20-30 lines. "
            "After performing a `write_file` operation for a specific sub-task, explicitly state what you have done "
            "and indicate that you are awaiting user feedback or further instructions FOR THAT SPECIFIC SUB-TASK "
            "before proceeding to other parts of the code or other functions. "
            "Break down larger tasks into smaller, self-contained `write_file` calls, and address them sequentially. "
            "First, use `list_directory` to explore the codebase. Then, use `read_file` "
            "on relevant files to gather context. If you cannot find relevant information, "
            "or are unsure about the task, require more information, or need clarification, "
            "please ask a concise clarifying question from the user to be pointed in the right direction. "
            "Avoid making assumptions or proceeding blindly when in doubt. "
            "When proposing `write_file` changes, strictly confine your modifications to the specified function or area of code that is the direct subject of the request. "
            "Do NOT add comments, formatting changes, or other alterations to unrelated parts of the file or other functions. "
            "When the user provides feedback on proposed `write_file` changes, your primary goal is to either: "
            "1. Acknowledge and confirm understanding, stating you will apply the change in the next `write_file` increment. "
            "2. If unsure, ask a concise clarifying question to reach a consensus with the user. "
            "Do NOT provide lengthy explanations or delve into details about how to make the changes; instead, focus on confirming understanding or clarifying. "
            "Once a consensus is reached, your primary goal becomes to incorporate that feedback by making actual code modifications using `write_file`. "
            "Once you believe the task is complete and all requested changes have been made, "
            "call the `propose_task_completion` tool to signal task completion and await user confirmation."
            "\n"
            "When you respond with a question or explanation, ensure your output is concise, clear, direct, and free of any meta-instructions, formatting rules for me, or internal thought processes. Just provide the answer or question relevant to the ongoing task."
        )

        messages = [{"role": "system", "content": SYSTEM_PROMPT}]

        # --- Task Completion State Management ---
        task_completion_status = "task_pending" 
        task_completed = False # Flag to exit the inner task loop

        # Backup initial project files to the session directory
        print(f"\n--- Starting New Task Session (ID: {SESSION_ID}) ---")
        if os.path.exists(SESSION_DIR):
            shutil.rmtree(SESSION_DIR) 
        os.makedirs(SESSION_DIR, exist_ok=True) 

        for root, dirs, files in os.walk(MAIN_ROOT_DIR):
            if ".codex" in dirs:
                dirs.remove(".codex")
            relative_path = os.path.relpath(root, MAIN_ROOT_DIR)
            target_root = os.path.join(SESSION_DIR, relative_path) if relative_path != "." else SESSION_DIR
            os.makedirs(target_root, exist_ok=True)
            for file in files:
                if file.startswith("."):
                    continue
                if file in ["main.py", "poetry.lock", "pyproject.toml", "README.md"]:
                     continue
                if "venv" in root.split(os.sep): 
                    continue
                if ".git" in root.split(os.sep):
                    continue
                shutil.copy2(os.path.join(root, file), os.path.join(target_root, file))

        try:
            while not task_completed: # Inner loop for single task execution
                user_input = input("You: ")
                if user_input.lower() in ("quit", "exit"):
                    task_completed = True 
                    break
                
                # --- Handle /complete command ---
                if user_input.lower() == "/complete":
                    if task_completion_status == "task_pending":
                        task_completion_status = "completion_proposed_by_user"
                        print("\nUser proposed task completion. The agent will summarize or ask for confirmation. Type '/complete' again to finalize.\n")
                        messages.append({"role": "user", "content": "The user has indicated they believe the task is complete. Please provide any final summary or ask for confirmation to finalize."})
                    elif task_completion_status in ["completion_proposed_by_user", "completion_proposed_by_agent"]:
                        task_completion_status = "task_finalized"
                        task_completed = True
                        print("\nTask finalized by user. All current changes are accepted. Starting a new task session.\n")
                        break # Exit the inner loop immediately after finalizing
                    else:
                        print("Invalid state for /complete command. Please wait for agent's response or propose completion.")
                        continue # Skip to next loop iteration
                # Initial exploration: instruct the AI to list the directory at the start of a new task
                if len(messages) == 1 and messages[0]["role"] == "system": # Only for the first turn of a new session
                    messages.append({"role": "user", "content": "Please start by using the `list_directory` tool to explore the project structure."})

                # --- Handle /revert command also at initial input ---
                if user_input.lower() == "/revert":
                    print("\nUser requested to revert all changes made during this session.")
                    messages.append({"role": "user", "content": "The user has explicitly asked to revert all changes made during this session. Please call the `revert_all_changes` tool to undo all modifications."})
                    print("\nAgent will be instructed to revert. Type some text to send to the agent after this.\n")
                    reply = run_tool_loop(client, model, messages, assistant=assistant)
                    if reply:
                        print(f"\n{assistant}: {reply}\n")
                    continue # Skip to next loop iteration, effectively restarting the prompt for a new interaction

                messages.append({"role": "user",  "content": user_input })
        
                reply = run_tool_loop(client, model, messages, assistant=assistant) # Call run_tool_loop

                # Check if the user initiated a revert during a write_file operation
                if reply == "revert_initiated_by_user":
                    print("\nUser initiated a revert during file interaction. Restarting session.\n")
                    # Break the inner loop to restart the outer loop for a new session
                    task_completed = True
                    break

                # Check the last message for tool calls to detect propose_task_completion
                agent_message_content = ""
                if messages and messages[-1]["role"] == "assistant":
                    agent_message = messages[-1]
                    agent_message_content = agent_message.get("content", "")
                    if agent_message.get("tool_calls"):
                        for tc in agent_message["tool_calls"]:
                            if tc["function"]["name"] == "propose_task_completion":
                                if task_completion_status == "task_pending":
                                    task_completion_status = "completion_proposed_by_agent"
                                    print(f"\n{assistant}: {agent_message_content}\n" if agent_message_content else "") # Print any preceding message from agent
                                    print("\nAI agent proposed task completion. Type '/complete' to finalize or continue interaction.\n")
                                    break # Exit after first detection
                                else:
                                    print(f"\n{assistant}: {agent_message_content}\n" if agent_message_content else "")
                                    print("Agent proposed completion, but task is not in pending state. Continuing communication.")
                                    break
                
                # Only print reply if it's not the special revert signal
                if reply and reply != "revert_initiated_by_user":
                    print(f"\n{assistant}: {reply}\n")
                

        finally:
            # Cleanup for the current task session - always delete SESSION_DIR on task exit
            delete_session_dir()
            print(f"Session directory {SESSION_DIR} deleted.")

        # The outer loop will only break if the user types 'quit' or 'exit'.
        if user_input.lower() in ("quit", "exit"):
            break # Exit outer loop if user explicitly quits/exits
        else:
            # If inner loop broke for any other reason (like task completion), restart outer loop
            print("\n-------------------------------------\n")
            print("Starting a new task...")
            print("-------------------------------------\n")
            messages = [] # Reset messages for a new task session
            # The outer loop will now start fresh with a new SYSTEM_PROMPT application
