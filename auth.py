"""Accounts: sign up, log in, log out, and the permission checks (BR01, BR02, BR05)."""
import functools
import re
import sqlite3
from urllib.parse import urlsplit

from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db

bp = Blueprint("auth", __name__)

# ---- Input rules (change them here) -------------------------------------
USERNAME_RE = re.compile(r"[A-Za-z0-9_]{3,30}")      # letters, digits, underscore
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")   # very simple "looks like an email"
PASSWORD_MIN = 8
PASSWORD_MAX = 128

# Hash of a throwaway password. Used on "unknown user" logins so they take about
# as long as "wrong password" ones (otherwise timing reveals which usernames exist).
_DUMMY_HASH = generate_password_hash("throwaway-password")


def validate_new_account(username, email, password):
    """Return a list of error messages (empty list = input is fine)."""
    errors = []
    if not USERNAME_RE.fullmatch(username):
        errors.append("Username must be 3-30 characters: letters, numbers or underscore.")
    if len(email) > 254 or not EMAIL_RE.fullmatch(email):
        errors.append("Please enter a valid email address.")
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        errors.append(f"Password must be {PASSWORD_MIN}-{PASSWORD_MAX} characters long.")
    return errors


def create_user(db, username, email, password, role="member"):
    """Insert a user. The ? placeholders keep user input out of the SQL text (no SQL injection).
    Raises sqlite3.IntegrityError if the username or email already exists (BR01)."""
    try:
        cursor = db.execute(
            "INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, ?)",
            (username, email, generate_password_hash(password), role),
        )
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        raise
    return cursor.lastrowid


def safe_next(target):
    """Only allow redirecting back to a path on THIS site (blocks open-redirect tricks)."""
    if not target or not target.isprintable():
        return None
    if urlsplit(target).netloc or urlsplit(target).scheme:
        return None
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    return target


# ---- Who is logged in? ---------------------------------------------------
@bp.before_app_request
def load_logged_in_user():
    """Runs before every request: put the current user (or None) in g.user.
    The role is read from the database each time, never trusted from the cookie."""
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        g.user = get_db().execute(
            "SELECT id, username, email, full_name, bio, avatar_url, role, created_at "
            "FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if g.user is None:          # account no longer exists
            session.clear()


# ---- Permission checks (use as decorators on routes) ---------------------
def login_required(view):
    """BR05: only authenticated users. Visitors are sent to the login page."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "error")
            # Come back to this page after login (only possible for GET pages).
            next_url = request.full_path.rstrip("?") if request.method == "GET" else None
            return redirect(url_for("auth.login", next=next_url))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    """BR09 and friends: only the admin. Logged-in members get 403 Access denied."""
    @functools.wraps(view)
    def inner(*args, **kwargs):
        if g.user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return login_required(inner)


# ---- Pages ---------------------------------------------------------------
@bp.route("/register", methods=("GET", "POST"))
def register():
    if g.user:
        return redirect(url_for("pages.index"))
    username = email = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        errors = validate_new_account(username, email, password)
        db = get_db()
        if not errors:
            if db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
                errors.append("That username is already taken.")
            if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                errors.append("An account with that email already exists.")
        if not errors:
            try:
                # BR02: the role is NOT read from the form. Sign-up always makes a member.
                create_user(db, username, email, password, role="member")
            except sqlite3.IntegrityError:
                errors.append("That username or email is already registered.")
            else:
                flash("Account created. You can log in now.", "success")
                return redirect(url_for("auth.login"))
        for message in errors:
            flash(message, "error")
    return render_template("auth/register.html", username=username, email=email)


@bp.route("/login", methods=("GET", "POST"))
def login():
    if g.user:
        return redirect(url_for("pages.index"))
    next_url = safe_next(request.form.get("next") or request.args.get("next"))
    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT id, password_hash FROM users WHERE username = ? OR email = ?",
            (identifier, identifier),
        ).fetchone()
        # Always run one hash check, even for unknown users (see _DUMMY_HASH).
        hash_to_check = user["password_hash"] if user else _DUMMY_HASH
        password_ok = check_password_hash(hash_to_check, password)
        if user and password_ok:
            session.clear()                      # start a fresh session
            session["user_id"] = user["id"]
            return redirect(next_url or url_for("pages.index"))
        # Same message for "no such user" and "wrong password" on purpose.
        flash("Invalid username/email or password.", "error")
    return render_template("auth/login.html", next_url=next_url)


@bp.route("/logout", methods=("POST",))
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("pages.index"))
