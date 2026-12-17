"""Stage 2 tests: propose idea, My Ideas, feed, idea details, admin approve/reject/pin/archive.
Run from the project folder with:   python -m unittest -v
(Stage 1 tests keep running too: they must still pass.)
"""
import re

from auth import create_user
from db import get_db
from tests.test_stage1 import PASSWORD, IdeaHubTestCase

GOOD_IDEA = {"title": "Monthly Hackathon", "category": "Event",
             "description": "A 24 hour hackathon open to every club member."}


class Stage2Case(IdeaHubTestCase):
    # ---- helpers: put data straight into the test database ----
    def add_user(self, username, role="member"):
        with self.app.app_context():
            return create_user(get_db(), username, f"{username}@example.com", PASSWORD, role=role)

    def add_idea(self, user_id, title="Some idea", status="pending", category="Event",
                 description="A long enough description.", featured=0, reason=None,
                 published_at=None):
        if status == "approved" and published_at is None:
            published_at = "2026-01-01 10:00:00"
        if status == "rejected" and reason is None:
            reason = "Not a fit for the club"
        with self.app.app_context():
            db = get_db()
            cursor = db.execute(
                "INSERT INTO ideas (user_id, title, description, category, status, is_featured, "
                "rejection_reason, published_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (user_id, title, description, category, status, featured, reason, published_at))
            db.commit()
            return cursor.lastrowid

    def add_vote(self, user_id, idea_id):
        with self.app.app_context():
            db = get_db()
            db.execute("INSERT INTO votes (user_id, idea_id) VALUES (?, ?)", (user_id, idea_id))
            db.commit()

    def add_comment(self, user_id, idea_id, content="Great idea!"):
        with self.app.app_context():
            db = get_db()
            db.execute("INSERT INTO comments (user_id, idea_id, content) VALUES (?, ?, ?)",
                       (user_id, idea_id, content))
            db.commit()

    def client_for(self, username):
        client = self.app.test_client()
        self.login(username, client=client)
        return client

    def idea_row(self, idea_id):
        return self.query("SELECT status, is_featured, rejection_reason, published_at "
                          "FROM ideas WHERE id = ?", (idea_id,))[0]

    def idea_count(self):
        return self.query("SELECT COUNT(*) FROM ideas")[0][0]

    def page(self, path, client=None):
        return (client or self.client).get(path).get_data(as_text=True)

    def link_to(self, idea_id):
        return f'href="/ideas/{idea_id}"'


class ProposeIdeaTests(Stage2Case):
    def test_member_submits_idea_and_my_ideas_shows_it_pending(self):          # PDF scenario 2, BR03
        self.add_user("ahmed")
        client = self.client_for("ahmed")
        response = self.post("/ideas/new", GOOD_IDEA, client=client)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/my-ideas"))
        self.assertEqual(self.query("SELECT title, category, status, is_featured FROM ideas"),
                         [("Monthly Hackathon", "Event", "pending", 0)])
        html = self.page("/my-ideas", client)
        self.assertIn("Monthly Hackathon", html)
        self.assertIn("Waiting for admin review", html)
        self.assertIn('badge pending', html)

    def test_status_and_featured_cannot_be_set_from_the_form(self):            # BR03 and BR10, server side
        self.add_user("ahmed")
        client = self.client_for("ahmed")
        self.post("/ideas/new", {**GOOD_IDEA, "status": "approved", "is_featured": "1",
                                 "user_id": "999", "published_at": "2026-01-01"}, client=client)
        self.assertEqual(self.query("SELECT status, is_featured, user_id, published_at FROM ideas"),
                         [("pending", 0, 1, None)])

    def test_br05_visitors_cannot_open_or_submit(self):
        self.assertEqual(self.client.get("/ideas/new").status_code, 302)
        self.assertEqual(self.client.get("/my-ideas").status_code, 302)
        response = self.post("/ideas/new", GOOD_IDEA)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])
        self.assertEqual(self.idea_count(), 0)

    def test_invalid_input_is_rejected(self):
        self.add_user("ahmed")
        client = self.client_for("ahmed")
        bad = [
            {**GOOD_IDEA, "title": "ab"},                    # too short
            {**GOOD_IDEA, "title": "t" * 121},               # too long
            {**GOOD_IDEA, "title": "   "},                   # only spaces
            {**GOOD_IDEA, "description": "short"},           # too short
            {**GOOD_IDEA, "description": "d" * 2001},        # too long
            {**GOOD_IDEA, "category": "Nonsense"},           # not in the list
            {**GOOD_IDEA, "category": ""},                   # missing
            {},                                              # nothing at all
        ]
        for data in bad:
            with self.subTest(data={k: v[:15] for k, v in data.items()}):
                self.assertEqual(self.post("/ideas/new", data, client=client).status_code, 200)
        self.assertEqual(self.idea_count(), 0)

    def test_form_keeps_what_you_typed_after_an_error(self):
        self.add_user("ahmed")
        client = self.client_for("ahmed")
        html = self.post("/ideas/new", {**GOOD_IDEA, "category": "Nonsense"}, client=client).get_data(as_text=True)
        self.assertIn("Monthly Hackathon", html)
        self.assertIn("Please choose a category", html)

    def test_html_in_titles_is_escaped_everywhere(self):
        payload = "<script>alert(1)</script>"
        author = self.add_user("ahmed")
        admin = self.add_user("owner", role="admin")
        idea_id = self.add_idea(author, title=payload, description=payload + " more text here", status="approved")
        pending_id = self.add_idea(author, title=payload, status="pending")
        pages = [self.page("/"), self.page(f"/ideas/{idea_id}"),
                 self.page("/my-ideas", self.client_for("ahmed")),
                 self.page("/admin", self.client_for("owner")), self.page(f"/ideas/{pending_id}", self.client_for("owner"))]
        for html in pages:
            self.assertNotIn("<script>alert(1)</script>", html)
            self.assertIn("&lt;script&gt;", html)


class MyIdeasTests(Stage2Case):
    def test_shows_only_my_own_ideas_with_status_dates_counts_and_reason(self):
        ahmed, sara = self.add_user("ahmed"), self.add_user("sara")
        self.add_idea(ahmed, title="Ahmed pending", status="pending")
        rejected = self.add_idea(ahmed, title="Ahmed rejected", status="rejected", reason="Too vague, add details")
        approved = self.add_idea(ahmed, title="Ahmed approved", status="approved")
        self.add_idea(sara, title="Sara secret idea", status="pending")
        self.add_vote(sara, approved)
        self.add_comment(sara, approved)
        html = self.page("/my-ideas", self.client_for("ahmed"))
        for text in ["Ahmed pending", "Ahmed rejected", "Ahmed approved", "Too vague, add details",
                     "1 vote ·", "1 comment", "published 2026-01-01"]:
            self.assertIn(text, html)
        self.assertNotIn("Sara secret idea", html)                       # BR08: other people's ideas stay private

    def test_empty_state(self):
        self.add_user("ahmed")
        self.assertIn("not proposed any idea", self.page("/my-ideas", self.client_for("ahmed")))


class FeedTests(Stage2Case):
    def test_br04_only_approved_ideas_are_public(self):
        author = self.add_user("ahmed")
        ids = {s: self.add_idea(author, title=f"{s} idea", status=s) for s in ["pending", "approved", "rejected", "archived"]}
        html = self.page("/")
        self.assertIn(self.link_to(ids["approved"]), html)
        for status in ["pending", "rejected", "archived"]:
            self.assertNotIn(self.link_to(ids[status]), html)

    def test_search_never_reveals_a_pending_idea(self):                         # PDF scenario 3
        author = self.add_user("ahmed")
        pending = self.add_idea(author, title="Secret Linux Workshop", status="pending")
        approved = self.add_idea(author, title="Public Linux Talk", status="approved")
        html = self.page("/?q=Linux")
        self.assertNotIn(self.link_to(pending), html)
        self.assertIn(self.link_to(approved), html)

    def test_search_looks_in_title_and_description_ignoring_case(self):
        author = self.add_user("ahmed")
        by_title = self.add_idea(author, title="Python workshop", status="approved")
        by_desc = self.add_idea(author, title="Weekly meetup", description="We will learn PYTHON basics together", status="approved")
        other = self.add_idea(author, title="Chess night", status="approved")
        html = self.page("/?q=python")
        self.assertIn(self.link_to(by_title), html)
        self.assertIn(self.link_to(by_desc), html)
        self.assertNotIn(self.link_to(other), html)

    def test_search_special_characters_are_safe_and_literal(self):
        author = self.add_user("ahmed")
        plain = self.add_idea(author, title="Chess night", status="approved")
        percent = self.add_idea(author, title="100% free event", status="approved")
        for term in ["'", '"; DROP TABLE ideas; --', "' OR '1'='1", "\\", "<script>"]:
            with self.subTest(term=term):
                response = self.client.get("/", query_string={"q": term})
                self.assertEqual(response.status_code, 200)
        self.assertEqual(self.idea_count(), 2)                                   # table still intact
        only_percent = self.page("/?q=%25")                                      # the search "%"
        self.assertIn(self.link_to(percent), only_percent)
        self.assertNotIn(self.link_to(plain), only_percent)                      # % is not a wildcard
        self.assertNotIn(self.link_to(plain), self.page("/?q=_hess"))            # _ is not a wildcard either

    def test_category_filter(self):
        author = self.add_user("ahmed")
        event = self.add_idea(author, title="An event", category="Event", status="approved")
        project = self.add_idea(author, title="A project", category="Project", status="approved")
        html = self.page("/?category=Event")
        self.assertIn(self.link_to(event), html)
        self.assertNotIn(self.link_to(project), html)

    def test_bad_filter_values_are_ignored_not_crashing(self):
        author = self.add_user("ahmed")
        idea = self.add_idea(author, status="approved")
        for query in ["/?category=Nope", "/?sort=drop", "/?sort=", "/?q=&category=&sort="]:
            with self.subTest(query=query):
                response = self.client.get(query)
                self.assertEqual(response.status_code, 200)
                self.assertIn(self.link_to(idea), response.get_data(as_text=True))   # filters ignored
        too_long = self.client.get("/?q=" + "x" * 5000)                               # cut to 100 characters
        self.assertEqual(too_long.status_code, 200)

    def test_recent_and_popular_sorting(self):
        author = self.add_user("ahmed")
        voters = [self.add_user(f"voter{i}") for i in range(3)]
        old_popular = self.add_idea(author, title="OLDPOPULAR", status="approved", published_at="2026-01-01 10:00:00")
        new_quiet = self.add_idea(author, title="NEWQUIET", status="approved", published_at="2026-03-01 10:00:00")
        mid_some = self.add_idea(author, title="MIDSOME", status="approved", published_at="2026-02-01 10:00:00")
        for voter in voters[:3]:
            self.add_vote(voter, old_popular)
        self.add_vote(voters[0], mid_some)
        recent = self.page("/?sort=recent")
        self.assertLess(recent.index("NEWQUIET"), recent.index("MIDSOME"))
        self.assertLess(recent.index("MIDSOME"), recent.index("OLDPOPULAR"))
        popular = self.page("/?sort=popular")
        self.assertLess(popular.index("OLDPOPULAR"), popular.index("MIDSOME"))
        self.assertLess(popular.index("MIDSOME"), popular.index("NEWQUIET"))

    def test_br11_featured_ideas_come_first_even_with_fewer_votes(self):       # PDF section 9 example
        author = self.add_user("ahmed")
        voters = [self.add_user(f"voter{i}") for i in range(3)]
        regular = self.add_idea(author, title="REGULAR", status="approved", published_at="2026-03-01 10:00:00")
        featured = self.add_idea(author, title="FEATURED", status="approved", featured=1, published_at="2026-01-01 10:00:00")
        for voter in voters:
            self.add_vote(voter, regular)
        self.add_vote(voters[0], featured)
        for sort in ["recent", "popular"]:
            with self.subTest(sort=sort):
                html = self.page(f"/?sort={sort}")
                self.assertLess(html.index("FEATURED"), html.index("REGULAR"))
                self.assertIn("Pinned", html)

    def test_cards_show_author_date_category_and_counts(self):
        author, other = self.add_user("ahmed"), self.add_user("sara")
        with self.app.app_context():
            db = get_db()
            db.execute("UPDATE users SET avatar_url = ? WHERE id = ?",
                       ("https://example.com/ahmed.png", author))
            db.commit()
        idea = self.add_idea(author, title="Monthly Hackathon", status="approved")
        self.add_idea(other, title="Another approved idea", status="approved")
        self.add_vote(author, idea)
        self.add_vote(other, idea)
        self.add_comment(other, idea)
        html = self.page("/")
        for text in ["Monthly Hackathon", "@ahmed", 'datetime="2026-01-01 10:00:00"',
                     "category-chip"]:
            self.assertIn(text, html)
        self.assertIn('<img class="feed-avatar" src="https://example.com/ahmed.png"', html)
        self.assertIn('aria-hidden="true">S</span>', html)
        self.assertIn("2 votes ·", html)
        self.assertIn("1 comment", html)

    def test_long_descriptions_are_rendered_for_css_line_clamping(self):
        author = self.add_user("ahmed")
        description = "word " * 200
        self.add_idea(author, description=description, status="approved")
        html = self.page("/")
        self.assertIn(description, html)
        self.assertIn("feed-description", html)

    def test_feed_shows_counts_without_vote_or_comment_buttons(self):
        author = self.add_user("ahmed")
        idea = self.add_idea(author, status="approved")
        self.add_vote(author, idea)
        self.add_comment(author, idea)
        html = self.page("/")
        self.assertIn("1 vote ·", html)
        self.assertIn("1 comment", html)
        self.assertNotIn('class="feed-action', html)
        self.assertNotIn(f'href="/ideas/{idea}#discussion"', html)

    def test_empty_feed_messages(self):
        self.assertIn("No ideas have been published yet", self.page("/"))
        self.assertIn("No ideas match your search", self.page("/?q=zzz"))


class IdeaDetailTests(Stage2Case):
    def test_approved_idea_is_public_with_author_date_counts_and_discussion(self):
        author, sara = self.add_user("ahmed"), self.add_user("sara")
        idea = self.add_idea(author, title="Monthly Hackathon", status="approved")
        self.add_vote(sara, idea)
        self.add_comment(sara, idea, "Great idea!")
        html = self.page(f"/ideas/{idea}")                                      # a visitor
        for text in ["Monthly Hackathon", "by ahmed", "2026-01-01", "1 vote", "Great idea!", "sara"]:
            self.assertIn(text, html)

    def test_hidden_ideas_are_404_for_visitors_and_other_members(self):
        author, _ = self.add_user("ahmed"), self.add_user("sara")
        ids = [self.add_idea(author, status=s) for s in ["pending", "rejected", "archived"]]
        sara = self.client_for("sara")
        for idea in ids:
            with self.subTest(idea=idea):
                self.assertEqual(self.client.get(f"/ideas/{idea}").status_code, 404)
                self.assertEqual(sara.get(f"/ideas/{idea}").status_code, 404)

    def test_author_and_admin_can_see_their_hidden_ideas(self):
        author, _ = self.add_user("ahmed"), self.add_user("owner", role="admin")
        pending = self.add_idea(author, title="Mine pending", status="pending")
        rejected = self.add_idea(author, title="Mine rejected", status="rejected", reason="Needs a budget")
        for username in ["ahmed", "owner"]:
            client = self.client_for(username)
            self.assertIn("Mine pending", self.page(f"/ideas/{pending}", client))
            html = self.page(f"/ideas/{rejected}", client)
            self.assertIn("Needs a budget", html)
            self.assertIn("Only you and the admin can see this idea", html)

    def test_unknown_and_absurd_ids_give_404_not_a_crash(self):
        for path in ["/ideas/9999", "/ideas/0", "/ideas/99999999999999999999999999"]:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/ideas/abc").status_code, 404)


class AdminTests(Stage2Case):
    def setUp(self):
        super().setUp()
        self.author = self.add_user("ahmed")
        self.add_user("owner", role="admin")
        self.admin = self.client_for("owner")

    def act(self, action, idea_id, data=None, client=None):
        return self.post(f"/admin/ideas/{idea_id}/{action}", data, client=client or self.admin)

    # ---- permissions (BR09, PDF scenario 9) ----
    def test_members_and_visitors_cannot_use_any_admin_action(self):
        self.add_user("sara")
        pending = self.add_idea(self.author, status="pending")
        approved = self.add_idea(self.author, status="approved")
        sara = self.client_for("sara")
        actions = [("approve", pending, {}), ("reject", pending, {"reason": "no"}), ("pin", approved, {}),
                   ("unpin", approved, {}), ("archive", approved, {})]
        before = [self.idea_row(pending), self.idea_row(approved)]
        for action, idea_id, data in actions:
            with self.subTest(action=action, who="member"):
                self.assertEqual(self.act(action, idea_id, data, client=sara).status_code, 403)
            with self.subTest(action=action, who="visitor"):
                response = self.act(action, idea_id, data, client=self.app.test_client())
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login", response.headers["Location"])
        self.assertEqual(before, [self.idea_row(pending), self.idea_row(approved)])       # nothing changed

    def test_admin_actions_need_post_and_a_csrf_token(self):
        pending = self.add_idea(self.author, status="pending")
        self.assertEqual(self.admin.get(f"/admin/ideas/{pending}/approve").status_code, 405)
        response = self.post(f"/admin/ideas/{pending}/approve", token=False, client=self.admin)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.idea_row(pending)[0], "pending")

    def test_unknown_idea_gives_404(self):
        for idea_id in ["9999", "99999999999999999999999999"]:
            for action in ["approve", "pin", "archive", "unpin"]:
                with self.subTest(idea=idea_id, action=action):
                    self.assertEqual(self.act(action, idea_id).status_code, 404)
            self.assertEqual(self.act("reject", idea_id, {"reason": "x"}).status_code, 404)

    # ---- dashboard ----
    def test_dashboard_lists_pending_and_published_only(self):
        pending = self.add_idea(self.author, title="WAITING one", status="pending")
        approved = self.add_idea(self.author, title="LIVE one", status="approved")
        rejected = self.add_idea(self.author, title="REJECTED one", status="rejected")
        archived = self.add_idea(self.author, title="ARCHIVED one", status="archived")
        html = self.page("/admin", self.admin)
        self.assertIn("WAITING one", html)
        self.assertIn("LIVE one", html)
        self.assertNotIn("REJECTED one", html)
        self.assertNotIn("ARCHIVED one", html)
        self.assertIn("by ahmed", html)

    # ---- approve (PDF scenario 4) ----
    def test_approve_publishes_the_idea(self):
        idea = self.add_idea(self.author, title="Linux Workshop", status="pending")
        self.assertNotIn(self.link_to(idea), self.page("/"))
        response = self.act("approve", idea)
        self.assertEqual(response.status_code, 302)
        status, featured, reason, published_at = self.idea_row(idea)
        self.assertEqual((status, featured, reason), ("approved", 0, None))
        self.assertRegex(published_at, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        self.assertIn(self.link_to(idea), self.page("/"))                                # now on the public feed

    def test_only_pending_ideas_can_be_approved(self):
        for status in ["approved", "rejected", "archived"]:
            with self.subTest(status=status):
                idea = self.add_idea(self.author, status=status)
                before = self.idea_row(idea)
                self.act("approve", idea)
                self.assertEqual(self.idea_row(idea), before)                        # nothing changed
                self.assertIn("Only pending ideas can be approved", self.page("/admin", self.admin))

    # ---- reject (BR12, PDF scenario 5) ----
    def test_reject_requires_a_reason(self):
        idea = self.add_idea(self.author, status="pending")
        for data in [{}, {"reason": ""}, {"reason": "    "}]:
            with self.subTest(data=data):
                self.act("reject", idea, data)
                self.assertEqual(self.idea_row(idea), ("pending", 0, None, None))
                self.assertIn("A rejection reason is required", self.page("/admin", self.admin))
        self.act("reject", idea, {"reason": "r" * 501})
        self.assertEqual(self.idea_row(idea)[0], "pending")
        self.assertIn("at most 500 characters", self.page("/admin", self.admin))

    def test_reject_with_reason_lets_the_author_read_it(self):
        idea = self.add_idea(self.author, title="Tech Podcast", status="pending")
        self.act("reject", idea, {"reason": "Please add a schedule and a budget."})
        self.assertEqual(self.idea_row(idea)[:3], ("rejected", 0, "Please add a schedule and a budget."))
        html = self.page("/my-ideas", self.client_for("ahmed"))
        self.assertIn("Please add a schedule and a budget.", html)
        self.assertIn("badge rejected", html)
        self.assertNotIn(self.link_to(idea), self.page("/"))                            # still not public

    def test_only_pending_ideas_can_be_rejected(self):
        idea = self.add_idea(self.author, status="approved")
        self.act("reject", idea, {"reason": "Changed my mind"})
        self.assertEqual(self.idea_row(idea)[0], "approved")

    # ---- pin / unpin (BR10, BR11, PDF scenario 6) ----
    def test_pinned_idea_moves_to_the_top_of_the_feed(self):
        voters = [self.add_user(f"voter{i}") for i in range(3)]
        popular = self.add_idea(self.author, title="POPULAR", status="approved", published_at="2026-03-01 10:00:00")
        quiet = self.add_idea(self.author, title="QUIET", status="approved", published_at="2026-01-01 10:00:00")
        for voter in voters:
            self.add_vote(voter, popular)
        before = self.page("/?sort=popular")
        self.assertLess(before.index("POPULAR"), before.index("QUIET"))
        self.act("pin", quiet)
        after = self.page("/?sort=popular")
        self.assertLess(after.index("QUIET"), after.index("POPULAR"))
        self.assertEqual(self.idea_row(quiet)[:2], ("approved", 1))                    # pinning keeps the status
        self.act("unpin", quiet)
        again = self.page("/?sort=popular")
        self.assertLess(again.index("POPULAR"), again.index("QUIET"))

    def test_br10_only_approved_ideas_can_be_pinned(self):
        for status in ["pending", "rejected", "archived"]:
            with self.subTest(status=status):
                idea = self.add_idea(self.author, status=status)
                self.act("pin", idea)
                self.assertEqual(self.idea_row(idea)[1], 0)

    # ---- archive (PDF scenario 10) ----
    def test_archive_removes_the_idea_from_the_feed_and_clears_the_pin(self):
        idea = self.add_idea(self.author, title="Old news", status="approved", featured=1)
        self.assertIn(self.link_to(idea), self.page("/"))
        self.act("archive", idea)
        self.assertEqual(self.idea_row(idea)[:2], ("archived", 0))
        self.assertNotIn(self.link_to(idea), self.page("/"))
        self.assertEqual(self.client.get(f"/ideas/{idea}").status_code, 404)           # not public any more
        self.assertIn("archived", self.page("/my-ideas", self.client_for("ahmed")))     # but the author sees it

    def test_only_approved_ideas_can_be_archived(self):
        for status in ["pending", "rejected"]:
            with self.subTest(status=status):
                idea = self.add_idea(self.author, status=status)
                self.act("archive", idea)
                self.assertEqual(self.idea_row(idea)[0], status)

    def test_full_journey_submit_approve_pin_archive(self):
        client = self.client_for("ahmed")
        self.post("/ideas/new", GOOD_IDEA, client=client)
        idea = self.query("SELECT id FROM ideas")[0][0]
        self.assertNotIn(self.link_to(idea), self.page("/"))
        self.act("approve", idea)
        self.assertIn(self.link_to(idea), self.page("/"))
        self.act("pin", idea)
        self.assertIn("Pinned", self.page("/"))
        self.act("archive", idea)
        self.assertNotIn(self.link_to(idea), self.page("/"))
        self.assertEqual(self.idea_row(idea)[:2], ("archived", 0))


class NavigationTests(Stage2Case):
    def test_nav_links_depend_on_who_is_logged_in(self):
        visitor = self.page("/")
        self.assertNotIn("My ideas", visitor)
        self.add_user("ahmed")
        member = self.page("/", self.client_for("ahmed"))
        self.assertIn("My ideas", member)
        self.assertNotIn('href="/admin"', member)
        self.add_user("owner", role="admin")
        self.assertIn('href="/admin"', self.page("/", self.client_for("owner")))
