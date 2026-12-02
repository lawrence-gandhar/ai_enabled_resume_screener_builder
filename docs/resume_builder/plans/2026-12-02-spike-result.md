# LangGraph spike result (2026-12-02)

Throwaway script, not committed. langgraph 1.2.25, langgraph-checkpoint-postgres 3.2.1, Python 3.12.7, a throwaway pgvector Postgres.

| # | Question | Answer |
|---|---|---|
| 1 | Does `max_concurrency` limit `Send` workers? | **Yes.** 6 workers with `max_concurrency=2` peaked at 2; without it, at 6. |
| 2 | Does `close` run when a worker returns a failed outcome? | **Yes.** It ran with all 6 outcomes, 1 of them failed. |
| 3a | Does `RetryPolicy` retry a node? | **Yes.** A node failing twice with a transient error succeeded on the third call. |
| 3b | What happens when a policy is exhausted? | **The run raises and the sibling workers are cancelled**: none of the siblings' outcomes were saved, and a resume re-ran all three. |
| 4 | Does a restarted thread skip finished workers? | **Yes.** After one worker crashed, the second run re-ran only that worker. |
| 5 | Does `interrupt()` in 3 parallel workers stop the run, and does one resume continue all? | **Interrupts stop the run (3 interrupts, unique ids). A scalar `Command(resume=True)` is refused** ("must specify the interrupt id"). Resuming with `Command(resume={interrupt_id: value, ...})` for every pending interrupt continues all three. |
| 6 | Does the Postgres saver work with a fresh connection per job? | **Yes.** Two separate runs and a read-back in a third connection all worked after `setup()`. |

## Decisions
- **Retry:** because of 3b, `isolated` retries transient errors inside the wrapper, using the attempts and pauses defined once in `TRANSIENT`, and returns a failed outcome when they run out. `RetryPolicy` is not put on the nodes.
- **Pause:** `gate` uses `interrupt()`. `BatchRunner.resume` reads the pending interrupts from the saved state and resumes with a mapping of every interrupt id (check 5).
- **Limit:** `max_concurrency` in the run config; no semaphore is needed.
- **Resume after a crash:** continue the same `thread_id` with `None` input (check 4).

No public signature in the plan changes.
