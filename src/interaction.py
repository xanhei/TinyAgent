import os
import time

from src.client import DELAY_SECS
from src.workflow import (
    generate_diff, MAIN_ROOT_DIR, read_file,
    write_file, revert_project_state
)

# allow the user to ask a question regarding the latest change
def ask_question(client, model, messages, tools):
    # restrict tools
    question_tools = [
        t for t in tools
        if t["function"]["name"] in ("list_directory", "read_file")
    ]

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=question_tools,
        max_tokens=800,
    )
    time.sleep(DELAY_SECS)
    return response.choices[0].message.content

#   open dialogue with AI. 
#   AI can either concur (return True) or propose more required steps (move to next part of function)
#   if the user agrees with the AI's proposed next steps, they can retract the completion proposal (return False)
#   otherwise, the user can refuse to retract, thus forcing completion (return True)
#
def confirm_completion(client, model, assistant, messages, tools):
    res = False

    # restrict tools
    confirm_tools = [
        t for t in tools
        if t["function"]["name"] in ("list_directory", "read_file", "confirm_task_completion")
    ]

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=confirm_tools,
        max_tokens=800,
    )

    msg = response.choices[0].message

    for tc in (msg.tool_calls or []):
        if tc.function.name == "confirm_task_completion":
            res = True
            break

    print(f"{assistant}: {msg.content}\n")
    time.sleep(DELAY_SECS)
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
    write_file(path, code)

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
            print("\nReverting changes from this task.")
            revert_project_state()
            return "revert", None
        elif user_choice_raw in ["y", "yes"]:
            # Write directly to the actual file
            write_file(path, code)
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
            # msg = (
            #     f"After reviewing your latest change, shown here:\n{code}\n\n the user had "
            #     f"this question: {question}\n\nUsing the change as well as previous messages, "
            #     "offer a concise answer to the user. If you are confused about the focus of "
            #     f"the question, use the 'read_file' tool on {path} to regather context. Do "
            #     "not try to make further edits right now, just answer the user's question. "
            #     "Do not simply describe your changes. Instead apply the relevant parts of "
            #     "your changes to answer the user's question.\n"
            # )
            interaction_messages.append({"role": "user", "content": question})
            response = ask_question(client, model, messages + interaction_messages, tools)
            print(f"{assistant}: {response}\n")
            interaction_messages.append({"role": "assistant", "content": response})
        elif user_choice_raw in ["f", "feedback"]:
            feedback = input("Your feedback for the AI regarding the proposed change: ")
            return "feedback", feedback
        elif user_choice_raw in ["c", "complete"]:
            print(f"  [tool result] File write to {path} accepted, and task completion propsed.")
            msg = (
                "The user has accepted your latest change and believes that the task is complete. "
                "If you also think that all work for this task has been completed, use the "
                "'confirm_task_completion' tool. Otherwise tell them you believe there is still "
                "more work to do, give a short explanation as to why the task is not complete, and "
                "list required next steps. If you feel the need to review the whole task before "
                f"making a decision, use the use the 'read_file' tool on {path} and review "
                "previous messages to help.\n"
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
                    override = input("Would you still like to complete the task (y[es] | n[o]): ").lower()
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
