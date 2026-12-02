# Rating a CV as a LangGraph subgraph (design, revision 7)

Status: for approval. Stage B is designed in full; stage A is outlined and gets its own approval before it is built.

## Intent
Rating one CV is a single step today (`RateJob.rate`, a loop inside one function). The Admin and the batch graph cannot see inside it, and a pause can only land before it or after it. Rating becomes a small LangGraph graph of fixed steps that run for one CV and share one state, called from the existing CV worker. Reasons: see what a CV's rating is doing step by step, pause between steps, and reuse LangGraph's orchestrator-worker pattern for long CVs.

## Goals
- Rating a CV runs as a compiled subgraph: `plan`, `judge`, `save`, `score`, in a loop until nothing is left to ask.
- The steps share one typed state. The subgraph shares `batch_id` and `resume_id` with the batch graph; its other keys are private to it.
- A long CV is judged by one worker per part (the `Send` fan-out, the orchestrator-worker pattern); worker results merge into one state key with a reducer that keeps the best verdict per criterion, as `best()` does now.
- Pause and Resume work between the rating steps. A resumed run skips what is saved.
- The live activity list shows the rating sub-step ("Rating: judging part 2 of 3").
- The same replies give the same ratings, scores, failure codes and stored rows as today.

## Non-goals
- No `deepagents` or any agent that picks its own steps; the order is known and a small local model cannot be trusted with tool calls.
- No new screen, route or table in stage B.
- No change to the criteria, quote check, scoring or the retry of missing criteria in `Judge`.
- Stage A (events replace the `batch_item` writes) is not part of B.

## Anti-goals (a failure even if it works)
- A pause or a failure inside the subgraph counted as an ordinary failure, or lost.
- A CV that fails once leaving other CVs' ratings changed.
- Rating slower or with more model calls than today for the same CV.
- CV text kept in batch state or logs (ids, codes and counts only, as today).

## Constraints
- LangGraph 1.2.25 (checked: `langgraph.stream`, `get_stream_writer` and `astream_events` exist). Subgraph docs: a graph called inside a node inherits the parent's checkpointer and its interrupts reach the top graph.
- Existing shared kit stays generic: no table or Resume Builder name in `shared/ai_kit`.
- Docker, volumes, Litestar and HTMX as today; no new dependency.

## Approaches
- **A. Subgraph plus events for the display.** Cleanest end state; larger change at once.
- **B. Subgraph, display stays on the `batch_item` table.** Smaller; the activity list keeps working as built. **Picked first (user).**
- **C. Deep agent that chooses steps.** Rejected: fixed order, weak local model.
- Order chosen by the user: B first, then A.

## Design (stage B)

### Graph
`application/app/modules/resume_builder/matching/rating_graph.py`, built by `build_rating_graph(...)`:

```
START → plan ──(nothing to ask)──────────────→ score → END
          └─ Send(judge, part) per part ─→ save ─(more to ask)→ plan
                                              └─(done)────────→ score
```

State `RatingGraphState` (TypedDict): `batch_id`, `resume_id` (shared with the parent); private: `pairs` (ids being rated), `criteria` (this round's, at most `BATCH`), `parts` (only the number of parts; the text is never put in the state, each `judge` reads its part from the CV row, so no CV text reaches the checkpoint), `verdicts` (reducer: best per criterion), `tried` (criterion keys already asked), `failed` (bool).

- **plan:** the body of `_work`'s loop head: pending pairs, mark `processing`, missing criteria, drop `tried`, take up to `BATCH`. If nothing, go to `score`. Else split the CV with `split(...)` into parts and fan out one `judge` per part.
- **judge:** `Judge.assess(criteria, part)` for one part. Returns its verdicts to the merge key.
- **save:** save verdicts that are not `not_checked`, add them to `tried`, `refresh_answered`. A deleted CV stops the run (`Skip`, as today).
- **score:** mark each pair `ready`, or `failed` with `model_bad_reply` when criteria asked were left unanswered, and tell the caller to raise `model_bad_reply` (the rule added in PR #5).

### Wiring
- `RateJob.rate` builds the state, calls `graph.ainvoke(state, config)` and maps the result to the same raise/skip behaviour. The CV step passes the running config so the subgraph uses the batch's checkpointer and thread (per-invocation mode).
- Each node first runs the existing `gate` (pause check), so a pause stops between rating steps. Nodes are safe to run again: they read saved answers first.
- Each node calls `on_activity` with a sub-step name and detail. `batch_item` gets an optional `detail` column (migration `0015`, TEXT) shown in the "Doing" cell.
- `isolated` must let `GraphBubbleUp` (pause and resume signals) through instead of treating it as a failure; today it catches every exception. Test first.
- The legacy single-CV `"rate"` job runs the same subgraph without a checkpointer and without pause.

### Concurrency
Worker fan-out multiplies model calls: CVs at once × parts. `analysis_concurrency` stays the limit on CVs; parts of one CV run under the graph's `max_concurrency` of the outer run. A CV rarely has more than 2 or 3 parts; this is checked in the plan and noted in Settings help, not enforced separately.

### Failure
Unchanged: `isolated` retries temporary errors, a final failure records the code through `FailureRecorder`. A failure inside `judge` fails the CV, not the others.

## Tests
- Subgraph with fake `Judge`: one round, several rounds, long CV with parts merges best verdict, nothing to ask, deleted CV mid-run, criteria left out gives `model_bad_reply`.
- Pause between `plan` and `judge` then resume finishes without asking again what is saved (in-memory saver).
- `isolated` re-raises `GraphBubbleUp` and still fails ordinary errors.
- Same-output check: the existing `test_ratings.py` suite passes unchanged.
- Migration `0015` up and down; text-column test; activity presenter shows the detail.

## Left to the builder
- Exact sub-step labels and wording of the detail.
- Whether `plan` and `save` stay separate nodes if the code reads simpler merged.
- Passing the config into the step (closure or `get_config()`).

## Stage A (outline, own approval later)
Replace the `batch_item` writes with LangGraph's event stream: nodes emit `get_stream_writer` events, `BatchRunner._drive` consumes `astream_events` and the namespace of each event names the CV and sub-step. Needs a place to keep the latest state for the polling pages (events are live, the pages poll), so it will likely still write a small table; that is the question stage A must settle.
