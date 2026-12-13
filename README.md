# IdeaHub

Community idea management platform (Python + Flask + SQLite). Built from the "IdeaHub: system design" PDF.
**Status: Stage 1 (accounts and permissions).** Ideas, voting and comments come in the next stages.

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
| `pages.py` | Home, profile, admin page |
| `create_admin.py` | Script that creates the admin account |
| `templates/` | HTML pages (Jinja) |
| `static/style.css` | Styles |
| `tests/` | Automated tests |
