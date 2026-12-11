"""Create the additive OAuth identity table on the live SQLite database.

The production deploy path intentionally runs small, idempotent migrations
while the previous API remains online. This keeps the OAuth release compatible
with the existing blue/green deployment process.
"""

from models.auth_models import OAuthIdentity
from models.database import engine


def main() -> None:
    OAuthIdentity.__table__.create(bind=engine, checkfirst=True)
    print("OAuth identity schema is ready.")


if __name__ == "__main__":
    main()

