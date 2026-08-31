"""Local dev entrypoint for running the API directly on Windows (outside Docker).

uvicorn's CLI creates its event loop (asyncio.run) before importing the app module,
so setting the Windows event-loop policy inside app/main.py is too late for psycopg's
async driver. Setting it here, before uvicorn is even imported, fixes that. In Docker
(Linux) this has no effect and isn't needed — `uvicorn app.main:app` there works as-is.

reload is deliberately off here: uvicorn's --reload on Windows uses multiprocessing
spawn (no fork()), and if the old worker isn't cleanly torn down, a new run can fail
to rebind the port while an orphaned worker from a previous run keeps serving stale
code with no obvious error. Restart this script manually after changes, or develop
inside Docker (`docker compose up`) where --reload works normally on Linux.
"""

from app.core.asyncio_windows import apply_windows_event_loop_policy

apply_windows_event_loop_policy()

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)
