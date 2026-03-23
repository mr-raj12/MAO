"""Mock asynchronous tools that the orchestrator can call."""

import asyncio
import random


# ── Tool registry ────────────────────────────────────────────────────

TOOL_REGISTRY: dict[str, callable] = {}


def register_tool(fn):
    """Decorator that adds an async function to the global tool registry."""
    TOOL_REGISTRY[fn.__name__] = fn
    return fn


# ── Mock tools ───────────────────────────────────────────────────────

@register_tool
async def cancel_order(order_id: str) -> str:
    """Cancel an order. Simulates a 20% random failure rate."""
    await asyncio.sleep(0.3)  # simulate network latency

    if random.random() < 0.2:
        raise RuntimeError(f"Failed to cancel order {order_id}: upstream service unavailable")

    return f"Order {order_id} cancelled successfully."


@register_tool
async def send_email(email: str, message: str) -> str:
    """Send an email. Simulates a 1-second async delay."""
    await asyncio.sleep(1)
    return f"Email sent to {email}."
