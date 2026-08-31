import asyncio
import sys


def apply_windows_event_loop_policy() -> None:
    """psycopg's async mode requires a selector-based event loop; Windows defaults
    to ProactorEventLoop. Call this once, before any asyncio.run()/engine creation,
    from every process entrypoint (API, worker, scripts, alembic)."""
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
