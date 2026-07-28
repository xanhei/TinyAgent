import os
import shutil
from src.tools import run_tool_loop
from src.workflow import SESSION_DIR, MAIN_ROOT_DIR, delete_session_dir

def run_chat_loop(client, model, assistant):
    """Interactive terminal chat loop with streaming responses."""
    while True: # Outer loop to allow starting a new task after completion/exit
        # SYSTEM_PROMPT is defined here to ensure it's reset for each new task session
        SYSTEM_PROMPT = (
            "You are a coding assistant with access to a codebase via the "
            "list_directory, read_file, and write_file tools. "
            "Use them to explore, understand, and propose changes to the project. "
            "You have access to a `run_command` tool, which can execute shell commands. "
            "Specifically, you are capable of running `flake8` if explicitly instructed by the user, however, "
            "all code you write must be syntactically correct and pass linting checks at every iteration. "
            "Even for incomplete functions, ensure they are temporarily runnable and lint-clean by adding "
            "placeholders like `return None` or empty blocks if necessary. "
            "Limit your `write_file` changes to approximately 20-30 lines of code at a time. "
            "After using `write_file`, indicate that you are done with this increment and await feedback. "
            "Break down larger tasks into smaller, self-contained `write_file` calls. "
            "First, use `list_directory` to explore the codebase. Then, use `read_file` "
            "on relevant files to gather context. If you cannot find relevant information, "
            "or are unsure about the task, require more information, or need clarification, "
            "please ask a concise clarifying question from the user to be pointed in the right direction. "
            "Avoid making assumptions or proceeding blindly when in doubt. "
            "Once you believe the task is complete and all requested changes have been made, "
            "call the `propose_task_completion` tool to signal task completion and await user confirmation."
        )

        messages = [{"role": "system", "content": SYSTEM_PROMPT}]

        # --- Task Completion State Management ---
        # task_pending: The task is ongoing, no completion has been proposed.
        # completion_proposed_by_agent: The agent has called propose_task_completion.
        # completion_proposed_by_user: The user has typed /complete to initiate review.
        # task_finalized: The user has confirmed completion (e.g., by typing /complete again).
        task_completion_status = "task_pending" 
        task_completed = False # Flag to exit the inner task loop

        # Backup initial project files to the session directory
        # This acts as an undo log for the start of the session.
        # This occurs at the start of each new task.
        print(f"\n--- Starting New Task Session ---")
        print(f"Backing up initial project state to: {SESSION_DIR}")
        # Ensure SESSION_DIR is clean or correctly set up for a new session
        if os.path.exists(SESSION_DIR):
            shutil.rmtree(SESSION_DIR) # Clear previous session data if any
        os.makedirs(SESSION_DIR, exist_ok=True) # Recreate for new session

        # Populate SESSION_DIR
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
            while not task_completed: # Inner loop for single task execution
                user_input = input("You: ")
                if user_input.lower() in ("quit", "exit"):
                    # This will break the inner loop, and then the outer loop will also break
                    # after the final cleanup on finally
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
                
                # --- Handle /revert command ---
                if user_input.lower() == "/revert":
                    print("\nUser requested to revert all changes made during this session.")
                    messages.append({"role": "user", "content": "The user has explicitly asked to revert all changes made during this session. Please call the `revert_all_changes` tool to undo all modifications."})
                    # We expect the agent to call revert_all_changes in response
                    # The `run_tool_loop` will execute it and the result will be in messages
                    print("\nAgent will be instructed to revert. Type some text to send to the agent after this.\n")
                    # Optionally, you could directly call revert_all_changes here and skip sending to agent
                    # from src.workflow import revert_all_changes
                    # result = revert_all_changes()
                    # print(f"\n[Revert Result]: {result['message']}\n")
                    # task_completed = True # Optionally end task after revert
                    # break # Optionally break
                    continue # Skip to next loop iteration after handling /revert

                messages.append({"role": "user",  "content": user_input })
                reply = run_tool_loop(client, model, messages, assistant=assistant) # Call run_tool_loop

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
                                    # After agent proposes completion, we want the user to be able to react,
                                    # not necessarily for agent to immediately respond more.
                                    break # Exit after first detection
                                else:
                                    # Agent proposed completion while user already proposed or in another state
                                    print(f"\n{assistant}: {agent_message_content}\n" if agent_message_content else "")
                                    print("Agent proposed completion, but task is not in pending state. Continuing communication.")
                                    break # Exit after first detection
                
                # If there's a reply from the agent, print it
                if reply:
                    print(f"\n{assistant}: {reply}\n")
                
        finally:
            # Cleanup for the current task session
            delete_session_dir()
            if task_completed and task_completion_status == "task_finalized":
                print(f"Session directory {SESSION_DIR} applied and implicitly cleared for next task.") # Handled by new session setup
            elif task_completed and task_completion_status != "task_finalized":
                # User quit or exited without finalizing
                print(f"Session directory {SESSION_DIR} deleted as task was not finalized.")
            else: # Task not completed, loop broke due to other reasons or error
                print(f"Session directory {SESSION_DIR} deleted.")
