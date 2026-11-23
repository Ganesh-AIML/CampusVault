"""Create the development users: 1 admin and the 3 fictional faculty who own the private sample
corpus (corpus/private/<owner>/). Safe to re-run: existing users are left alone unless
--reset-passwords is given.

Passwords: taken from the SEED_PASSWORD environment variable if set (same for every user, dev
only); otherwise a random one is generated per user and printed once.

Usage, from backend/ (database migrated):
    uv run python -m scripts.seed_users
    uv run python -m scripts.seed_users --reset-passwords
"""

from __future__ import annotations

import argparse
import asyncio
import os
import secrets
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import User, UserSettings
from app.db.session import create_engine, create_sessionmaker


@dataclass(frozen=True)
class SeedUser:
    email: str
    name: str
    role: str
    corpus_owner: str | None  # folder under corpus/private/ whose documents this user owns


SEED_USERS = (
    SeedUser("admin@tcet.example", "Sample Admin", "admin", None),
    SeedUser("anita.mehta@tcet.example", "Prof. Anita Mehta", "faculty", "faculty_mehta"),
    SeedUser("rohan.shah@tcet.example", "Prof. Rohan Shah", "faculty", "faculty_shah"),
    SeedUser("kavita.iyer@tcet.example", "Prof. Kavita Iyer", "faculty", "faculty_iyer"),
)


async def seed(engine: AsyncEngine, reset_passwords: bool = False) -> list[tuple[str, str]]:
    """Returns (email, note) per seed user; note is "exists", "SEED_PASSWORD" or a new password."""
    shared = os.environ.get("SEED_PASSWORD")
    results: list[tuple[str, str]] = []
    async with create_sessionmaker(engine)() as db:
        for su in SEED_USERS:
            user = await db.scalar(select(User).where(User.email == su.email))
            if user is not None and not reset_passwords:
                results.append((su.email, "exists"))
                continue
            password = shared or secrets.token_urlsafe(12)
            if user is None:
                user = User(
                    email=su.email,
                    name=su.name,
                    role=su.role,
                    is_active=True,
                    password_hash=hash_password(password),
                )
                db.add(user)
                await db.flush()
                db.add(UserSettings(user_id=user.id, web_search_mode="ask"))
            else:
                user.password_hash = hash_password(password)
            results.append((su.email, "SEED_PASSWORD" if shared else password))
        await db.commit()
    return results


async def _main(reset: bool) -> None:
    engine = create_engine(get_settings())
    try:
        for email, note in await seed(engine, reset):
            print(f"{email:28} {note}")
    finally:
        await engine.dispose()


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--reset-passwords", action="store_true")
    asyncio.run(_main(p.parse_args().reset_passwords))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
