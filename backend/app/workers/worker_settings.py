from arq import cron
from arq.connections import RedisSettings

from app.core.asyncio_windows import apply_windows_event_loop_policy

apply_windows_event_loop_policy()

from app.core.config import settings  # noqa: E402 -- must follow the policy call above
from app.workers.tasks import expire_trials  # noqa: E402


class WorkerSettings:
    functions = [expire_trials]
    cron_jobs = [cron(expire_trials, hour=None, minute=set(range(0, 60, 15)))]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
