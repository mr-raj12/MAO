# Video Script — Mini Agent Orchestrator Demo
## (~2.5 minutes, conversational tone)

---

### INTRO (show the project folder in your editor) — ~20 seconds

Hey, so this is my Mini Agent Orchestrator. The idea is pretty simple — you give it a plain English sentence like "cancel my order and email me," and it figures out what to do, breaks it into steps, runs them in order, and gives you back the results. No LangChain, no heavy frameworks — just Python, FastAPI, and a little bit of LLM magic. Let me show you how it works.

---

### DEMO — API IN ACTION (switch to browser — Swagger UI at localhost:8000/docs) — ~40 seconds

Alright so I've got the server running. Let me open up the Swagger docs at /docs. FastAPI gives us this for free.

I'll hit the /process endpoint. Let me type in — "Cancel my order #9921 and email me the confirmation at user@example.com."

And... there we go. You can see the response. Status is "success." It created two steps — first cancel_order with order ID 9921, then send_email to that address. And notice the depends_on field on the email step — it points to the cancel step's ID. So the email only ran because the cancellation succeeded first.

Now let me hit it again — and if we're lucky, we'll see the failure case. There's a 20% chance cancel_order fails... Let me try a couple times... There! See? Status is "failure" now. cancel_order failed with "upstream service unavailable," and send_email was automatically skipped. It says "Skipped: a dependency failed." The email was never sent, which is exactly what we want — you don't wanna confirm a cancellation that didn't actually happen.

---

### CODE WALKTHROUGH — THE PLANNER (show planner.py) — ~30 seconds

Okay let me walk you through the most interesting part of the code — the planner. This is in planner.py.

When a request comes in, the planner sends the user's text to Llama 3.3 running on Groq. The key is this system prompt here — it tells the model exactly what format to return. "Output a JSON array of steps, each with a tool name, arguments, and dependencies." I set temperature to zero so we get consistent outputs.

The model comes back with something like — cancel_order depends on nothing, send_email depends on step zero. Then I convert those index-based dependencies into actual unique IDs that the orchestrator can track.

And if the LLM is down or you don't have an API key? It falls back to a regex-based mock planner that extracts order IDs and emails using pattern matching. So the system always works.

---

### CODE WALKTHROUGH — THE ORCHESTRATOR (show orchestrator.py) — ~40 seconds

Now the orchestrator — this is where the real logic lives. It's in orchestrator.py, about 80 lines total.

It takes the plan — that list of steps with dependencies — and runs a while loop. Each iteration, it asks two questions. First — which steps are ready? Meaning all their dependencies completed successfully. Second — which steps should be skipped? Meaning at least one dependency failed.

Ready steps get launched concurrently using asyncio.gather — so if you had three independent steps, they'd all run at the same time. That's the beauty of making it DAG-aware instead of just a linear list.

And here's the guardrail — when cancel_order fails, the orchestrator sees that send_email's dependency is in a failed state, so it marks it as skipped immediately. It never calls the function. Clean, simple, no special-casing needed — it just falls out of the dependency logic naturally.

---

### CODE WALKTHROUGH — TOOLS (show tools.py) — ~15 seconds

The tools themselves are dead simple. cancel_order sleeps for 300 milliseconds, rolls a random number — if it's under 0.2, it throws an error. That's your 20% failure rate. send_email just sleeps for a second and returns success.

Adding a new tool? Just write a function and put @register_tool on top. The orchestrator picks it up automatically from the registry. No config changes needed.

---

### CLOSING — ~15 seconds

So yeah — that's the whole thing. Planner turns English into a task graph, orchestrator runs it async with dependency tracking and failure propagation, tools are pluggable. No LangChain, no over-engineering. About 200 lines of actual logic. Thanks for watching.

---

## TIPS FOR RECORDING
- Use your browser's Swagger UI for the demo — it's visual and easy to follow
- Hit the endpoint a few times to show both success and failure cases
- When walking through code, scroll slowly and pause on the key lines
- Keep it natural — you don't have to say this word for word, just hit the key points
