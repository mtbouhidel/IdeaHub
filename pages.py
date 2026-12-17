"""Home page (the feed) and the profile pages (PDF: "manage name, username, biography and picture")."""
import sqlite3
from urllib.parse import urlsplit

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from auth import USERNAME_RE, login_required
from db import get_db
from ideas import CATEGORIES, SEARCH_MAX, SORTS, public_feed

bp = Blueprint("pages", __name__)

# ---- Profile rules you can change here ----------------------------------------
FULL_NAME_MAX = 80
BIO_MAX = 500
AVATAR_URL_MAX = 500
URL_FORBIDDEN_CHARS = set("\"'<>\\")        # quotes and brackets could break out of an HTML attribute


@bp.route("/")
def index():
    search = request.args.get("q", "").strip()[:SEARCH_MAX]
    category = request.args.get("category", "")
    sort = request.args.get("sort", "recent")
    if category not in CATEGORIES:       # ignore unknown values instead of failing
        category = ""
    if sort not in SORTS:
        sort = "recent"
    return render_template(
        "index.html", ideas=public_feed(search, category, sort),
        search=search, category=category, sort=sort, categories=CATEGORIES,
    )


@bp.route("/profile")
@login_required
def profile():
    return render_template("profile.html")


def avatar_url_error(url):
    """The picture is a web address (the PDF's users table has an avatar_url column).
    Only plain http(s) addresses are accepted. Returns an error message or None."""
    if len(url) > AVATAR_URL_MAX:
        return f"The picture address must be at most {AVATAR_URL_MAX} characters."
    if any(ch.isspace() or not ch.isprintable() or ch in URL_FORBIDDEN_CHARS for ch in url):
        return "The picture address cannot contain spaces, quotes or brackets."
    try:
        parts = urlsplit(url)
    except ValueError:
        return "The picture address is not valid."
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "The picture address must start with http:// or https://"
    if parts.username or parts.password:
        return "The picture address cannot contain a user name or password."
    return None


def validate_profile(username, full_name, bio, avatar_url):
    errors = []
    if not USERNAME_RE.fullmatch(username):
        errors.append("Username must be 3-30 characters: letters, numbers or underscore.")
    if len(full_name) > FULL_NAME_MAX or not full_name.isprintable():
        errors.append(f"Name must be at most {FULL_NAME_MAX} characters, on one line.")
    if len(bio) > BIO_MAX:
        errors.append(f"Biography must be at most {BIO_MAX} characters.")
    if avatar_url:
        message = avatar_url_error(avatar_url)
        if message:
            errors.append(message)
    return errors


def username_taken(db, username, user_id):
    """BR01: usernames are unique, ignoring upper/lower case. My own row does not count."""
    return db.execute("SELECT 1 FROM users WHERE username = ? AND id != ?",
                      (username, user_id)).fetchone() is not None


@bp.route("/profile/edit", methods=("GET", "POST"))
@login_required
def profile_edit():
    # Only these four fields can ever change. The role, email and password are never read
    # from this form, so a member cannot make themselves an admin by adding extra fields.
    form = {name: g.user[name] or "" for name in ("username", "full_name", "bio", "avatar_url")}
    if request.method == "POST":
        form = {name: request.form.get(name, "").replace("\r\n", "\n").strip() for name in form}
        errors = validate_profile(**form)
        db = get_db()
        if not errors and username_taken(db, form["username"], g.user["id"]):
            errors.append("That username is already taken.")
        if not errors:
            try:
                db.execute(
                    "UPDATE users SET username = ?, full_name = ?, bio = ?, avatar_url = ? WHERE id = ?",
                    (form["username"], form["full_name"] or None, form["bio"] or None,
                     form["avatar_url"] or None, g.user["id"]),
                )
                db.commit()
            except sqlite3.IntegrityError:        # someone took the name a moment ago
                db.rollback()
                errors.append("That username is already taken.")
            else:
                flash("Profile updated.", "success")
                return redirect(url_for("pages.profile"))
        for message in errors:
            flash(message, "error")
    return render_template("profile_edit.html", form=form, FULL_NAME_MAX=FULL_NAME_MAX,
                           BIO_MAX=BIO_MAX, AVATAR_URL_MAX=AVATAR_URL_MAX)
