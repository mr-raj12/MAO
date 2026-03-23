# Mini Agent Orchestrator

A lightweight, event-driven order-processing agent built with **Python** and **FastAPI**. It receives a natural-language request, plans a sequence of actions using an LLM (or a built-in mock), and executes them asynchronously with dependency tracking and error propagation.

## Quick Start

```bash
# 1. Create a virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. (Optional) Add your Groq key for LLM planning
cp .env.example .env
# Edit .env and set GROQ_API_KEY — or leave it blank to use the mock planner

# 4. Run the server
uvicorn app.main:app --reload
```

The API is available at `http://localhost:8000`. Interactive docs at `/docs`.

### Example Request

```bash
curl -X POST http://localhost:8000/process \
  -H "Content-Type: application/json" \
  -d '{"input": "Cancel my order #9921 and email me the confirmation at user@example.com."}'
```

### Example Response (success)

```json
{
  "status": "success",
  "plan": [
    {"id": "a1b2c3d4", "tool": "cancel_order", "args": {"order_id": "9921"}, "depends_on": [], "status": "completed"},
    {"id": "e5f6g7h8", "tool": "send_email", "args": {"email": "user@example.com", "message": "Your order #9921 has been cancelled successfully."}, "depends_on": ["a1b2c3d4"], "status": "completed"}
  ],
  "results": [
    {"step_id": "a1b2c3d4", "tool": "cancel_order", "status": "completed", "output": "Order 9921 cancelled successfully.", "error": null},
    {"step_id": "e5f6g7h8", "tool": "send_email", "status": "completed", "output": "Email sent to user@example.com.", "error": null}
  ],
  "message": "All steps completed successfully."
}
```

### Example Response (failure — cancel_order fails, email skipped)

```json
{
  "status": "failure",
  "plan": [
    {"id": "a1b2c3d4", "tool": "cancel_order", "args": {"order_id": "9921"}, "depends_on": [], "status": "failed"},
    {"id": "e5f6g7h8", "tool": "send_email", "args": {"email": "user@example.com", "message": "..."}, "depends_on": ["a1b2c3d4"], "status": "skipped"}
  ],
  "results": [
    {"step_id": "a1b2c3d4", "tool": "cancel_order", "status": "failed", "output": null, "error": "Failed to cancel order 9921: upstream service unavailable"},
    {"step_id": "e5f6g7h8", "tool": "send_email", "status": "skipped", "output": null, "error": "Skipped: a dependency failed."}
  ],
  "message": "All steps failed."
}
```

---

## Architecture

```
User Request (natural language)
        │
        ▼
   ┌─────────┐
   │ Planner  │  LLM (Groq/Llama) or regex-based mock
   └────┬─────┘
        │  produces a Task DAG
        ▼
  ┌──────────────┐
  │ Orchestrator  │  Async DAG executor
  └──┬────────┬──┘
     │        │     concurrent where possible
     ▼        ▼
 ┌────────┐ ┌──────────┐
 │ Tool A │ │  Tool B  │
 └────────┘ └──────────┘
```

### 1. The Planner (`app/planner.py`)

Converts a natural-language request into an ordered list of `TaskStep` objects — a simple DAG.

| Mode | How it works |
|------|-------------|
| **Groq** | Sends a structured system prompt to `llama-3.3-70b-versatile` via the Groq API (ultra-fast inference). The model returns a JSON array of steps with index-based `depends_on` references, which are resolved into id-based references. |
| **Mock** | Uses regex patterns to extract order IDs and email addresses. Deterministic, no API key needed — ideal for testing and demos. |

**Handling LLM unreliability:**
- The system prompt constrains output to strict JSON with a defined schema.
- `temperature=0` reduces non-determinism.
- Markdown code fences are stripped in case the model wraps its response.
- If the LLM returns invalid JSON or an unexpected structure, a clear `502` error is returned.
- The mock planner serves as an automatic fallback if no API key is configured.

### 2. The Tools (`app/tools.py`)

Two mock async functions registered in a global `TOOL_REGISTRY`:

| Tool | Behaviour |
|------|-----------|
| `cancel_order(order_id)` | 300ms simulated latency. **20% random failure rate** (`RuntimeError`). |
| `send_email(email, message)` | 1s simulated latency. Always succeeds. |

The registry pattern makes it trivial to add new tools — just decorate a function with `@register_tool`.

### 3. The Orchestrator (`app/orchestrator.py`)

A **DAG-aware async executor** that processes the plan:

1. **Dependency resolution** — on each iteration, it identifies steps whose dependencies have all completed successfully.
2. **Concurrent execution** — all ready steps are launched with `asyncio.gather()`.
3. **Failure propagation** — if a step fails, all downstream dependents are marked `SKIPPED` (never executed).
4. **Deadlock safety** — if no steps are ready and none can be skipped, remaining steps are force-skipped to avoid infinite loops.

This means: if `cancel_order` fails (20% chance), `send_email` is **never called** — it's immediately skipped with a clear error message.

### 4. State Management

State is managed per-request using Pydantic models:

- **`TaskStep`** — carries its own `status` field (`pending` → `running` → `completed`/`failed`/`skipped`).
- **`StepResult`** — immutable record of what happened (output or error).
- **`ProcessResponse`** — bundles the plan, results, and an overall status.

There is no shared mutable state between requests — each request gets its own plan and execution context. This makes the system stateless and horizontally scalable.

### 5. Error Handling

| Layer | Strategy |
|-------|----------|
| **Planner** | Returns `400` for unparseable input, `502` for LLM failures. |
| **Tool execution** | Exceptions are caught per-step; the step is marked `FAILED` with the error message. |
| **Orchestrator** | Failed steps trigger cascading `SKIPPED` on all dependents. |
| **Response** | Overall status is `success`, `partial_failure`, or `failure` based on aggregate results. |

---

## Project Structure

```
├── app/
│   ├── __init__.py
│   ├── main.py           # FastAPI app + /process endpoint
│   ├── models.py          # Pydantic models (request, response, plan, results)
│   ├── planner.py         # LLM / mock planner
│   ├── orchestrator.py    # Async DAG executor
│   └── tools.py           # Mock tools with @register_tool decorator
├── tests/
│   └── test_agent.py      # End-to-end and unit tests
├── requirements.txt
├── .env.example
└── README.md
```

## Design Decisions

1. **No LangChain** — the orchestration logic is ~80 lines of Python. A framework would add complexity without value at this scale.
2. **DAG over linear list** — even though the current tools form a simple chain, the orchestrator supports arbitrary dependency graphs. Adding parallel tools (e.g., `refund_payment` alongside `send_email`) requires zero orchestrator changes.
3. **Registry pattern for tools** — adding a new tool is a single decorated function. No switch statements, no config files.
4. **Pydantic everywhere** — type safety, automatic validation, and clean JSON serialization for free.
5. **Stateless per-request** — no database, no background workers. Each request is self-contained, making the system easy to reason about, test, and scale.

## Running Tests

```bash
pip install pytest pytest-asyncio httpx
pytest tests/ -v
```
