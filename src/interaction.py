import json
import os

from src.workflow import (
    generate_diff, safe_path, MAIN_ROOT_DIR, read_file,
    write_file, revert_project_state, confirm_task_completion
)

# allow the user to ask a question regarding the latest change
def ask_question(client, model, messages, tools):
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=tools,
        max_tokens=800,
    )
    return response.choices[0].message.content

#   open dialogue with AI. 
#   AI can either concur (return True) or propose more required steps (move to next part of function)
#   if the user agrees with the AI's proposed next steps, they can retract the completion proposal (return False)
#   otherwise, the user can refuse to retract, thus forcing completion (return True)
#
def confirm_completion(client, model, assistant, messages, tools):
    res = False
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=tools,
        max_tokens=800,
    )

    for tc in response.tool_calls:
        if tc.function.name == "confirm_task_completion":
            res = True
            break

    print(f"{assistant}: {response.choices[0].message.content}\n")
    return res

def handle_write_file_user_interaction(client, model, assistant, messages, path, code, tools):
    """
    Handles the user interaction loop for a write_file tool call,
    including diff display, approval, editing, questioning, feedback, and post-write linting.
    Returns a dictionary suitable for a tool message.
    """
    interaction_messages = []
    old_content = ""
    # Always read current content of the actual file for diffing
    current_file_read_result = read_file(path)
    if not current_file_read_result.get("error"):
        old_content = current_file_read_result.get("content", "")
    # else: old_content remains empty, meaning file doesn't exist yet

    # Generate and display diff
    diff_output = generate_diff(old_content, code, path)
    if diff_output:
        print("--- Proposed Change (Diff) ---")
        print("------------------------------")
        print(diff_output)
        print("------------------------------")
    # If no diff, and it's a new file, say so. Otherwise, if no diff but file exists, say content is identical.
    if not diff_output:
        if old_content == "":
            print(f"File {path} will be created with provided content.")
        else:
            print(f"No effective change for {path} (content is identical).")
            
    # prompt for user interaction after presenting the change (or lack thereof)
    while True:
        user_choice_raw = input("Apply this change? (y/yes, n/no, e/edit, q/question, f/feedback, c/complete, r/revert): ").lower().strip()

        if user_choice_raw in ["r", "revert"]:
            print("\nUser requested to revert all changes made during this session.")
            # Call the tool directly
            revert_result = revert_project_state()
            print(f"  [tool result] Revert status: {revert_result.get('message', 'Revert executed.')}") # Accessing result directly
            # Inform the AI that reversion happened and it should re-evaluate
            return "revert", None
        elif user_choice_raw in ["y", "yes"]:
            # Write directly to the actual file
            actual_result = write_file(path, code)
            print(f"  [tool result] File {path} written.")
            return "accept", None
        elif user_choice_raw in ["n", "no"]:
            print(f"  [tool result] File write to {path} rejected by user.")
            return "reject", None
        elif user_choice_raw in ["e", "edit"]:
            print(f"  [tool result] User will manually edit {path}.")
            print(f"\nManually editing '{os.path.join(MAIN_ROOT_DIR, path)}'")
            input("Press Enter to continue after editing the file...")
            return "edit", None
        elif user_choice_raw in ["q", "question"]:
            question = input("Your question for the AI: ")
            msg = (
                f"After reviewing your latest change, shown here:\n{code}\n\n the user had "
                f"this question: {question}\n\nUsing the change as well as previous messages, "
                "offer a concise answer to the user. If you are confused about the focus of "
                f"the question, use the 'read_file' tool on {path} to regather context.\n"
            )
            interaction_messages.append({"role": "system", "content": msg})
            response = ask_question(client, model, messages + interaction_messages, tools)
            print(f"{assistant}: {response}\n")
            interaction_messages.append({"role": "assistant", "content": response})
        elif user_choice_raw in ["f", "feedback"]:
            feedback = input("Your feedback for the AI regarding the proposed change: ")
            return "feedback", feedback
        elif user_choice_raw in ["c", "complete"]
            print(f"  [tool result] File write to {path} accepted, and task completion propsed.")
            msg = (
                "The user has accepted your latest change and believes that the task is complete. "
                "If you agree with them use the 'confirm_task_completion' tool. Otherwise give a "
                "short explanation as to why the task is not complete, and list required next steps. "
                "If you feel the need to review the whole task before making a decision, use the "
                f"use the 'read_file' tool on {path} and review previous messages to help.\n"
            )
            interaction_messages.append({"role": "system", "content": msg})

            # if AI agrees with proposal or user forces completion -> return "complete"
            # else user changed their mind -> only return accept
            is_complete = confirm_completion(
                client, model, assistant, messages + interaction_messages, tools
            )
            if is_complete == True:
                print(f"{assistant}: the task is now complete, finalizing and commiting new project state...")
                return "complete", None
            else:
                # ask user if they want to override
                while True:
                    override = input(f"Would you still like to complete the task (y[es] | n[o]): ")
                    if override in ["y", "yes"]:
                        return "complete", None
                    elif override in ["n", "no"]:
                        return "accept", None
                    else:
                        print("Invalid option")
        else:
            print(
                "Invalid choice. Returning 'invalid_choice' status. Please use 'y' (yes), "
                "'n' (no), 'e' (edit), 'q' (question), 'f' (feedback), c (complete) or 'r' (revert).")
