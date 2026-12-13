"""Home page (the public feed) and the profile page."""
from flask import Blueprint, render_template, request

from auth import login_required
from ideas import CATEGORIES, SEARCH_MAX, SORTS, public_feed

bp = Blueprint("pages", __name__)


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
