"""FastAPI application — single endpoint for the Mini Agent Orchestrator."""

from fastapi import FastAPI, HTTPException
from dotenv import load_dotenv

from app.models import ProcessRequest, ProcessResponse, StepStatus
from app.planner import plan
from app.orchestrator import execute

load_dotenv()

app = FastAPI(
    title="Mini Agent Orchestrator",
    description="An event-driven order-processing agent that plans and executes workflows from natural language.",
    version="1.0.0",
)


@app.post("/process", response_model=ProcessResponse)
async def process_request(req: ProcessRequest):
    """Receive a natural-language request, plan it, execute it, and return results."""

    # 1. Plan — parse input into a task DAG
    try:
        steps = await plan(req.input)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Planner error: {exc}")

    # 2. Execute — run the DAG through the orchestrator
    results = await execute(steps)

    # 3. Determine overall status
    statuses = {r.status for r in results}
    if all(s == StepStatus.COMPLETED for s in statuses):
        overall = "success"
        message = "All steps completed successfully."
    elif StepStatus.COMPLETED in statuses:
        overall = "partial_failure"
        failed = [r for r in results if r.status != StepStatus.COMPLETED]
        message = f"{len(failed)} step(s) failed or were skipped."
    else:
        overall = "failure"
        message = "All steps failed."

    return ProcessResponse(
        status=overall,
        plan=steps,
        results=results,
        message=message,
    )


@app.get("/health")
async def health():
    return {"status": "ok"}
