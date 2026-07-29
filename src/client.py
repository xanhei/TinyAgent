from openai import OpenAI
import os

model = "google/gemini-2.5-flash"
assistant = "Gemini"

def get_client():
    """Build an OpenAI-compatible client pointed at OpenRouter."""
    return OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=os.environ["OPENROUTER_API_KEY"]
    )

# Helper to capture streaming output and tool calls
def stream_and_parse(client, model, messages, tools):
    """
    Streams content from the model and aggregates tool calls and text content.
    Returns the parsed message object ({role, content, tool_calls})
    """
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
            else:
                pass # Wait for role

        if delta.content:
            print(delta.content, end='', flush=True) # Stream AI's thinking to console
            full_content += delta.content
        
        if delta.tool_calls:
            for new_tc in delta.tool_calls:
                # Aggregate tool call parts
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
    print("\n", end='', flush=True) # Newline after AI response

    if not msg:
        msg = type('obj', (object,), {'role': 'assistant', 'content': "", 'tool_calls': []})()
    
    msg.content = full_content
    msg.tool_calls = tool_calls
    return msg
