import configparser
from openai import OpenAI, APIError
import os
import time

def read_config():
    config = configparser.ConfigParser()
    config.read("agent.config")
    return config

config = read_config()
model = config.get('tinyagent', 'model', fallback="google/gemini-2.5-flash")
assistant = config.get('tinyagent', 'assistant', fallback="Gemini")
DELAY_SECS = 0.5
MAX_RETRIES = 5

def get_client():
    """Build an OpenAI-compatible client pointed at OpenRouter."""
    api_key_name = config.get('tinyagent', 'api_key_name', fallback="OPENROUTER_API_KEY")
    return OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=os.environ[api_key_name]
    )

def _stream_once(client, model, messages, tools):
    stream = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=tools,
        stream=True,
    )

    full_content = ""
    tool_calls = []
    msg = None

    for chunk in stream:
        delta = chunk.choices[0].delta
        if not msg:
            if delta.role:
                msg = type('obj', (object,), {'role': delta.role, 'content': "", 'tool_calls': []})()

        if delta.content:
            print(delta.content, end='', flush=True)
            full_content += delta.content

        if delta.tool_calls:
            for new_tc in delta.tool_calls:
                if new_tc.index is not None and new_tc.index < len(tool_calls):
                    if new_tc.function:
                        if new_tc.function.name:
                            tool_calls[new_tc.index].function.name += new_tc.function.name
                        if new_tc.function.arguments:
                            tool_calls[new_tc.index].function.arguments += new_tc.function.arguments
                else:
                    tool_calls.append(type('obj', (object,), {
                        'id': new_tc.id,
                        'function': type('obj', (object,), {
                            'name': new_tc.function.name if new_tc.function else "",
                            'arguments': new_tc.function.arguments if new_tc.function else ""
                        })(),
                        'type': new_tc.type
                    })())
    print("\n", end='', flush=True)

    if not msg:
        msg = type('obj', (object,), {'role': 'assistant', 'content': "", 'tool_calls': []})()

    msg.content = full_content
    msg.tool_calls = tool_calls
    time.sleep(DELAY_SECS)
    return msg

def stream_and_parse(client, model, messages, tools):
    retries = 0
    while retries < MAX_RETRIES:
        try:
            return _stream_once(client, model, messages, tools)
        except APIError:
            wait_time = 2 ** retries
            print(f"Rate limit exceeded. Retrying in {wait_time} seconds...")
            time.sleep(wait_time)
            retries += 1
    raise Exception(f"Failed after {MAX_RETRIES} retries due to rate limiting.")
