# IdeaHub

IdeaHub is a community idea management platform for the CSCC club.
Built with Python, Flask, and SQLite from the "IdeaHub: system design" PDF (not included in the repository), it lets members propose, discuss, and review ideas, share suggestions, vote, and comment, while administrators review submissions and manage published ideas.

## Features

- Public feed of approved ideas, with search, category filters, and sorting
- Member registration, sign-in, and profile editing
- Idea creation, editing, withdrawal, and status tracking
- One vote per member per idea, with the option to withdraw a vote
- Idea discussions with comments
- Administrator review: approve, reject, feature, and archive ideas
- Responsive interface with light and dark themes

Profile pictures are supplied as web addresses; image uploads are not supported.

## Tech stack and security

- **Stack:** Python (built and tested with 3.13), Flask, SQLite, Jinja templates, HTML/CSS/JavaScript.
- **Passwords** are stored hashed, never as plain text.
- **SQL queries** are parameterized (no string concatenation), so user input cannot change a query.
- **Permissions** are checked on the server for every protected action (members, admin, and the owner of an idea or comment), not only by hiding buttons.
- **CSRF tokens** protect every form that changes data, and the session cookie is `HttpOnly` with `SameSite=Lax`.
- **User text** is escaped by the templates, so HTML typed into an idea, comment or profile is shown as text.
- Business rules from the system design are also enforced by the database itself (unique usernames and emails, one vote per member per idea, valid statuses). See "Business rules in the code" below.

## Run it

### Windows

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python create_admin.py
python app.py
```

- PowerShell may block `activate` ("running scripts is disabled"). Either use the normal Command Prompt (cmd), or skip activation and run `.venv\Scripts\python app.py`.

### Linux

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python create_admin.py
python app.py
```

Then open http://127.0.0.1:5000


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

## Known limitations

- Comments can be deleted but not edited.
- Email and password cannot be changed from the profile page.
- Profile pictures are web addresses only; there is no image upload.
- The `instance/` folder (database and secret key) is created on first run and must never be committed.

## About the code

Most of the code was written with AI assistance (Claude & GitHub Copilot). The author ran it, reviewed it, tested it with the automated suite and in the browser, and modified it.