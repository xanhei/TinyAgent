# [TinyAgent]

Agentic coding assistant that connects to LLMs via [OpenRouter](https://openrouter.ai), that implements incremental changes that require user acceptance

## Features

- **Model choice via OpenRouter** — switch between models (e.g. free-tier, Gemini Flash, Claude Sonnet) without changing code
- **Read-only exploration tools** — `list_directory`, `read_file` for the model to understand the codebase before acting
- **Scoped planning phase** — a dedicated `refine_prompt` step lets the model ask clarifying questions and define task scope *before* any file is touched, with write tools deliberately withheld during this phase
- **Confirm-before-write workflow** — proposed edits are shown as a diff and require explicit user approval (accept / reject / edit / feedback) before anything is written to disk
- **Incremental task loop** — work happens in small increments, each reviewed individually, rather than one large unreviewed change
- **Multi-task sessions** — task-level history is condensed into a summary once a task completes, keeping later tasks aware of prior work without unbounded context growth
- **Rate-limit resilience** — automatic retry with backoff on upstream API errors

## Project structure

```
root
├── main.py                # CLI entrypoint
├── src
│   ├── client.py           # OpenRouter client setup, model config
│   ├── chat.py             # Initiates main loop (sends control flow to task_loop)
│   ├── tools.py            # Tool schemas, dispatch, run_tool_loop (runs a single each iteration)
│   ├── task.py             # refines prompt, then runs a loop for a task (sends control flow to run_tool_loop)
│   ├── workflow.py         # contains helpers/tool function descriptions
│   └── interaction.py      # contains main user interaction function
├── requirements.txt
└── README.md
```

## Setup

1. **Clone and enter the project:**
   ```bash
   git clone github.com/xanhei/TinyAgent
   cd TinyAgent
   ```

2. **Create a virtual environment:**
   ```bash
   python3 -m venv .venv
   ./.venv/bin/activate.csh
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set your OpenRouter API key:**
   ```bash
   export OPENROUTER_API_KEY=<your key>
   ```
   Get a key at [openrouter.ai](https://openrouter.ai/settings/integrations).

5. **Update model and assistant variables in client.py**

## Usage

```bash
python main.py
```

On startup, you'll be prompted to describe a task. The assistant will:

1. Ask clarifying questions and explore the codebase (read-only) to determine scope
2. Confirm the target file and plan with you
3. Propose changes incrementally, showing a diff for each before applying
4. Continue until the task is complete, or you choose to revert/exit

## Safety guardrails

- All file paths are validated against the project root via `safe_path`; attempts to escape the root are rejected
- All changes for a task can be rejected at user discretion
- The planning/scoping phase has no access to write or shell-execution tools
- [Add any others: excluded paths, backup-before-write, etc.]

## Testing / comparison

This project can be compared against [Aider](https://aider.chat) for reference behavior. See `run_aider.sh` for a launcher that runs Aider against the same OpenRouter models, with auto-commit disabled (`--no-auto-commits`) to match this project's confirm-before-write philosophy.

## Known limitations

- ["Multi-file coordinated edits are not yet supported — each task is scoped to a single file"]
- ["No automatic test execution; correctness is verified via linting and manual review only"]
