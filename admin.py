"""Admin dashboard and admin actions: approve, reject, pin, unpin, archive (BR09, BR10, BR12)."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from auth import admin_required          # every route below is admin-only, checked on the SERVER
from db import get_db
from ideas import IDEA_SELECT, fetch_idea

bp = Blueprint("admin", __name__)

REASON_MAX = 500


def change_idea(idea_id, sql, params, success, failure):
    """Run one UPDATE. The WHERE clause in `sql` also checks the idea's current status,
    so a wrong state (e.g. approving an already rejected idea) changes nothing:
    cursor.rowcount is 0 and we show the failure message."""
    db = get_db()
    if fetch_idea(db, idea_id) is None:
        abort(404)
    cursor = db.execute(sql, params)
    db.commit()
    flash(success if cursor.rowcount else failure, "success" if cursor.rowcount else "error")
    return redirect(url_for("admin.dashboard"))


@bp.route("/admin")
@admin_required
def dashboard():
    db = get_db()
    pending = db.execute(IDEA_SELECT + " WHERE i.status = 'pending' ORDER BY i.created_at, i.id").fetchall()
    published = db.execute(
        IDEA_SELECT + " WHERE i.status = 'approved' "
        "ORDER BY i.is_featured DESC, i.published_at DESC, i.id DESC"
    ).fetchall()
    return render_template("admin.html", pending=pending, published=published, REASON_MAX=REASON_MAX)


@bp.route("/admin/ideas/<int:idea_id>/approve", methods=("POST",))
@admin_required
def approve(idea_id):
    return change_idea(
        idea_id,
        "UPDATE ideas SET status = 'approved', rejection_reason = NULL, "
        "published_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP "
        "WHERE id = ? AND status = 'pending'",
        (idea_id,),
        "Idea approved and published.",
        "Only pending ideas can be approved.",
    )


@bp.route("/admin/ideas/<int:idea_id>/reject", methods=("POST",))
@admin_required
def reject(idea_id):
    reason = request.form.get("reason", "").strip()
    if not reason:                                           # BR12: a reason is required
        flash("A rejection reason is required.", "error")
        return redirect(url_for("admin.dashboard"))
    if len(reason) > REASON_MAX:
        flash(f"The reason must be at most {REASON_MAX} characters.", "error")
        return redirect(url_for("admin.dashboard"))
    return change_idea(
        idea_id,
        "UPDATE ideas SET status = 'rejected', rejection_reason = ?, "
        "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND status = 'pending'",
        (reason, idea_id),
        "Idea rejected. The author can read the reason in My Ideas.",
        "Only pending ideas can be rejected.",
    )


@bp.route("/admin/ideas/<int:idea_id>/pin", methods=("POST",))
@admin_required
def pin(idea_id):
    return change_idea(                                      # BR10: only approved ideas
        idea_id,
        "UPDATE ideas SET is_featured = 1 WHERE id = ? AND status = 'approved'",
        (idea_id,),
        "Idea pinned to the top of the feed.",
        "Only approved ideas can be pinned.",
    )


@bp.route("/admin/ideas/<int:idea_id>/unpin", methods=("POST",))
@admin_required
def unpin(idea_id):
    return change_idea(
        idea_id,
        "UPDATE ideas SET is_featured = 0 WHERE id = ? AND is_featured = 1",
        (idea_id,),
        "Idea unpinned.",
        "That idea is not pinned.",
    )


@bp.route("/admin/ideas/<int:idea_id>/archive", methods=("POST",))
@admin_required
def archive(idea_id):
    # is_featured is reset in the same UPDATE: the database refuses a featured idea
    # that is not approved (see the CHECK in schema.sql).
    return change_idea(
        idea_id,
        "UPDATE ideas SET status = 'archived', is_featured = 0, "
        "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND status = 'approved'",
        (idea_id,),
        "Idea archived. It is no longer public.",
        "Only approved ideas can be archived.",
    )
