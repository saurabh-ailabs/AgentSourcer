"""Local demo data (synthetic only): `uv run python -m app.seed`.

Creates a demo workspace and emails its admin an invite. Open the invite in Mailpit
(http://localhost:8025), then set a name and password.
"""

from sqlalchemy.exc import IntegrityError

from app.core import files
from app.modules.identity import service as identity

ADMIN_EMAIL = "admin@example.com"


def main() -> None:
    files.ensure_bucket()  # local file storage: bucket + browser CORS rule
    try:
        identity.create_workspace("Demo Recruiting", "demo", "in", "Asia/Kolkata", "INR",
                                  ADMIN_EMAIL)
    except IntegrityError:  # slug already taken
        print("Demo workspace already exists.")
        return
    print(f"Demo workspace created. Invite sent to {ADMIN_EMAIL}: open http://localhost:8025")


if __name__ == "__main__":
    main()
