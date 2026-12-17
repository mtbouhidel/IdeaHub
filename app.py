"""IdeaHub: creates the Flask app. Run it with:  python app.py"""
import hmac
import os
import secrets
from datetime import datetime, timezone

from flask import Flask, abort, render_template, request, session

import admin
import auth
import db
import ideas
import interactions
import pages


def _load_secret_key(instance_path):
    """The secret key signs the login cookie. Use the IDEAHUB_SECRET_KEY environment
    variable if set; otherwise create a random key once and keep it in instance/secret_key."""
    from_env = os.environ.get("IDEAHUB_SECRET_KEY")
    if from_env:
        return from_env
    path = os.path.join(instance_path, "secret_key")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            key = f.read().strip()
        if key:
            return key
    key = secrets.token_hex(32)
    with open(path, "w", encoding="utf-8") as f:
        f.write(key)
    return key


def csrf_token():
    """A random per-session token. Every POST form must send it back (see check_csrf)."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["_csrf_token"] = token
    return token


def time_ago(value):
    try:
        published = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return value or ""
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    elapsed = datetime.now(timezone.utc) - published.astimezone(timezone.utc)
    seconds = max(0, int(elapsed.total_seconds()))
    for interval, unit in (
        (365 * 24 * 60 * 60, "year"),
        (30 * 24 * 60 * 60, "month"),
        (7 * 24 * 60 * 60, "week"),
        (24 * 60 * 60, "day"),
        (60 * 60, "hour"),
        (60, "minute"),
    ):
        if seconds >= interval:
            count = seconds // interval
            return f"{count} {unit}{'' if count == 1 else 's'} ago"
    return "just now"


def create_app(test_config=None):
    app = Flask(__name__)
    os.makedirs(app.instance_path, exist_ok=True)       # <project>/instance holds DB + key
    app.config.from_mapping(
        DATABASE=os.path.join(app.instance_path, "ideahub.sqlite"),
        SESSION_COOKIE_SAMESITE="Lax",                  # extra protection against CSRF
    )
    if test_config is not None:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _load_secret_key(app.instance_path)

    db.init_app(app)
    app.register_blueprint(auth.bp)
    app.register_blueprint(pages.bp)
    app.register_blueprint(ideas.bp)
    app.register_blueprint(interactions.bp)
    app.register_blueprint(admin.bp)

    # Make {{ csrf_token() }} available in every template.
    app.jinja_env.globals["csrf_token"] = csrf_token
    # {{ some_timestamp|day }} shows only the date part ("2026-12-13 10:30:00" -> "2026-12-13").
    app.jinja_env.filters["day"] = lambda value: value[:10] if value else ""
    app.jinja_env.filters["timeago"] = time_ago

    @app.before_request
    def check_csrf():
        """Reject any POST whose form does not carry this session's CSRF token."""
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            expected = session.get("_csrf_token", "")
            sent = request.form.get("csrf_token", "")
            if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
                abort(400)

    def error_page(code, title, message):
        def handler(error):
            return render_template("error.html", code=code, title=title, message=message), code
        return handler

    app.register_error_handler(400, error_page(
        400, "Request not accepted",
        "The form expired or was not valid. Go back, reload the page and try again."))
    app.register_error_handler(403, error_page(
        403, "Access denied", "You do not have permission to open this page."))
    app.register_error_handler(404, error_page(
        404, "Page not found", "We could not find the page you asked for."))
    app.register_error_handler(405, error_page(
        405, "Method not allowed", "This address does not accept that kind of request."))

    return app


if __name__ == "__main__":
    # debug=True: auto-reload + detailed errors. For local development only.
    create_app().run(debug=True)
