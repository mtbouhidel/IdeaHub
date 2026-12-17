"""Stage 3.1 tests: profile management (PDF: manage name, username, biography and picture; BR01, BR05).
Run from the project folder with:   python -m unittest -v
"""
from unittest import mock

from tests.test_stage1 import PASSWORD
from tests.test_stage3 import Stage3Case

FULL = {"full_name": "Sara Benali", "username": "sara_b", "bio": "I love Linux.\nAnd Python.",
        "avatar_url": "https://example.com/sara.png"}


class ProfileTests(Stage3Case):
    def setUp(self):
        super().setUp()
        self.sara = self.add_user("sara")
        self.bob = self.add_user("bob")
        self.client_sara = self.client_for("sara")

    def row(self, user_id):
        return self.query("SELECT username, full_name, bio, avatar_url, role, email FROM users WHERE id = ?", (user_id,))[0]

    def edit(self, data, client=None):
        return self.send_raw(client or self.client_sara, "/profile/edit", data)

    # ---- who may use the page (BR05) ----
    def test_visitors_cannot_open_or_submit_the_edit_page(self):
        visitor = self.app.test_client()
        self.assertEqual(visitor.get("/profile/edit").status_code, 302)
        response = self.send_raw(visitor, "/profile/edit", FULL)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])
        self.assertEqual(self.row(self.sara)[:4], ("sara", None, None, None))

    def test_the_form_starts_with_my_current_values(self):
        self.edit({**FULL, "username": "sara"})
        page = self.page("/profile/edit", self.client_sara)
        for text in ["Sara Benali", 'value="sara"', "I love Linux.", "https://example.com/sara.png", "sara@example.com"]:
            self.assertIn(text, page)

    # ---- saving ----
    def test_all_four_fields_are_saved_and_shown_on_the_profile_page(self):
        response = self.edit(FULL)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/profile"))
        self.assertEqual(self.row(self.sara)[:4], ("sara_b", "Sara Benali", "I love Linux.\nAnd Python.", "https://example.com/sara.png"))
        page = self.page("/profile", self.client_sara)
        for text in ["Profile updated", "Sara Benali", "@sara_b", "I love Linux.", 'src="https://example.com/sara.png"']:
            self.assertIn(text, page)

    def test_empty_optional_fields_are_stored_as_null_and_show_a_placeholder(self):
        self.edit(FULL)
        self.edit({"full_name": "", "username": "sara", "bio": "   ", "avatar_url": ""})
        self.assertEqual(self.row(self.sara)[:4], ("sara", None, None, None))
        page = self.page("/profile", self.client_sara)
        self.assertIn("Not set", page)
        self.assertIn('class="avatar placeholder"', page)
        self.assertNotIn('<img class="avatar', page)
        home = self.page("/", self.client_sara)
        self.assertIn('class="avatar placeholder nav-avatar"', home)
        self.assertNotIn("Log out (sara)", home)

    def test_the_picture_is_only_shown_when_set(self):
        self.assertNotIn('<img class="avatar"', self.page("/profile", self.client_sara))
        self.edit(FULL)
        self.assertIn('<img class="avatar"', self.page("/profile", self.client_sara))

    def test_line_breaks_in_the_bio_are_kept_and_normalised(self):
        self.edit({**FULL, "bio": "line one\r\nline two"})
        self.assertEqual(self.row(self.sara)[2], "line one\nline two")

    def test_limits_are_inclusive(self):
        response = self.edit({**FULL, "full_name": "n" * 80, "bio": "b" * 500, "avatar_url": "https://example.com/" + "a" * 470})
        self.assertEqual(response.status_code, 302)

    # ---- the username (BR01) ----
    def test_after_a_username_change_everything_uses_the_new_name(self):
        idea = self.add_idea(self.sara, title="Sara's idea", status="approved")
        self.add_comment(self.sara, idea, "my comment")
        self.edit(FULL)
        self.assertEqual(self.client_sara.get("/profile").status_code, 200)               # still logged in
        home = self.page("/", self.client_sara)
        self.assertIn('class="avatar nav-avatar"', home)
        self.assertIn('src="https://example.com/sara.png"', home)
        self.assertIn("Log out", home)
        self.assertNotIn("Log out (sara_b)", home)
        feed = self.page("/")
        self.assertIn("@sara_b", feed)
        self.assertNotIn("@sara ", feed)
        self.assertIn("sara_b", self.page(f"/ideas/{idea}"))
        fresh = self.app.test_client()
        self.assertEqual(self.login("sara_b", client=fresh).status_code, 302)              # new name logs in
        self.assertEqual(fresh.get("/profile").status_code, 200)
        other = self.app.test_client()
        self.assertEqual(self.login("sara", client=other).status_code, 200)                # old name no longer does
        self.assertEqual(other.get("/profile").status_code, 302)

    def test_br01_a_taken_username_is_refused_ignoring_case(self):
        for taken in ["bob", "BOB", "Bob"]:
            with self.subTest(taken=taken):
                response = self.edit({**FULL, "username": taken})
                self.assertEqual(response.status_code, 200)
                self.assertIn("already taken", response.get_data(as_text=True))
        self.assertEqual(self.row(self.sara)[:4], ("sara", None, None, None))              # nothing was saved
        self.assertEqual(self.row(self.bob)[0], "bob")

    def test_my_own_name_is_never_reported_as_taken(self):
        self.assertEqual(self.edit({**FULL, "username": "sara"}).status_code, 302)        # unchanged name
        self.assertEqual(self.edit({**FULL, "username": "SARA"}).status_code, 302)        # only the case changes
        self.assertEqual(self.row(self.sara)[0], "SARA")

    def test_a_username_released_by_one_member_can_be_taken_by_another(self):
        self.edit({**FULL, "username": "sara_new"})
        self.assertEqual(self.edit({**FULL, "username": "sara"}, client=self.client_for("bob")).status_code, 302)
        self.assertEqual(self.row(self.bob)[0], "sara")

    def test_the_race_condition_is_handled(self):
        """If someone takes the name between our check and our save, the database says no and we show an error (not a crash)."""
        with mock.patch("pages.username_taken", return_value=False):
            response = self.edit({**FULL, "username": "bob"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("already taken", response.get_data(as_text=True))
        self.assertEqual(self.row(self.sara)[0], "sara")

    def test_invalid_usernames_are_refused(self):
        for bad in ["ab", "has space", "x" * 31, "bad-dash", "<b>", "", "é_é_é"]:
            with self.subTest(username=bad):
                self.assertEqual(self.edit({**FULL, "username": bad}).status_code, 200)
        self.assertEqual(self.row(self.sara)[0], "sara")

    # ---- the other fields ----
    def test_invalid_name_and_bio_are_refused(self):
        for field, bad in [("full_name", "n" * 81), ("full_name", "two\nlines"), ("full_name", "tab\there"), ("bio", "b" * 501)]:
            with self.subTest(field=field, length=len(bad)):
                self.assertEqual(self.edit({**FULL, field: bad}).status_code, 200)
        self.assertEqual(self.row(self.sara)[:4], ("sara", None, None, None))

    def test_only_plain_web_addresses_are_accepted_as_a_picture(self):
        bad = ["javascript:alert(1)", "data:image/png;base64,AAAA", "ftp://example.com/a.png", "//evil.example/a.png",
               "not a url", "example.com/a.png", "http://", "https://", "https:///a.png",
               "https://user:secret@example.com/a.png", 'https://example.com/a.png"onerror="x', "https://example.com/a'b.png",
               "https://example.com/a b.png", "https://example.com/<x>.png", "https://example.com/a\\b.png",
               "https://[::1/a.png", "https://example.com/" + "a" * 600]
        for url in bad:
            with self.subTest(url=url[:40]):
                self.assertEqual(self.edit({**FULL, "avatar_url": url}).status_code, 200)
        self.assertEqual(self.row(self.sara)[3], None)
        good = ["https://example.com/a.png", "http://127.0.0.1:5000/static/a.png", "https://cdn.example.com/p?id=1&size=2"]
        for url in good:
            with self.subTest(url=url):
                self.assertEqual(self.edit({**FULL, "username": "sara", "avatar_url": url}).status_code, 302)
                self.assertEqual(self.row(self.sara)[3], url)

    def test_an_ampersand_in_the_picture_address_is_escaped_in_the_html(self):
        self.edit({**FULL, "avatar_url": "https://cdn.example.com/p?id=1&size=2"})
        self.assertIn('src="https://cdn.example.com/p?id=1&amp;size=2"', self.page("/profile", self.client_sara))

    # ---- security ----
    def test_html_in_profile_fields_is_escaped(self):
        payload = "<script>alert(1)</script>"
        self.edit({"full_name": payload, "username": "sara", "bio": "<img src=x onerror=alert(1)>", "avatar_url": ""})
        for path in ["/profile", "/profile/edit"]:
            with self.subTest(path=path):
                page = self.page(path, self.client_sara)
                self.assertNotIn(payload, page)
                self.assertNotIn("<img src=x", page)
                self.assertIn("&lt;", page)

    def test_role_email_password_and_id_cannot_be_changed_with_extra_fields(self):
        self.edit({**FULL, "role": "admin", "email": "evil@example.com", "password_hash": "x",
                   "password": "Hacked-pass-1", "id": str(self.bob), "user_id": str(self.bob), "created_at": "2000-01-01"})
        self.assertEqual(self.row(self.sara)[4:], ("member", "sara@example.com"))
        self.assertEqual(self.row(self.bob)[:4], ("bob", None, None, None))                # nobody else was touched
        self.assertEqual(self.client_sara.get("/admin").status_code, 403)                 # still a member
        # (FULL also renamed her to sara_b.) The old password must still work, "Hacked-pass-1" must not:
        self.assertEqual(self.login("sara_b", PASSWORD, client=self.app.test_client()).status_code, 302)
        hacked = self.app.test_client()
        self.login("sara_b", "Hacked-pass-1", client=hacked)
        self.assertEqual(hacked.get("/profile").status_code, 302)

    def test_a_post_without_a_valid_token_is_refused(self):
        for token in [False, "wrong-token"]:
            response = self.send_raw(self.client_sara, "/profile/edit", FULL, token=token)
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.row(self.sara)[:4], ("sara", None, None, None))

    def test_only_my_own_row_changes(self):
        self.edit(FULL)
        self.assertEqual(self.row(self.bob), ("bob", None, None, None, "member", "bob@example.com"))

    def test_the_admin_can_edit_their_own_profile_and_stays_admin(self):
        admin = self.add_user("owner", role="admin")
        client = self.client_for("owner")
        self.edit({**FULL, "username": "boss"}, client=client)
        self.assertEqual(self.row(admin)[0], "boss")
        self.assertEqual(self.row(admin)[4], "admin")
        self.assertEqual(client.get("/admin").status_code, 200)

    def test_the_profile_page_links_to_the_edit_page(self):
        self.assertIn('href="/profile/edit"', self.page("/profile", self.client_sara))
