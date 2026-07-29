from src.tools import TOOLS, run_tool_loop, run_tool_loop

def refine_prompt():
    pass

# goal - gather proposal and other information before starting incremental changes
# each loop increment results in successful increment, revert, or exit
# only returns on revert, exit, or task completion
def task_loop(client, model, messages, assistant):
    """
    Orchestrates the execution of a single task, involving AI interaction,
    tool calls, and user feedback. This loop continues until the task
    is explicitly completed, reverted, or the user exits.

    Returns:
        tuple: (result_status, task_messages)
        - result_status (str): "success", "revert", or "exit".
        - task_messages (list): The accumulated messages for this task.
    """
    task_messages = []
    
    print("\n--- Starting Task Loop ---")
    print("Propose a task to get started (or type exit to quit)")
    
    # grab initial proposal
    user_input = input("You: ")
    if user_input.lower() in ("quit", "exit"):
        return "exit", task_messages
    proposal_message = (
        f"The user to work on the following task: {user_input}\n\nYour goal is to "
        "work toward completing this task. When interpretting their outline, if it "
        "seems too vague, you should ask the user to specify helpful elements. Once "
        "you have defined a scope for completing this task, do not work outside of "
        "that scope. When you feel comfortable with starting, use the 'list_directory' "
        "and 'read_file' tools to gather relevant information, including the location "
        "where you can output and other relevant variables, structures, and functions."
        "Each task should be encapsulated in a single file, but if you believe changes "
        "should be made in other files, you may propose those changes to the user for "
        "the next task.\n"
    )
    task_messages.append({"role": "system", "content": proposal_message})

    # TODO
    path = refine_prompt()

    while True:
        # Call the tool loop for AI interaction
        # status can be "okay", "complete", "revert", "exit"
        status, code = run_tool_loop(client, model, messages + task_messages, assistant=assistant, path)

        if status == "okay":
            continue_message = (
                f"Your latest change has been applied in {path}. That change includes "
                f"the following lines: {code}\n\nUsing all successful changes, you must "
                "decide what to do next. If you believe that the task is complete, use "
                "the 'propose_task_completion' tool. Otherwise, generate another increment "
                "that moves the task closer to completion. You may use the 'read_file' "
                f"tool on {path} or other related files to regather context, if necessary. "
                "If you are unable to decide on next steps, you may use the 'request_help' "
                "tool to receive user guidance. Make sure your next increment stays within "
                "the scope of the task.\n"
            )
            task_messages.append({"role": "system", "content": continue_message})
        elif status == "okay_with_edits":
            info_message = (
                f"Your latest change has been applied in {path}. That change includes "
                f"the following lines: {code}\n\nThe user has also edited the file and "
                "added some of their own changes. You can use the 'read_file' tool on "
                f"{path} to see the result of both changes. Using the most recent version, "
                "you must decide what to do next. If you believe that the task is "
                "complete, use the 'propose_task_completion' tool. Otherwise, generate "
                "another increment that moves the task closer to completion. If you "
                "are unable to decide on next steps, you may use the 'request_help' tool "
                "to receive user guidance. Make sure your next increment stays within the "
                "scope of the task.\n"
            )
        elif status == "complete":
            completion_message = (
                f"This task was completed in {path}. The final increment implemented "
                f"the following changes: {code}\n\nWhen looking at the outcome of this "
                "task, all of the applied changes should be taken into account, not just "
                "the final changes.\n"
            )
            task_messages.append({"role": "system", "content": completion_message})
            return "success", task_messages
        elif status == "revert":
            return "revert", task_messages
        else:
            return "exit", task_messages
