"""Ideas: propose, My Ideas, idea details and the public feed query (BR03, BR04, BR05)."""
from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, url_for)

from auth import login_required
from db import get_db

bp = Blueprint("ideas", __name__)

# ---- Rules you can change here ---------------------------------------------
# The PDF says ideas have a category but doesn't list them. The first three come
# from its overview ("projects, events and improvements"); "Other" is my addition.
CATEGORIES = ["Project", "Event", "Improvement", "Other"]
TITLE_MIN, TITLE_MAX = 3, 120
DESCRIPTION_MIN, DESCRIPTION_MAX = 10, 2000
COMMENT_MAX = 1000
SEARCH_MAX = 100
MAX_SQLITE_INT = 2**63 - 1      # bigger numbers in a URL would crash SQLite
FORM_LIMITS = {"TITLE_MIN": TITLE_MIN, "TITLE_MAX": TITLE_MAX,
               "DESCRIPTION_MIN": DESCRIPTION_MIN, "DESCRIPTION_MAX": DESCRIPTION_MAX}

# Feed sort orders. These are fixed strings written by us (never user input);
# the visitor only picks a KEY ("recent" or "popular"), so no SQL injection is possible.
SORTS = {
    "recent": "i.published_at DESC, i.id DESC",
    "popular": "vote_count DESC, i.published_at DESC, i.id DESC",
}

# One query shape used everywhere ideas are listed. JOIN adds the author's username;
# the two sub-SELECTs count votes and comments. Callers add WHERE / ORDER BY after it.
IDEA_SELECT = """
SELECT i.id, i.user_id, i.title, i.description, i.category, i.status, i.is_featured,
       i.rejection_reason, i.created_at, i.published_at, i.updated_at,
       u.username AS author, u.avatar_url AS author_avatar,
       (SELECT COUNT(*) FROM votes v WHERE v.idea_id = i.id)    AS vote_count,
       (SELECT COUNT(*) FROM comments c WHERE c.idea_id = i.id) AS comment_count
FROM ideas i
JOIN users u ON u.id = i.user_id
"""


def fetch_idea(db, idea_id):
    """Return one idea row (with author and counts) or None."""
    if not 0 < idea_id <= MAX_SQLITE_INT:
        return None
    return db.execute(IDEA_SELECT + " WHERE i.id = ?", (idea_id,)).fetchone()


def like_pattern(term):
    """Turn a search term into a LIKE pattern, treating % _ and \\ as plain characters."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def public_feed(search="", category="", sort="recent"):
    """BR04: only approved ideas. BR11: featured ideas come first, then the chosen sort."""
    sql = IDEA_SELECT + " WHERE i.status = 'approved'"
    params = []
    if category in CATEGORIES:
        sql += " AND i.category = ?"
        params.append(category)
    if search:
        pattern = like_pattern(search)
        sql += " AND (i.title LIKE ? ESCAPE '\\' OR i.description LIKE ? ESCAPE '\\')"
        params += [pattern, pattern]
    sql += " ORDER BY i.is_featured DESC, " + SORTS.get(sort, SORTS["recent"])
    return get_db().execute(sql, params).fetchall()


def validate_idea(title, description, category):
    errors = []
    if not TITLE_MIN <= len(title) <= TITLE_MAX:
        errors.append(f"Title must be {TITLE_MIN}-{TITLE_MAX} characters long.")
    if not DESCRIPTION_MIN <= len(description) <= DESCRIPTION_MAX:
        errors.append(f"Description must be {DESCRIPTION_MIN}-{DESCRIPTION_MAX} characters long.")
    if category not in CATEGORIES:
        errors.append("Please choose a category from the list.")
    return errors


def can_view(idea):
    """Approved ideas are public. Any other status is visible only to its author and the admin."""
    if idea["status"] == "approved":
        return True
    if g.user is None:
        return False
    return g.user["role"] == "admin" or g.user["id"] == idea["user_id"]


def get_visible_idea_or_404(db, idea_id):
    """Fetch an idea the current user is allowed to see, otherwise 404 (never 403, so the
    existence of hidden ideas is not revealed). Used by every route that works on one idea."""
    idea = fetch_idea(db, idea_id)
    if idea is None or not can_view(idea):
        abort(404)
    return idea


def require_owner(idea):
    """BR08: members edit or delete only their own content. Not even the admin edits another
    person's idea (the admin moderates with approve / reject / archive instead)."""
    if idea["user_id"] != g.user["id"]:
        abort(403)


@bp.route("/ideas/new", methods=("GET", "POST"))
@login_required                                   # BR05: only logged-in users can submit
def propose():
    form = {"title": "", "description": "", "category": ""}
    if request.method == "POST":
        form = {name: request.form.get(name, "").replace("\r\n", "\n").strip() for name in form}
        errors = validate_idea(**form)
        if not errors:
            db = get_db()
            # BR03: the status is NOT taken from the form. The database default is 'pending'.
            db.execute(
                "INSERT INTO ideas (user_id, title, description, category) VALUES (?, ?, ?, ?)",
                (g.user["id"], form["title"], form["description"], form["category"]),
            )
            db.commit()
            flash("Idea submitted. It will appear on the feed after the admin approves it.", "success")
            return redirect(url_for("ideas.my_ideas"))
        for message in errors:
            flash(message, "error")
    return render_template(
        "ideas/new.html", form=form, categories=CATEGORIES, **FORM_LIMITS,
        heading="Propose an idea", submit_label="Submit for review",
        intro="The admin reviews every idea before it appears on the public feed.",
    )


@bp.route("/my-ideas")
@login_required
def my_ideas():
    ideas = get_db().execute(
        IDEA_SELECT + " WHERE i.user_id = ? ORDER BY i.created_at DESC, i.id DESC",
        (g.user["id"],),
    ).fetchall()
    return render_template("ideas/my.html", ideas=ideas)


@bp.route("/ideas/<int:idea_id>")
def detail(idea_id):
    db = get_db()
    idea = get_visible_idea_or_404(db, idea_id)      # 404 (not 403) for hidden ideas
    comments = db.execute(
        "SELECT c.id, c.user_id, c.content, c.created_at, u.username AS author "
        "FROM comments c JOIN users u ON u.id = c.user_id "
        "WHERE c.idea_id = ? ORDER BY c.created_at, c.id",
        (idea_id,),
    ).fetchall()
    has_voted = g.user is not None and db.execute(
        "SELECT 1 FROM votes WHERE user_id = ? AND idea_id = ?", (g.user["id"], idea_id)
    ).fetchone() is not None
    return render_template("ideas/detail.html", idea=idea, comments=comments,
                           has_voted=has_voted, COMMENT_MAX=COMMENT_MAX)


@bp.route("/ideas/<int:idea_id>/edit", methods=("GET", "POST"))
@login_required
def edit(idea_id):
    """BR13: a rejected idea can be edited and resubmitted. BR14: editing a published idea
    sends it back to pending and removes it from the feed. BR08: only the author edits."""
    db = get_db()
    idea = get_visible_idea_or_404(db, idea_id)
    require_owner(idea)
    if idea["status"] == "archived":
        flash("Archived ideas cannot be edited.", "error")
        return redirect(url_for("ideas.my_ideas"))

    form = {"title": idea["title"], "description": idea["description"], "category": idea["category"] or ""}
    if request.method == "POST":
        form = {name: request.form.get(name, "").replace("\r\n", "\n").strip() for name in form}
        errors = validate_idea(**form)
        if not errors:
            # The new status is fixed here, never read from the form. Whatever the old status
            # was, the idea goes back to 'pending' and the admin must review it again.
            # is_featured and published_at are reset in the same UPDATE (the database refuses
            # a featured idea that is not approved), and the old rejection reason is cleared.
            # The status check in WHERE stops edits to an idea archived a moment ago.
            cursor = db.execute(
                "UPDATE ideas SET title = ?, description = ?, category = ?, status = 'pending', "
                "rejection_reason = NULL, is_featured = 0, published_at = NULL, "
                "updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND user_id = ? AND status IN ('pending', 'rejected', 'approved')",
                (form["title"], form["description"], form["category"], idea_id, g.user["id"]),
            )
            db.commit()
            if not cursor.rowcount:
                flash("This idea can no longer be edited.", "error")
            elif idea["status"] == "approved":
                flash("Idea updated. It is back in review and hidden from the feed until the admin approves it again.", "success")
            elif idea["status"] == "rejected":
                flash("Idea resubmitted for review.", "success")
            else:
                flash("Idea updated. It is still waiting for review.", "success")
            return redirect(url_for("ideas.my_ideas"))
        for message in errors:
            flash(message, "error")

    if idea["status"] == "approved":
        notice = ("This idea is published. Saving your changes sends it back to review, and it "
                  "leaves the public feed until the admin approves it again.")
    elif idea["status"] == "rejected":
        notice = "Saving your changes sends the idea back to the admin for review."
    else:
        notice = None
    return render_template(
        "ideas/new.html", form=form, categories=CATEGORIES, **FORM_LIMITS, notice=notice,
        reason=idea["rejection_reason"] if idea["status"] == "rejected" else None,
        heading="Edit your idea",
        submit_label="Resubmit for review" if idea["status"] == "rejected" else "Save changes",
        intro=None,
    )


@bp.route("/ideas/<int:idea_id>/delete", methods=("POST",))
@login_required
def delete(idea_id):
    """BR08: withdraw (delete) your own idea. Its votes and comments are deleted with it
    (ON DELETE CASCADE in schema.sql)."""
    db = get_db()
    idea = get_visible_idea_or_404(db, idea_id)
    require_owner(idea)
    db.execute("DELETE FROM ideas WHERE id = ? AND user_id = ?", (idea_id, g.user["id"]))
    db.commit()
    flash("Idea withdrawn.", "success")
    return redirect(url_for("ideas.my_ideas"))
