# IdeaHub

Community idea management platform (Python + Flask + SQLite). Built from the "IdeaHub: system design" PDF.
**Status: Stage 3.1 (accounts, profile, ideas, public feed, admin review, votes, comments, edit and withdraw).**
Not built: editing a comment (you can delete it), changing your email or password, uploading a picture file (the picture is a web address).

## Run it (Windows, from this folder)

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python create_admin.py
python app.py
```

Then open http://127.0.0.1:5000

- PowerShell may block `activate` ("running scripts is disabled"). Either use the normal Command Prompt (cmd), or skip activation and run `.venv\Scripts\python app.py`.
- `create_admin.py` creates the owner account (asks for username, email, password). Run it once.
- The database and the secret key are created automatically in `instance/` (not committed to git).

## Run the tests

```
python -m unittest -v
```

## Files

| File | What it does |
|---|---|
| `app.py` | Creates the app, loads config, CSRF protection, error pages |
| `db.py` | Opens the SQLite database, creates tables from `schema.sql` |
| `schema.sql` | The 4 tables (users, ideas, votes, comments) and their rules |
| `auth.py` | Sign up, log in, log out, `login_required` and `admin_required` |
| `ideas.py` | Propose, edit, withdraw, My Ideas, idea details, the public feed query (search, category, sort) |
| `interactions.py` | Vote, withdraw a vote, post a comment, delete a comment |
| `admin.py` | Admin dashboard and actions: approve, reject, pin, unpin, archive |
| `pages.py` | Home page (the feed), profile and profile editing |
| `create_admin.py` | Script that creates the admin account |
| `templates/` | HTML pages (Jinja) |
| `static/style.css` | Styles |
| `tests/` | Automated tests (`test_stage1.py` accounts, `test_stage2.py` ideas and admin, `test_stage3.py` votes, comments, edit, withdraw, `test_stage31.py` profile) |

## Pages

| Address | Who | What |
|---|---|---|
| `/` | everyone | Public feed: approved ideas, pinned first; search, category, sort |
| `/ideas/<id>` | everyone (approved ideas); author and admin (their own other ideas) | Idea details, vote, discussion |
| `/ideas/<id>/edit` | the author only | Edit an idea. Rejected: resubmit. Published: goes back to review |
| `/ideas/new` | members | Propose an idea (saved as pending) |
| `/profile` | members | Your profile: name, username, bio, picture |
| `/profile/edit` | members | Edit those four fields (email, role and password cannot be changed here) |
| `/my-ideas` | members | Your ideas with status and rejection reasons |
| `/admin` | admin only | Review pending ideas; pin, unpin, archive published ones |

## Rules you can change

- Categories, title, description and comment length limits: top of `ideas.py`.
- Password length and username format: top of `auth.py`.
- Name, biography and picture-address limits: top of `pages.py`.
- How many characters of a description show on the feed: `truncate(200)` in `templates/index.html`.

## Business rules in the code

| Rule | Where |
|---|---|
| BR03 new ideas are pending | `propose()` in `ideas.py` (status is never read from the form) |
| BR04, BR11 public feed | `public_feed()` in `ideas.py` |
| BR01 unique username (also when renaming) | `username_taken()` in `pages.py` and `UNIQUE` in `schema.sql` |
| BR05 login needed | `@login_required` in `auth.py` on every member route |
| BR06 one vote per idea | `UNIQUE (user_id, idea_id)` in `schema.sql`, handled in `vote()` |
| BR07 withdraw a vote | `unvote()` in `interactions.py` |
| BR08 own content only | `require_owner()` in `ideas.py`, owner check in `delete_comment()` |
| BR09, BR10, BR12 admin actions | `admin.py` (and CHECK rules in `schema.sql`) |
| BR13, BR14 edit and resubmit | `edit()` in `ideas.py` |
| BR15 archived ideas closed | status check inside the INSERT in `vote()` and `comment()` |
