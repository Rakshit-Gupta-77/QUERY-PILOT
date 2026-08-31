"""Grants (or revokes) platform-admin access for a user, by email.

There is intentionally no API endpoint that sets User.is_superadmin — the
very first admin, and any admin promotion after that, is a deliberate
out-of-band operation an operator runs directly against the database. Usage:

    python -m app.scripts.promote_admin someone@example.com
    python -m app.scripts.promote_admin someone@example.com --revoke
"""
import argparse
import asyncio

import structlog

from app.core.asyncio_windows import apply_windows_event_loop_policy

apply_windows_event_loop_policy()

from app.core.database import AsyncSessionLocal  # noqa: E402 -- must follow the policy call above
from app.repositories.user_repository import UserRepository  # noqa: E402

logger = structlog.get_logger(__name__)


async def promote_admin(email: str, *, revoke: bool = False) -> None:
    async with AsyncSessionLocal() as db:
        user = await UserRepository(db).get_by_email(email)
        if user is None:
            raise SystemExit(f"No user found with email {email!r}")
        user.is_superadmin = not revoke
        await db.commit()
        logger.info("admin.promoted" if not revoke else "admin.revoked", email=email, user_id=str(user.id))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("--revoke", action="store_true", help="Remove admin access instead of granting it")
    args = parser.parse_args()
    asyncio.run(promote_admin(args.email, revoke=args.revoke))
