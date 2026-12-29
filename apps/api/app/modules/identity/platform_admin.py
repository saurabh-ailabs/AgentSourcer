"""Make a user a platform admin, or stop them being one (platform tooling, not the app).

    uv run python -m app.modules.identity.platform_admin add you@example.com
    uv run python -m app.modules.identity.platform_admin remove you@example.com

Runs as the owner role: the app role can only read identity.platform_admins.
"""

import sys

from sqlalchemy import create_engine, text

from app.core.config import settings


def main(action: str, email: str) -> None:
    with create_engine(settings.migration_database_url).begin() as c:
        user = c.execute(text("SELECT id FROM identity.users WHERE email = :e"),
                         {"e": email}).scalar()
        if user is None:
            sys.exit(f"No account with that email: {email}")
        if action == "add":
            c.execute(text("INSERT INTO identity.platform_admins (user_id) VALUES (:u)"
                           " ON CONFLICT DO NOTHING"), {"u": user})
        else:
            c.execute(text("DELETE FROM identity.platform_admins WHERE user_id = :u"), {"u": user})
    print(f"{email}: platform admin {'on' if action == 'add' else 'off'}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("add", "remove"):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
