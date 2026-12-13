"""Stage 1 tests: accounts, permissions, security basics, database rules.
Run from the project folder with:   python -m unittest -v
"""
import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from unittest import mock

from werkzeug.security import check_password_hash

import create_admin
from app import create_app
from auth import create_user
from db import get_db

TOKEN_RE = re.compile(r'name="csrf_token" value="([^"]+)"')
PASSWORD = "Passw0rd-test"          # 13 characters


class IdeaHubTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "test.sqlite")
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-key", "DATABASE": self.db_path})
        self.client = self.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- helpers ----
    def token(self, client):
        """Fetch a page that contains a form and read its CSRF token."""
        response = client.get("/login")
        if response.status_code == 302:                 # already logged in
            response = client.get("/profile")
        return TOKEN_RE.search(response.get_data(as_text=True)).group(1)

    def post(self, path, data=None, client=None, token=True, **kwargs):
        client = client or self.client
        data = dict(data or {})
        if token is True:
            data["csrf_token"] = self.token(client)
        elif token is not False:
            data["csrf_token"] = token
        return client.post(path, data=data, **kwargs)

    def register(self, username="alice", email="alice@example.com", password=PASSWORD, client=None, **extra):
        data = {"username": username, "email": email, "password": password, **extra}
        return self.post("/register", data, client=client)

    def login(self, identifier="alice", password=PASSWORD, client=None, **extra):
        data = {"identifier": identifier, "password": password, **extra}
        return self.post("/login", data, client=client)

    def query(self, sql, params=()):
        connection = sqlite3.connect(self.db_path)
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def make_member_and_login(self, username="alice"):
        self.register(username, f"{username}@example.com")
        self.login(username)

    def make_admin_and_login(self):
        with self.app.app_context():
            create_user(get_db(), "owner", "owner@example.com", PASSWORD, role="admin")
        self.login("owner")


class DatabaseTests(IdeaHubTestCase):
    def test_four_tables_exist(self):
        names = {row[0] for row in self.query("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"users", "ideas", "votes", "comments"} <= names)

    def test_database_enforces_the_rules(self):
        with self.app.app_context():
            db = get_db()
            alice = create_user(db, "alice", "alice@example.com", PASSWORD)
            bob = create_user(db, "bob", "bob@example.com", PASSWORD)

            def insert_idea(user_id, status="pending", reason=None, featured=0):
                return db.execute(
                    "INSERT INTO ideas (user_id, title, description, status, rejection_reason, is_featured) "
                    "VALUES (?, 't', 'd', ?, ?, ?)", (user_id, status, reason, featured))

            # foreign keys are really enforced (PRAGMA foreign_keys = ON)
            with self.assertRaises(sqlite3.IntegrityError):
                insert_idea(999)
            idea_id = insert_idea(alice).lastrowid
            self.assertEqual(db.execute("SELECT status FROM ideas WHERE id = ?", (idea_id,)).fetchone()[0],
                             "pending")                                    # BR03 default

            with self.assertRaises(sqlite3.IntegrityError):                # invalid status
                insert_idea(alice, status="weird")
            with self.assertRaises(sqlite3.IntegrityError):                # BR12: no reason
                insert_idea(alice, status="rejected")
            with self.assertRaises(sqlite3.IntegrityError):                # BR12: blank reason
                insert_idea(alice, status="rejected", reason="   ")
            insert_idea(alice, status="rejected", reason="Too vague")      # allowed
            with self.assertRaises(sqlite3.IntegrityError):                # BR10: pending can't be featured
                insert_idea(alice, status="pending", featured=1)
            insert_idea(alice, status="approved", featured=1)              # allowed

            # BR06: the same user can't vote twice on the same idea
            db.execute("INSERT INTO votes (user_id, idea_id) VALUES (?, ?)", (bob, idea_id))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO votes (user_id, idea_id) VALUES (?, ?)", (bob, idea_id))
            db.execute("INSERT INTO votes (user_id, idea_id) VALUES (?, ?)", (alice, idea_id))  # other user OK

            # comments must point to an existing idea and user
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO comments (user_id, idea_id, content) VALUES (?, 999, 'x')", (alice,))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO comments (user_id, idea_id, content) VALUES (999, ?, 'x')", (idea_id,))

            # invalid role
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO users (username, email, password_hash, role) "
                           "VALUES ('x', 'x@example.com', 'h', 'superuser')")

    def test_starting_twice_keeps_existing_data(self):
        self.register()
        create_app({"TESTING": True, "SECRET_KEY": "test-key", "DATABASE": self.db_path})   # "restart"
        self.assertEqual(len(self.query("SELECT id FROM users")), 1)       # Reliability: data survives


class RegistrationTests(IdeaHubTestCase):
    def test_signup_creates_a_member(self):
        response = self.register()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/login"))
        self.assertEqual(self.query("SELECT username, email, role FROM users"),
                         [("alice", "alice@example.com", "member")])

    def test_br01_username_and_email_must_be_unique_ignoring_case(self):
        self.register()
        same_username = self.register("ALICE", "other@example.com")
        self.assertIn("already taken", same_username.get_data(as_text=True))
        same_email = self.register("someone_else", "ALICE@EXAMPLE.COM")
        self.assertIn("already exists", same_email.get_data(as_text=True))
        self.assertEqual(len(self.query("SELECT id FROM users")), 1)

    def test_br02_signup_cannot_create_an_admin(self):
        self.register("mallory", "mallory@example.com", role="admin", is_admin="1")
        self.assertEqual(self.query("SELECT role FROM users WHERE username = 'mallory'"), [("member",)])

    def test_password_is_stored_hashed(self):
        self.register()
        stored = self.query("SELECT password_hash FROM users")[0][0]
        print(f"\n    (stored hash starts with: {stored.split('$')[0]})")
        self.assertNotEqual(stored, PASSWORD)
        self.assertNotIn(PASSWORD, stored)
        self.assertTrue(stored.startswith(("scrypt:", "pbkdf2:")))
        self.assertTrue(check_password_hash(stored, PASSWORD))
        self.assertFalse(check_password_hash(stored, "wrong-password"))

    def test_invalid_input_is_rejected(self):
        bad_inputs = [
            ("ab", "a@example.com", PASSWORD),                   # username too short
            ("has space", "a@example.com", PASSWORD),            # bad characters
            ("a" * 31, "a@example.com", PASSWORD),               # username too long
            ("alice", "not-an-email", PASSWORD),                 # bad email
            ("alice", "a@b", PASSWORD),                          # no dot in domain
            ("alice", "a@example.com", "short1"),                # password too short
            ("alice", "a@example.com", "x" * 129),               # password too long
            ("", "", ""),                                        # everything empty
        ]
        for username, email, password in bad_inputs:
            with self.subTest(username=username, email=email, password_length=len(password)):
                response = self.register(username, email, password)
                self.assertEqual(response.status_code, 200)      # form shown again with errors
        self.assertEqual(self.query("SELECT id FROM users"), [])

    def test_user_input_is_escaped_in_the_page(self):
        payload = '"><script>alert(1)</script>'
        page = self.register(payload, "a@example.com").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)


class LoginTests(IdeaHubTestCase):
    def test_login_makes_member_features_available(self):
        self.register()
        response = self.login()
        self.assertEqual(response.status_code, 302)
        profile = self.client.get("/profile")
        self.assertEqual(profile.status_code, 200)
        html = profile.get_data(as_text=True)
        self.assertIn("alice@example.com", html)
        self.assertIn("Log out (alice)", html)

    def test_login_with_email_works_too(self):
        self.register()
        self.login("ALICE@example.com")
        self.assertEqual(self.client.get("/profile").status_code, 200)

    def test_wrong_password_and_unknown_user_give_the_same_message(self):
        self.register()
        for identifier, password in [("alice", "wrong-password"), ("nobody", PASSWORD)]:
            with self.subTest(identifier=identifier):
                response = self.login(identifier, password)
                self.assertEqual(response.status_code, 200)
                self.assertIn("Invalid username/email or password.", response.get_data(as_text=True))
                with self.client.session_transaction() as session:
                    self.assertNotIn("user_id", session)

    def test_sql_injection_attempts_fail(self):
        self.register()
        attempts = [("' OR 1=1 --", "x"), ("alice' --", "x"), ("alice", "' OR '1'='1"),
                    ("' OR ''='", "' OR ''='"), ("alice'; DROP TABLE users; --", "x")]
        for identifier, password in attempts:
            with self.subTest(identifier=identifier, password=password):
                self.login(identifier, password)
                with self.client.session_transaction() as session:
                    self.assertNotIn("user_id", session)
        self.assertEqual(len(self.query("SELECT id FROM users")), 1)       # table still there

    def test_session_cookie_flags(self):
        self.register()
        cookies = " ".join(self.login().headers.getlist("Set-Cookie"))
        self.assertIn("HttpOnly", cookies)
        self.assertIn("SameSite=Lax", cookies)

    def test_logout_needs_post_and_ends_the_session(self):
        self.make_member_and_login()
        self.assertEqual(self.client.get("/logout").status_code, 405)
        self.assertEqual(self.client.get("/profile").status_code, 200)     # still logged in
        self.assertEqual(self.post("/logout").status_code, 302)
        self.assertEqual(self.client.get("/profile").status_code, 302)     # logged out now

    def test_logged_in_users_are_sent_away_from_login_and_signup(self):
        self.make_member_and_login()
        self.assertEqual(self.client.get("/login").status_code, 302)
        self.assertEqual(self.client.get("/register").status_code, 302)

    def test_next_parameter_only_allows_local_paths(self):
        self.register()
        self.login(next="/profile")
        self.assertTrue(self.client.get("/profile").status_code == 200)
        self.post("/logout")
        for evil in ["https://evil.example/", "//evil.example/", "/\\evil.example", "javascript:alert(1)"]:
            with self.subTest(next=evil):
                response = self.login(next=evil)
                location = response.headers["Location"]
                self.assertEqual(location, "/")                              # fell back to home
                self.post("/logout")

    def test_stale_session_of_a_deleted_user_counts_as_logged_out(self):
        self.make_member_and_login()
        connection = sqlite3.connect(self.db_path)
        connection.execute("DELETE FROM users")
        connection.commit()
        connection.close()
        self.assertEqual(self.client.get("/profile").status_code, 302)


class PermissionTests(IdeaHubTestCase):
    def test_br05_visitors_are_redirected_to_login(self):
        for path in ["/profile", "/admin"]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertIn(f"/login?next={path}", response.headers["Location"])

    def test_members_cannot_open_the_admin_page(self):
        self.make_member_and_login()
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 403)
        self.assertIn("Access denied", response.get_data(as_text=True))

    def test_admin_can_open_the_admin_page(self):
        self.make_admin_and_login()
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Admin dashboard", response.get_data(as_text=True))

    def test_admin_link_only_shown_to_admins(self):
        self.make_member_and_login()
        self.assertNotIn("/admin", self.client.get("/profile").get_data(as_text=True))

    def test_role_is_read_from_the_database_on_every_request(self):
        self.make_member_and_login()
        self.assertEqual(self.client.get("/admin").status_code, 403)
        connection = sqlite3.connect(self.db_path)
        connection.execute("UPDATE users SET role = 'admin' WHERE username = 'alice'")
        connection.commit()
        connection.close()
        self.assertEqual(self.client.get("/admin").status_code, 200)       # no re-login needed


class CsrfTests(IdeaHubTestCase):
    def test_posts_without_a_valid_token_are_rejected(self):
        form = {"username": "alice", "email": "alice@example.com", "password": PASSWORD}
        self.assertEqual(self.post("/register", form, token=False).status_code, 400)
        self.client.get("/login")                                            # session now has a token
        self.assertEqual(self.post("/register", form, token="wrong-token").status_code, 400)
        self.assertEqual(self.post("/register", form, token="é").status_code, 400)   # non-ASCII: 400, not 500
        self.assertEqual(self.post("/login", {"identifier": "a", "password": "b"}, token=False).status_code, 400)
        self.assertEqual(self.query("SELECT id FROM users"), [])             # nothing was created

    def test_logout_without_token_is_rejected(self):
        self.make_member_and_login()
        self.assertEqual(self.post("/logout", token=False).status_code, 400)
        self.assertEqual(self.client.get("/profile").status_code, 200)       # still logged in


class CreateAdminScriptTests(IdeaHubTestCase):
    def run_script(self, *args, passwords=(PASSWORD, PASSWORD)):
        with mock.patch("getpass.getpass", side_effect=list(passwords)):
            return create_admin.main(list(args), app=self.app)

    def test_creates_one_admin_who_can_log_in(self):
        self.assertEqual(self.run_script("--username", "owner", "--email", "owner@example.com"), 0)
        self.assertEqual(self.query("SELECT username, role FROM users"), [("owner", "admin")])
        self.login("owner")
        self.assertEqual(self.client.get("/admin").status_code, 200)

    def test_refuses_a_second_admin_unless_forced(self):
        self.run_script("--username", "owner", "--email", "owner@example.com")
        self.assertEqual(self.run_script("--username", "owner2", "--email", "o2@example.com"), 1)
        self.assertEqual(len(self.query("SELECT id FROM users")), 1)
        self.assertEqual(self.run_script("--force", "--username", "owner2", "--email", "o2@example.com"), 0)
        self.assertEqual(len(self.query("SELECT id FROM users WHERE role = 'admin'")), 2)

    def test_rejects_mismatched_and_weak_passwords_and_duplicates(self):
        args = ("--username", "owner", "--email", "owner@example.com")
        self.assertEqual(self.run_script(*args, passwords=(PASSWORD, "different-one")), 1)
        self.assertEqual(self.run_script(*args, passwords=("short", "short")), 1)
        self.assertEqual(self.query("SELECT id FROM users"), [])
        self.register("owner", "taken@example.com")                          # name already used by a member
        self.assertEqual(self.run_script(*args), 1)


class ErrorPageTests(IdeaHubTestCase):
    def test_unknown_page_shows_a_friendly_404(self):
        response = self.client.get("/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Page not found", response.get_data(as_text=True))

    def test_static_css_is_served(self):
        self.assertEqual(self.client.get("/static/style.css").status_code, 200)


if __name__ == "__main__":
    unittest.main()
