"""Simple pages. Stage 2 will add the feed, ideas and the real admin dashboard."""
from flask import Blueprint, render_template

from auth import admin_required, login_required

bp = Blueprint("pages", __name__)


@bp.route("/")
def index():
    return render_template("index.html")


@bp.route("/profile")
@login_required
def profile():
    return render_template("profile.html")


@bp.route("/admin")
@admin_required
def admin_dashboard():
    return render_template("admin.html")
