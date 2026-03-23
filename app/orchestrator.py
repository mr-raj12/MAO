"""Orchestrator: executes a plan (list of TaskSteps) respecting dependencies.

Key behaviours:
  - Steps whose dependencies all succeeded are launched concurrently.
  - If a step fails, every downstream step is marked SKIPPED.
  - Returns a full execution trace (list of StepResults).
"""

from __future__ import annotations

import asyncio

from app.models import StepResult, StepStatus, TaskStep
from app.tools import TOOL_REGISTRY


async def execute(plan: list[TaskStep]) -> list[StepResult]:
    """Run all steps in *plan*, honouring depends_on edges."""
    results: dict[str, StepResult] = {}
    step_map = {s.id: s for s in plan}
    remaining = set(step_map.keys())

    while remaining:
        # Find steps whose dependencies are all resolved successfully
        ready = [
            sid for sid in remaining
            if _deps_satisfied(step_map[sid], results)
        ]

        # Find steps that should be skipped (a dependency failed/was skipped)
        skippable = [
            sid for sid in remaining
            if not _deps_satisfied(step_map[sid], results)
            and _has_failed_dep(step_map[sid], results)
        ]

        # Mark skippable steps
        for sid in skippable:
            step = step_map[sid]
            step.status = StepStatus.SKIPPED
            results[sid] = StepResult(
                step_id=sid,
                tool=step.tool,
                status=StepStatus.SKIPPED,
                error="Skipped: a dependency failed.",
            )
            remaining.discard(sid)

        if not ready:
            if remaining:
                # All remaining are blocked — shouldn't happen in a valid DAG
                for sid in list(remaining):
                    step = step_map[sid]
                    step.status = StepStatus.SKIPPED
                    results[sid] = StepResult(
                        step_id=sid,
                        tool=step.tool,
                        status=StepStatus.SKIPPED,
                        error="Skipped: unresolvable dependency.",
                    )
                    remaining.discard(sid)
            break

        # Execute all ready steps concurrently
        coros = [_run_step(step_map[sid]) for sid in ready]
        step_results = await asyncio.gather(*coros)

        for sid, result in zip(ready, step_results):
            results[sid] = result
            remaining.discard(sid)

    # Return results in the original plan order
    return [results[s.id] for s in plan]


# ── Internals ────────────────────────────────────────────────────────

def _deps_satisfied(step: TaskStep, results: dict[str, StepResult]) -> bool:
    """True if every dependency has completed successfully."""
    return all(
        dep_id in results and results[dep_id].status == StepStatus.COMPLETED
        for dep_id in step.depends_on
    )


def _has_failed_dep(step: TaskStep, results: dict[str, StepResult]) -> bool:
    """True if at least one dependency has failed or been skipped."""
    return any(
        dep_id in results and results[dep_id].status in (StepStatus.FAILED, StepStatus.SKIPPED)
        for dep_id in step.depends_on
    )


async def _run_step(step: TaskStep) -> StepResult:
    """Execute a single step by looking up the tool and calling it."""
    step.status = StepStatus.RUNNING
    tool_fn = TOOL_REGISTRY.get(step.tool)

    if tool_fn is None:
        step.status = StepStatus.FAILED
        return StepResult(
            step_id=step.id,
            tool=step.tool,
            status=StepStatus.FAILED,
            error=f"Unknown tool: {step.tool}",
        )

    try:
        output = await tool_fn(**step.args)
        step.status = StepStatus.COMPLETED
        return StepResult(
            step_id=step.id,
            tool=step.tool,
            status=StepStatus.COMPLETED,
            output=output,
        )
    except Exception as exc:
        step.status = StepStatus.FAILED
        return StepResult(
            step_id=step.id,
            tool=step.tool,
            status=StepStatus.FAILED,
            error=str(exc),
        )
