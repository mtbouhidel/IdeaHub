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
SEARCH_MAX = 100
MAX_SQLITE_INT = 2**63 - 1      # bigger numbers in a URL would crash SQLite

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
       u.username AS author,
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
        "ideas/new.html", form=form, categories=CATEGORIES,
        TITLE_MIN=TITLE_MIN, TITLE_MAX=TITLE_MAX,
        DESCRIPTION_MIN=DESCRIPTION_MIN, DESCRIPTION_MAX=DESCRIPTION_MAX,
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
    idea = fetch_idea(db, idea_id)
    # 404 (not 403) for hidden ideas, so nobody can discover that a pending idea exists.
    if idea is None or not can_view(idea):
        abort(404)
    comments = db.execute(
        "SELECT c.content, c.created_at, u.username AS author "
        "FROM comments c JOIN users u ON u.id = c.user_id "
        "WHERE c.idea_id = ? ORDER BY c.created_at, c.id",
        (idea_id,),
    ).fetchall()
    return render_template("ideas/detail.html", idea=idea, comments=comments)
