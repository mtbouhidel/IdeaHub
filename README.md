# IdeaHub

Community idea management platform (Python + Flask + SQLite). Built from the "IdeaHub: system design" PDF.
**Status: Stage 2 (accounts, ideas, public feed, admin review).** Voting, comments, editing and withdrawing ideas come in Stage 3.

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
| `ideas.py` | Propose idea, My Ideas, idea details, the public feed query (search, category, sort) |
| `admin.py` | Admin dashboard and actions: approve, reject, pin, unpin, archive |
| `pages.py` | Home page (the feed) and profile |
| `create_admin.py` | Script that creates the admin account |
| `templates/` | HTML pages (Jinja) |
| `static/style.css` | Styles |
| `tests/` | Automated tests (`test_stage1.py` accounts, `test_stage2.py` ideas and admin) |

## Pages

| Address | Who | What |
|---|---|---|
| `/` | everyone | Public feed: approved ideas, pinned first; search, category, sort |
| `/ideas/<id>` | everyone (approved ideas); author and admin (their own other ideas) | Idea details |
| `/ideas/new` | members | Propose an idea (saved as pending) |
| `/my-ideas` | members | Your ideas with status and rejection reasons |
| `/admin` | admin only | Review pending ideas; pin, unpin, archive published ones |
