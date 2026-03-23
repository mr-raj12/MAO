"""Planner: converts natural-language input into an executable task DAG.

Supports two modes:
  - "groq"  – calls Groq's LLM API to parse the request (requires GROQ_API_KEY)
  - "mock"  – deterministic regex-based parser (no API key needed)
"""

from __future__ import annotations

import json
import os
import re

from app.models import TaskStep

# ── Mode selection ───────────────────────────────────────────────────

def _resolve_mode() -> str:
    mode = os.getenv("PLANNER_MODE", "auto").lower()
    if mode == "auto":
        return "groq" if os.getenv("GROQ_API_KEY") else "mock"
    return mode


# ── Public entry point ───────────────────────────────────────────────

async def plan(user_input: str) -> list[TaskStep]:
    """Parse *user_input* into an ordered list of TaskSteps."""
    mode = _resolve_mode()
    if mode == "groq":
        return await _plan_with_groq(user_input)
    return _plan_with_mock(user_input)


# ── Groq LLM planner ────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a task planner for an order-processing agent.
Given a user request, output a JSON array of steps. Each step has:
  - "tool": one of "cancel_order", "send_email"
  - "args": dict of arguments for that tool
  - "depends_on": list of step indices (0-based) this step depends on

Rules:
- send_email must depend on cancel_order (if both are present).
- Use only the tools listed above.
- Return ONLY valid JSON, no markdown fences or explanation.

Example input:  "Cancel order #1234 and email me at a@b.com"
Example output:
[
  {"tool": "cancel_order", "args": {"order_id": "1234"}, "depends_on": []},
  {"tool": "send_email", "args": {"email": "a@b.com", "message": "Your order #1234 has been cancelled."}, "depends_on": [0]}
]"""


async def _plan_with_groq(user_input: str) -> list[TaskStep]:
    from groq import AsyncGroq

    client = AsyncGroq(api_key=os.getenv("GROQ_API_KEY"))
    response = await client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        temperature=0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_input},
        ],
    )

    raw = response.choices[0].message.content.strip()
    # Strip markdown fences if the model wraps its output
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    items = json.loads(raw)
    return _items_to_steps(items)


# ── Mock planner (regex-based) ───────────────────────────────────────

def _plan_with_mock(user_input: str) -> list[TaskStep]:
    """Deterministic parser — no LLM needed."""
    steps: list[TaskStep] = []
    text = user_input.lower()

    # Detect cancel_order
    order_match = re.search(r"#(\w+)", user_input)
    cancel_id: str | None = None
    if "cancel" in text and order_match:
        cancel_step = TaskStep(
            tool="cancel_order",
            args={"order_id": order_match.group(1)},
        )
        steps.append(cancel_step)
        cancel_id = cancel_step.id

    # Detect send_email
    email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", user_input)
    if ("email" in text or "mail" in text or "send" in text) and email_match:
        order_ref = order_match.group(1) if order_match else "your order"
        email_step = TaskStep(
            tool="send_email",
            args={
                "email": email_match.group(0),
                "message": f"Your order #{order_ref} has been cancelled successfully.",
            },
            depends_on=[cancel_id] if cancel_id else [],
        )
        steps.append(email_step)

    if not steps:
        raise ValueError(
            "Could not parse any actionable steps from the input. "
            "Try something like: 'Cancel my order #1234 and email me at user@example.com'"
        )

    return steps


# ── Helpers ──────────────────────────────────────────────────────────

def _items_to_steps(items: list[dict]) -> list[TaskStep]:
    """Convert raw JSON items (with index-based depends_on) into TaskSteps with id-based deps."""
    steps: list[TaskStep] = []
    for item in items:
        steps.append(TaskStep(
            tool=item["tool"],
            args=item.get("args", {}),
        ))
    # Resolve index-based dependencies → id-based
    for i, item in enumerate(items):
        dep_indices = item.get("depends_on", [])
        steps[i].depends_on = [steps[idx].id for idx in dep_indices if idx < len(steps)]
    return steps
