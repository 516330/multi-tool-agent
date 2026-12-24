# Local Multi-Tool AI Agent

A command-line AI agent that runs fully on your own machine. It is built with
**Python 3 standard library + Ollama**, so it needs **no third-party packages**.
The model decides by itself when to call a tool and which tool to use, and it can
call several tools in multiple steps before giving a final answer.

## Features

- **calculate** — safely evaluate a math expression with an `ast` allow-list
  (no `eval`). It supports `+ - * /`, parentheses, power (`**`), modulo (`%`),
  functions such as `sqrt`, `sin`, `cos`, `tan`, `log`, `log10`, `exp`, and the
  constants `pi` and `e`.
- **get_current_time** — return the current date and time, including the weekday.
- **get_weather** — call the free Open-Meteo API (**no API key required**). It
  first turns the city name into coordinates, then returns temperature, wind speed
  and weather condition.
- A complete tool-calling loop: the model can call tools for several rounds until
  it produces the final text answer.
- Privacy-friendly: every request stays on the local machine.

## How it works

1. The user types a question in the terminal.
2. The agent sends the chat history plus the tool definitions to the Ollama
   `/api/chat` endpoint.
3. If the answer contains tool calls, the agent runs the matching tools and adds
   the results back to the conversation.
4. Steps 2 and 3 repeat until the model returns a plain text answer, or the
   maximum number of rounds is reached.

## Project structure

```
multi-tool-agent/
├── config.py          # All settings in one place (model, URLs, tool switches)
├── tools.py           # The three tools, their schemas and registration
├── agent.py           # Ollama communication and the tool-calling loop
├── main.py            # Command-line entry point and interactive REPL
├── requirements.txt   # Empty in practice: only the standard library is used
└── README.md
```

## Requirements

- Python 3.10 or newer
- [Ollama](https://ollama.com) installed and running
- A local model that supports tool calls. The default is `qwen4:35b-a3b`; you can
  change `model` in `config.py` (for example to `qwen2.5:14b` for a lighter run).

## Setup and run

```bash
# 1. Pull the model (only needed once)
ollama pull qwen4:35b-a3b

# 2. (Optional) create a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Start the agent
python main.py
```

No `pip install` is needed because the project uses only the standard library.

## REPL commands

| Command | Action |
| --- | --- |
| `/help` | Show the help message |
| `/reset` | Clear the chat history |
| `/history` | Show the current chat history |
| `/tools` | List the enabled tools |
| `/verbose` | Turn tool-call logging on or off |
| `/exit` | Quit the program (also `quit` / `exit`) |

## Example

```
你: What is sqrt(16) * 3?

[工具调用] calculate({'expression': 'sqrt(16) * 3'})
[工具结果] 计算结果: sqrt(16) * 3 = 12.0

助手: The result is 12.0.
```

## Data source and licensing

Weather data is provided by [Open-Meteo](https://open-meteo.com). The free tier is
intended for **non-commercial use**, has rate limits and no uptime guarantee, and
the data is licensed under CC BY 4.0 (attribution required). Commercial use
requires a paid Open-Meteo plan or another data source.
