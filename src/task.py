import json
from src.client import stream_and_parse
from src.tools import TOOLS, TOOL_FUNCTIONS, REFINE_TOOLS, run_tool_loop

# goal: take initial user prompt and use discussion to create a plan of action
def refine_prompt(client, model, messages, assistant):
    refine_messages = []
    path = ""

    # restrict ai to planning in this phase
    allowed = ("list_directory", "read_file", "finalize_scope")
    scope_tools = [
        t for t in TOOLS + REFINE_TOOLS
        if t["function"]["name"] in allowed
    ]

    while not path:
        print(f"{assistant}: ", end="")
        msg = stream_and_parse(client, model, messages + refine_messages, scope_tools)
        if not msg.content and not msg.tool_calls:
            print("No response provided. Continuing...")
            continue

        refine_messages.append({
            "role": "assistant",
            "content": msg.content,
            "tool_calls": [{
                "id": tc.id,
                "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                "type": tc.type,
            } for tc in msg.tool_calls],
        })

        if msg.tool_calls:
            tool_messages = []
            for tc in msg.tool_calls:
                if tc.function.name == "finalize_scope":
                    args = json.loads(tc.function.arguments)
                    tool_messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": args["scope_summary"]
                    })
                    path = args["path"]
                else:
                    fn_name = tc.function.name
                    if fn_name in allowed:
                        fn = TOOL_FUNCTIONS.get(fn_name)
                        args = json.loads(tc.function.arguments or "{}")
                        tool_res = fn(**args) if fn else {"error": f"Unknown tool {fn_name}"}
                    else:
                        tool_res = {"error": f"Tool '{fn_name}' is not available during the scoping phase."}

                    tool_messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(tool_res),
                    })
                    # print(f"  [tool result] {json.dumps(tool_res)}")
            refine_messages.extend(tool_messages)
            continue

        if not path:
            user_input = input("You: ")
            refine_messages.append({"role": "user", "content": user_input})
    return path, refine_messages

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
        return "exit", None
    proposal_message = (
        f"Your goal is to help the user with this task: {user_input}\n\nFirst, use the "
        "'read_file' and 'list_directory' tools to gather relevant information. You "
        "should try to come up with a plan without help, if possible. Then, if you "
        "do need help coming up with a plan, you may discuss with the user and ask "
        "questions. Do not write to any files during this phase. After the setup phase "
        "you should have a clear plan in mind, including steps that can be taken to "
        "complete this task, the file to work in, and the general scope for the task. "
        "If there are any additional files that should be updated later, let the user "
        "know which ones and how so that future tasks can focus on them, but for this "
        "task, you should only focus on updating one file. When you are ready to start, "
        "use the 'finalize_scope' tool.\n"
    )
    task_messages.append({"role": "system", "content": proposal_message})

    # allow model to create a plan and divide work into this task and potential future tasks
    path = None
    end_phase = False
    while not end_phase:
        path, refine_messages = refine_prompt(client, model, messages + task_messages, assistant)
        task_messages.extend(refine_messages)
        while True:
            ready = input("Start developing with this plan? (y[es] | n[o] | s[top] | e[xit]/q[uit]): ").lower()
            if ready in ["y", "yes"]:
                end_phase = True
                break
            elif ready in ["n", "no"]:
                user_input = input("Describe how would you like to change the plan: ")
                user_input += "\nUse the 'finalize_scope' tool when you feel reeady to start again.\n"
                task_messages.append({"role": "user", "content": user_input})
                break
            elif ready in ["s", "stop"]:
                return "revert", None
            elif ready in ["e", "exit", "q", "quit"]:
                return "exit", None
            else:
                print("Invalid choice")

    # tell ai to start
    start_message = (
        "Using your refined scope and plan, start working incrementally on this task. "
        f"You may only propose edits within {path}. Any single change you propose should "
        "not be greater than 30 lines.\n"
    )
    task_messages.append({"role": "system", "content": start_message})

    while True:
        # Call the tool loop for AI interaction
        # status can be "okay", "complete", "revert", "exit"
        status, code = run_tool_loop(client, model, messages, task_messages, path, assistant=assistant)

        if status == "okay":
            continue_message = (
                f"Your latest change has been applied in {path}. Using the successful changes, "
                f"you must decide what to do next. Use the 'read_file tool on {path} to "
                "look at the updated version. Think about whether the task is complete, or "
                "the work is not yet done. If you believe that the task is complete, use "
                "the 'propose_task_completion' tool. Otherwise, generate another increment "
                "that moves the task closer to completion. You may use the 'read_file' "
                f"tool on {path} or other related files to regather context, if necessary. "
                "If you are unable to decide on next steps, you may use the 'request_help' "
                "tool to receive user guidance. Make sure your next increment stays within "
                "the scope of the task. Do not propose the same changes as before, only "
                "consider your next steps.\n"
            )
            task_messages.append({"role": "system", "content": continue_message})
        elif status == "okay_with_edits":
            continue_message = (
                f"Your latest change has been applied in {path}. The user has also "
                "edited the file and "
                F"added some of their own changes. Use the 'read_file' tool on {path} "
                "to see what the user changed. Using the most recent version, "
                "you must decide what to do next. If you believe that the task is "
                "complete, use the 'propose_task_completion' tool. Otherwise, generate "
                "another increment that moves the task closer to completion. If you "
                "are unable to decide on next steps, you may use the 'request_help' tool "
                "to receive user guidance. Make sure your next increment stays within the "
                "scope of the task.\n"
            )
            task_messages.append({"role": "system", "content": continue_message})
        elif status == "complete":
            completion_message = (
                f"This task was completed in {path}. When looking at the outcome of this "
                "task, all of the applied changes should be taken into account, not just "
                "the final changes.\n"
            )
            task_messages.append({"role": "system", "content": completion_message})
            return "success", task_messages
        elif status == "revert":
            return "revert", None
        else:
            return "exit", None
