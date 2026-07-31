import os
import json
from src.workflow import SESSION_DIR, delete_session_files, revert_project_state, MANIFEST_PATH, generate_summary

from src.task import task_loop

def initialize_env():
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
        "and ideally no more than approximately 20-30 lines. Never submit a change of greater than 30 lines. "
        "After performing a `write_file` operation for a specific sub-task, explicitly state what you have done "
        "and indicate that you are awaiting user feedback or further instructions FOR THAT SPECIFIC SUB-TASK "
        "before proceeding to other parts of the code or other functions. "
        "Break down larger tasks into smaller, self-contained `write_file` calls, and address them sequentially. "
        "First, use `list_directory` to explore the codebase. Then, use `read_file` "
        "on relevant files to gather context. If you cannot find relevant information, "
        "or are unsure about the task, require more information, or need clarification, first use `list_directory` and `read_file` to gather more context. "
        "If the necessary information cannot be obtained via tools, then ask a concise clarifying question from the user to be pointed in the right direction. "
        "Avoid making assumptions or proceeding blindly when in doubt. "
        "When proposing `write_file` changes, strictly confine your modifications to the specified function or area of code that is the direct subject of the request. "
        "Do NOT add comments, formatting changes, or other alterations to unrelated parts of the file or other functions. "
        "When the user provides feedback on proposed `write_file` changes, your primary goal is to either: "
        "1. Acknowledge and confirm understanding, stating you will apply the change in the next `write_file` increment, and elaborate slightly on your plan if helpful. "
        "2. If unsure, ask a concise clarifying question to reach a consensus with the user. "
        "Your responses to feedback should be clear and informative, but avoid excessive verbosity. "
        "Once a consensus is reached, your primary goal becomes to incorporate that feedback by making actual code modifications using `write_file`. "
        "Once you believe the task is complete and all requested changes have been made, "
        "call the `propose_task_completion` tool to signal task completion and await user confirmation."
        "\n"
        "When you respond with a question or explanation, ensure your output is concise, clear, direct, and free of any meta-instructions, formatting rules for me, or internal thought processes. Just provide the answer or question relevant to the ongoing task."
    )

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    # Create a fresh .tinyagent directory and manifest for each new task session
    print("\n--- Starting New Task Session ---")
    os.makedirs(SESSION_DIR, exist_ok=True)
    # Create an empty manifest file
    with open(MANIFEST_PATH, 'w', encoding='utf-8') as f:
        json.dump({}, f)
    print(f"Temporary .tinyagent directory created at {SESSION_DIR} for this task.")

    return messages


# goal: each iteration of the loop is for a single task, task returns after user accepts completion or reverts
# history should be condensed after each task and appended to the messages
def run_chat_loop(client, model, assistant, messages):
    """Interactive terminal chat loop with streaming responses."""
    
    print("--- Welcome to the TinyAgent AI Assistant ---")
    exit = False

    while True:
        print("\n-------------------------------------\n")
        print("Starting a new task...")
        print("-------------------------------------\n")

        # call loop for task
        result, task_messages = task_loop(client, model, messages, assistant)
        if result == "success":
            summary = generate_summary(client, model, task_messages, assistant)
            messages.append(summary)
        elif result == "revert":
            revert_project_state()
        else:
            exit = True

        # Cleanup .tinyagent directory for the current task session
        delete_session_files()
        print(f"Temporary .tinyagent directory {SESSION_DIR} deleted.")

        # The outer loop will only break if the user types 'quit' or 'exit'.
        if exit:
            break # Exit outer loop if user explicitly quits/exits
    return
