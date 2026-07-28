import json
import os

from src.workflow import generate_diff, safe_path, MAIN_ROOT_DIR, linter, read_file, write_file, revert_all_changes

def _handle_write_file_user_interaction(client, model, assistant, tool_call_id, path_to_write, content_to_write):
    """
    Handles the user interaction loop for a write_file tool call,
    including diff display, approval, editing, questioning, feedback, and post-write linting.
    Returns a dictionary suitable for a tool message.
    """
    old_content = ""
    # Always read current content of the actual file for diffing
    current_file_read_result = read_file(path_to_write)
    if not current_file_read_result.get("error"):
        old_content = current_file_read_result.get("content", "")
    # else: old_content remains empty, meaning file doesn't exist yet

    # Generate and display diff
    diff_output = generate_diff(old_content, content_to_write, path_to_write)
    if diff_output:
        print("--- Proposed Change (Diff) ---")
        print(diff_output)
        print("----------------------------")
    else:
        if old_content == "":
            print(f"File {path_to_write} will be created with provided content.")
        else:
            print(f"No effective change for {path_to_write} (content is identical).")

    while True:
        user_choice_raw = input("Apply this change? (y/yes, n/no, e/edit, q/question, f/feedback, r/revert): ").lower().strip()

        if user_choice_raw in ["r", "revert"]:
            print("\nUser requested to revert all changes made during this session.")
            # Call the tool directly
            revert_result = revert_all_changes()
            print(f"  [tool result] Revert status: {revert_result['message']}")
            # Inform the AI that reversion happened and it should re-evaluate
            return {"status": "reverted", "message": "User initiated a full session revert. The AI should restart its current task from scratch."}
        elif user_choice_raw in ["y", "yes"]:
            # Write directly to the actual file
            actual_result = write_file(path_to_write, content_to_write)
            print(f"  [tool result] File {path_to_write} written.")

            # --- Run Linter after successful write ---
            lint_result = linter(path_to_write)
            if lint_result["success"]:
                print(f"  [tool result] Linting passed for {path_to_write}.")
                return {"status": "applied", "message": f"File {path_to_write} written and linting passed."}
            else:
                print(f"  [tool result] Linting found errors in {path_to_write}:\n{lint_result['output']}")
                # If linting fails, return the errors for the model to re-evaluate and fix
                return {"status": "applied_with_lint_errors", "message": f"File {path_to_write} written. Linting found errors. Output:\n{lint_result['output']}"}
        elif user_choice_raw in ["n", "no"]:
            print(f"  [tool result] File write to {path_to_write} rejected by user.")
            return {"status": "rejected", "message": "User rejected the file write."}
        elif user_choice_raw in ["e", "edit"]:
            print(f"  [tool result] User will manually edit {path_to_write}.")
            print(f"\nPlease edit the file '{os.path.join(MAIN_ROOT_DIR, path_to_write)}' then type 'continue' to resume.")
            input("Press Enter to continue after editing the file...")
            
            # Model responds to the edit request
            temp_messages = [
                {"role": "user", "content": f"I've manually edited {path_to_write}. Please acknowledge and suggest next steps or ask for clarification."},
                # Optionally, you could read the file here and provide the current content to the model
                # {"role": "tool", "content": json.dumps(read_file(path_to_write))}
            ]
            temp_reply_stream = client.chat.completions.create(model=model, messages=temp_messages, stream=True)
            temp_reply_content = ""
            for chunk in temp_reply_stream:
                if chunk.choices[0].delta.content:
                    temp_reply_content += chunk.choices[0].delta.content
            print(f"\n{assistant}'s response to edit: {temp_reply_content}\n")

            return {"status": "edit_requested", "message": f"User requested and performed manual edit on {path_to_write}."}
        elif user_choice_raw in ["q", "question"]:
            question = input("Your question for the AI: ")
            temp_messages = [{"role": "user", "content": f"Answer concisely: {question}"}] # Added "Answer concisely:" prefix
            temp_reply_stream = client.chat.completions.create(model=model, messages=temp_messages, stream=True)
            temp_reply_content = ""
            for chunk in temp_reply_stream:
                if chunk.choices[0].delta.content:
                    temp_reply_content += chunk.choices[0].delta.content
            print(f"\n{assistant}'s answer: {temp_reply_content}\n")
            # After answering, re-loop to allow the user to make a decision on the diff
        elif user_choice_raw in ["f", "feedback"]:
            print("\nStarting feedback sub-dialogue. Type '/done' when satisfied with your feedback.")
            user_feedback_messages = []
            final_feedback_text = ""
            while True:
                feedback_input = input("You (Feedback, type /done to finish): ") # Added /done instruction
                if feedback_input.lower() == "/done":
                    final_feedback_text = "\n".join([m["content"] for m in user_feedback_messages if m["role"] == "user"])
                    if not final_feedback_text:
                        final_feedback_text = "User provided general feedback for this proposal."
                    print("Feedback sub-dialogue ended.")
                    break
                
                user_feedback_messages.append({"role": "user", "content": feedback_input})
                temp_reply_stream = client.chat.completions.create(model=model, messages=user_feedback_messages, stream=True)
                temp_reply_content = ""
                for chunk in temp_reply_stream:
                    if chunk.choices[0].delta.content:
                        temp_reply_content += chunk.choices[0].delta.content
                if temp_reply_content:
                    print(f"{assistant} (Feedback): {temp_reply_content}")
                    user_feedback_messages.append({"role": "assistant", "content": temp_reply_content})
                else:
                    print(f"{assistant} (Feedback): (No response from AI, possibly just processing)")

            print(f"  [tool result] File write to {path_to_write} rejected by user with refined feedback.")
            return {"status": "rejected", "message": f"User feedback: {final_feedback_text}"}
        else:
            print("Invalid choice. Please use 'y' (yes), 'n' (no), 'e' (edit), 'q' (question), 'f' (feedback), or 'r' (revert).")
