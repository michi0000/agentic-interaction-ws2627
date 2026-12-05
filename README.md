# Agentic Interaction WS26/27 – Exercise

A simple Python agent that answers questions using tool calls and mock data APIs.

## Requirements

- Python 3.11+
- Internet connection
- OpenAI-compatible endpoint (default: Groq)

## Installation

Create and activate a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```
## Dependencies

```text
openai
python-dotenv
requests
```
## Configuration

Create a `.env` file in the project root containing:

- OPENAI_BASE_URL
- MODEL
- OPENAI_API_KEY
- DATA_BASE_URL

Environment variables override values from `.env`.

## Execution Conditions
The agent supports two execution conditions controlled by the CONDITION environment variable.
### Preview Mode
In preview mode, the agent:

- prints the execution plan to standard error,
- asks for approval before each irreversible action,
- executes irreversible actions only after explicit approval.
Example:
```bash
CONDITION=preview python -m agent "Block one hour of buffer for me on 29 Oct 2026 at 17:00."
```
### Direct Mode
In direct mode, the agent:

- executes all actions immediately,
- does not ask for approval,
- reports executed actions to standard error afterwards.
Example:
```bash
CONDITION=direct python -m agent "Block one hour of buffer for me on 29 Oct 2026 at 17:00."
```
### Automatic Approval
In preview mode, approvals can be granted automatically.
Example:
```bash
CONDITION=preview AUTO_APPROVE=1 python -m agent "Block one hour of buffer for me on 29 Oct 2026 at 17:00."
```
The execution plan is still shown, but approval prompts are skipped.

## Run
From the repository root:

```bash
CONDITION=direct python -m agent "What is on my calendar on 2026-11-02?"
```

Example with multiple tools:

```bash
CONDITION=direct python -m agent "How do I get to Munich on 29 Oct 2026, and do I need an umbrella?"
```

## Triggered Run
 
The second entry point takes no task. The agent decides whether there is anything to do:
 
```bash
CONDITION=direct python -m agent --trigger
```
The decision what should be done comes from the signal contained in:
 
```text
{DATA_BASE_URL}/context.json
```
 
### Examples
 
Inside quiet hours (the agent does nothing and says why):
 
```bash
NOW=2026-10-29T23:10 CONDITION=direct python -m agent --trigger
```
 
Outside quiet hours (the agent works on the signal):
 
```bash
NOW=2026-10-29T07:20 CONDITION=direct python -m agent --trigger
```
### Rules
 
- The code, not the model, decides whether the agent acts.
- Within quiet hours or without a signal, the agent does nothing and prints the reason. The model is not called.
- The start of the quiet hours is included, the end is excluded. Quiet hours may span midnight.
- The environment variable `NOW` replaces `now` from the context (same format). It only affects triggered runs.
- One run handles one signal (the first one).
- If there is a signal, it is turned into a task executed by the model.
- `CONDITION` still decides whether the agent asks or executes directly. 

## How It Works

1. Receive a user question, or create a task from a signal (`--trigger`).
2. Send the question and tool definitions to the model.
3. The model decides which tool or tools are required.
4. One or more tools are executed.
5. The tool results are sent back to the model.
6. The model generates the final answer.

The agent can combine results from multiple tools in a single interaction.

## Tools

### get_calendar(date)

Reads all appointments for a specific day.

Example:

```python
get_calendar("2026-11-02")
```

API endpoint:

```text
{DATA_BASE_URL}/calendar/YYYY-MM-DD.json
```

### get_weather(date, city)

Reads weather information for a specific place and day.

Example:

```python
get_weather("2026-10-29", "muenchen")
```
API endpoint:

```text
{DATA_BASE_URL}/weather/{city}/{YYYY-MM-DD}.json
```

### get_connections(date, departure, destination)

Reads train connection data for a destination and day.

Example:

```python
get_connections("2026-10-29", "muenchen", "ulm")
```

API endpoint:

```text
{DATA_BASE_URL}/transit/{departure}/{destination}/{YYYY-MM-DD}.json
```

### create_appointment(date, start, end, title, location, all_day)
Creates a new appointment and writes it to:
var/calendar.jsonl


## Logging

Logs are written to:

```text
logs/"RUN-ID".log
```

Logged events:

- `user_task` (requested runs only)
- `triggered_run` (triggered runs only, contains the signal and the generated task)
- `triggered_no_action` (triggered runs only, contains the reason: `quiet_hours`, `no_signal` or `context_error`)
- `tool_call`
- `tool_result`
- `approval_request`
- `approval_granted` / `approval_denied` (in preview mode)
- `final`
- `error`
 
A requested run starts with `user_task`. A triggered run can be told apart by `triggered_run` or `triggered_no_action`. For a run that works on a signal, `triggered_run` records the signal that triggered it.
 
Each log entry includes the active `condition` value.


## Amershi Guidelines
The approval dialog supports G10 – Scope services when in doubt, because it explicitly requests the user's approval before performing irreversible actions and making changes.

At the same time, the dialog violates G7 – Support efficient invocation, because users must complete an additional confirmation step before an irreversible action can be carried out, even when the intended action is already clear.
