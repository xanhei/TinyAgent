import sys

from src.client import get_client, model, assistant
from src.chat import run_chat_loop
from src.workflow import MAIN_ROOT_DIR


def main():
    print(f"Using model: {model}\n")
    print(f"Project root: {MAIN_ROOT_DIR}\n")

    client = get_client()
    run_chat_loop(client, model, assistant)


if __name__ == "__main__":
    main()
