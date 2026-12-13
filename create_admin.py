"""Create the owner (admin) account. The PDF says it is created separately from sign-up.

Usage:   python create_admin.py
It asks for username, email and password (the password is not shown while typing).
"""
import argparse
import getpass
import sqlite3
import sys

from app import create_app
from auth import create_user, validate_new_account
from db import get_db


def main(argv=None, app=None):
    parser = argparse.ArgumentParser(description="Create the IdeaHub admin (owner) account.")
    parser.add_argument("--username", help="skip the username question")
    parser.add_argument("--email", help="skip the email question")
    parser.add_argument("--force", action="store_true",
                        help="create another admin even if one already exists")
    args = parser.parse_args(argv)

    app = app or create_app()
    with app.app_context():
        db = get_db()
        existing = db.execute("SELECT username FROM users WHERE role = 'admin'").fetchone()
        if existing and not args.force:
            print(f"An admin already exists ({existing['username']}). "
                  "Use --force if you really want another one.")
            return 1

        username = (args.username or input("Admin username: ")).strip()
        email = (args.email or input("Admin email: ")).strip().lower()
        password = getpass.getpass("Admin password: ")
        if password != getpass.getpass("Repeat password: "):
            print("The two passwords do not match.")
            return 1

        errors = validate_new_account(username, email, password)
        if errors:
            for message in errors:
                print("-", message)
            return 1
        try:
            create_user(db, username, email, password, role="admin")
        except sqlite3.IntegrityError:
            print("That username or email is already used by another account.")
            return 1
    print(f"Admin account '{username}' created. You can log in now.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
