from src.client import get_client, model, assistant
from src.chat import initialize_env, run_chat_loop
from src.workflow import MAIN_ROOT_DIR


def main():
    print(f"Using model: {model}\n")
    print(f"Project root: {MAIN_ROOT_DIR}\n")

    client = get_client()
    # initialize_env now only returns the system prompt message.
    # The `messages` list will start with this system prompt.
    messages = initialize_env()
    run_chat_loop(client, model, assistant, messages)


if __name__ == "__main__":
    main()
