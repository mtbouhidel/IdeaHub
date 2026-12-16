"""Votes and comments (BR05, BR06, BR07, BR08, BR15)."""
import sqlite3

from flask import Blueprint, abort, flash, g, redirect, request, url_for

from auth import login_required
from db import get_db
from ideas import (COMMENT_MAX, MAX_SQLITE_INT, can_view, fetch_idea,
                   get_visible_idea_or_404)

bp = Blueprint("interactions", __name__)


def closed_message(idea, what):
    """Why a vote or comment was refused (BR15 for archived ideas)."""
    if idea["status"] == "archived":
        return f"Archived ideas cannot receive new {what}."
    return f"Only published ideas can receive {what}."


def back_to(idea_id, anchor=None):
    return redirect(url_for("ideas.detail", idea_id=idea_id, _anchor=anchor))


@bp.route("/ideas/<int:idea_id>/vote", methods=("POST",))
@login_required                                    # BR05
def vote(idea_id):
    db = get_db()
    idea = get_visible_idea_or_404(db, idea_id)
    try:
        # One statement does the status check and the insert together: the row is only
        # inserted if the idea is approved right now (BR15 covers archived ideas too).
        # BR06: the UNIQUE (user_id, idea_id) rule in schema.sql raises IntegrityError
        # when the same member votes twice.
        cursor = db.execute(
            "INSERT INTO votes (user_id, idea_id) "
            "SELECT ?, id FROM ideas WHERE id = ? AND status = 'approved'",
            (g.user["id"], idea_id),
        )
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        flash("You have already voted for this idea.", "error")
    else:
        if cursor.rowcount:
            flash("Vote added.", "success")
        else:
            flash(closed_message(idea, "votes"), "error")
    return back_to(idea_id)


@bp.route("/ideas/<int:idea_id>/unvote", methods=("POST",))
@login_required
def unvote(idea_id):
    """BR07: withdraw my vote. The WHERE clause only matches MY vote, never someone else's."""
    db = get_db()
    get_visible_idea_or_404(db, idea_id)
    cursor = db.execute("DELETE FROM votes WHERE user_id = ? AND idea_id = ?",
                        (g.user["id"], idea_id))
    db.commit()
    flash("Vote removed." if cursor.rowcount else "You have no vote to remove.",
          "success" if cursor.rowcount else "error")
    return back_to(idea_id)


@bp.route("/ideas/<int:idea_id>/comments", methods=("POST",))
@login_required                                    # BR05
def comment(idea_id):
    db = get_db()
    idea = get_visible_idea_or_404(db, idea_id)
    content = request.form.get("content", "").replace("\r\n", "\n").strip()
    if not content:
        flash("A comment cannot be empty.", "error")
    elif len(content) > COMMENT_MAX:
        flash(f"A comment can have at most {COMMENT_MAX} characters.", "error")
    else:
        cursor = db.execute(                       # same "check status and insert" trick as votes
            "INSERT INTO comments (user_id, idea_id, content) "
            "SELECT ?, id, ? FROM ideas WHERE id = ? AND status = 'approved'",
            (g.user["id"], content, idea_id),
        )
        db.commit()
        if cursor.rowcount:
            flash("Comment posted.", "success")
        else:
            flash(closed_message(idea, "comments"), "error")
    return back_to(idea_id, "discussion")


@bp.route("/comments/<int:comment_id>/delete", methods=("POST",))
@login_required
def delete_comment(comment_id):
    """BR08: delete my own comment. The admin may delete any comment (moderation)."""
    db = get_db()
    comment = None
    if 0 < comment_id <= MAX_SQLITE_INT:
        comment = db.execute("SELECT id, user_id, idea_id FROM comments WHERE id = ?",
                             (comment_id,)).fetchone()
    if comment is None:
        abort(404)
    idea = fetch_idea(db, comment["idea_id"])
    if idea is None or not can_view(idea):         # comment on an idea this user cannot see
        abort(404)
    if comment["user_id"] != g.user["id"] and g.user["role"] != "admin":
        abort(403)
    db.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
    db.commit()
    flash("Comment deleted.", "success")
    return back_to(comment["idea_id"], "discussion")
