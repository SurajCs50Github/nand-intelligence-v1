# Contributing

Bug reports, fixes and new tools are welcome.

## Setup

```powershell
git clone https://github.com/SurajCs50Github/nand-intelligence-v1.git
cd nand-intelligence-v1
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Run the checks before opening a pull request. CI runs the same ones on Windows:

```powershell
ruff check .
pytest
```

## Changing behaviour

- **Unit tests** (`tests/`) cover logic that can run without a desktop: window ranking, contact matching, the send guard, parsing. Add a test for any change to that kind of code.
- **The evaluation** (`python -m eval.run_eval`, see [docs/evaluation.md](docs/evaluation.md)) runs real tasks on the real machine. Run the affected categories before and after a change to the agent, the prompt or a tool, and include both summaries in the pull request.
- **Prompt changes** should be small and tested on the local model as well as a cloud model. Prefer a rule in code to a sentence in the prompt when the rule protects the user.

## Adding a tool

1. Write the function in the module that fits (`uia_tools`, `system_tools`, `abilities`, ...). Return a short sentence saying what changed, or raise `ToolError` with what went wrong and what to try instead.
2. If it changes a setting, save the old value with `system_tools._remember` so `undo` can restore it.
3. Add its definition to `TOOLS` and its call to `_execute` in `nand/agent.py`.
4. If it can send, click or run commands, add it to `RISKY` and, for sends, to `_is_send_action`.

## Safety rules

A pull request must not:

- let anything be sent without the user's own command asking to send
- let a click or keystroke land in a window other than the intended one
- send data off the computer in local mode
- store API keys or tokens on disk

## Style

Ruff settings are in `pyproject.toml`. Keep tool replies and error messages short and plain: the model reads them, and so do users.
