"""First-install steps: create the database, import the LLM models with their providers and create the admin user.

Run by scripts/install.sh and scripts/install.ps1:
    python -m ez_llm_gateway.install --admin-email admin@example.com
The admin email is not stored in the configuration.
"""
import argparse
import sys

from ez_llm_gateway.auth import create_admin_user
from ez_llm_gateway.db import init_db
from ez_llm_gateway.initial_models import import_initial_models


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the database and the admin user.")
    parser.add_argument("--admin-email", required=True, help="Email address of the admin user")
    args = parser.parse_args()

    init_db()
    print("Database ready.")
    imported = import_initial_models()
    if imported:
        print(f"Imported {imported} LLM models and their providers from llm_models.json.")

    admin_email = args.admin_email
    try:
        password_file = create_admin_user(admin_email)
    except ValueError as exc:
        print(f"Admin user not created: {exc}", file=sys.stderr)
        return 1
    if password_file is None:
        print("An admin user already exists; skipped admin creation.")
    else:
        print(f"Admin user {admin_email.strip().lower()} created.")
        print(f"Temporary password saved to: {password_file}")
        print("Log in with it via POST /auth/login, then change it via POST /auth/change-password.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
