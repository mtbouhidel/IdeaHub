"""Stage 3 tests: votes, comments, edit and resubmit, withdraw (BR05 to BR08, BR13, BR14, BR15)
and PDF acceptance scenarios 7 and 8.
Run from the project folder with:   python -m unittest -v
"""
from tests.test_stage2 import GOOD_IDEA, Stage2Case


class Stage3Case(Stage2Case):
    def vote_rows(self, idea_id):
        return [row[0] for row in self.query("SELECT user_id FROM votes WHERE idea_id = ? ORDER BY user_id", (idea_id,))]

    def comment_rows(self, idea_id):
        return [row[0] for row in self.query("SELECT content FROM comments WHERE idea_id = ? ORDER BY id", (idea_id,))]

    def send(self, client, path, data=None, **kwargs):
        """POST with a valid CSRF token and follow the redirect, so flash messages are in the result."""
        return self.post(path, data, client=client, follow_redirects=True, **kwargs).get_data(as_text=True)

    def send_raw(self, client, path, data=None, **kwargs):
        """POST and return the response itself (status code, Location header)."""
        return self.post(path, data, client=client, **kwargs)

    def idea_fields(self, idea_id):
        return self.query("SELECT title, description, category, status, is_featured, rejection_reason, published_at "
                          "FROM ideas WHERE id = ?", (idea_id,))[0]


# =========================================================================== votes
class VoteTests(Stage3Case):
    def setUp(self):
        super().setUp()
        self.author = self.add_user("ahmed")
        self.sara = self.add_user("sara")
        self.idea = self.add_idea(self.author, title="Monthly Hackathon", status="approved")
        self.sara_client = self.client_for("sara")

    def test_member_can_vote_and_withdraw_the_vote(self):                     # BR07
        html = self.send(self.sara_client, f"/ideas/{self.idea}/vote")
        self.assertIn("Vote added", html)
        self.assertEqual(self.vote_rows(self.idea), [self.sara])
        self.assertIn("1 vote ·", self.page(f"/ideas/{self.idea}", self.sara_client))
        self.assertIn("Remove my vote", self.page(f"/ideas/{self.idea}", self.sara_client))
        self.assertIn("1 vote ·", self.page("/"))                              # the feed shows the count too

        html = self.send(self.sara_client, f"/ideas/{self.idea}/unvote")
        self.assertIn("Vote removed", html)
        self.assertEqual(self.vote_rows(self.idea), [])
        self.assertIn("0 votes ·", self.page(f"/ideas/{self.idea}", self.sara_client))

    def test_scenario_7_duplicate_voting_leaves_at_most_one_vote(self):        # PDF scenario 7, BR06
        for attempt in range(3):
            html = self.send(self.sara_client, f"/ideas/{self.idea}/vote")
        self.assertIn("already voted", html)
        self.assertEqual(self.vote_rows(self.idea), [self.sara])

    def test_votes_from_different_members_all_count(self):
        bob = self.add_user("bob")
        self.send(self.sara_client, f"/ideas/{self.idea}/vote")
        self.send(self.client_for("bob"), f"/ideas/{self.idea}/vote")
        self.assertEqual(self.vote_rows(self.idea), sorted([self.sara, bob]))
        self.assertIn("2 votes ·", self.page(f"/ideas/{self.idea}"))

    def test_the_author_may_vote_on_their_own_idea(self):                      # the PDF's own example data does this
        self.send(self.client_for("ahmed"), f"/ideas/{self.idea}/vote")
        self.assertEqual(self.vote_rows(self.idea), [self.author])

    def test_withdrawing_only_removes_my_own_vote(self):
        bob = self.add_user("bob")
        self.add_vote(bob, self.idea)
        self.add_vote(self.sara, self.idea)
        self.send(self.sara_client, f"/ideas/{self.idea}/unvote")
        self.assertEqual(self.vote_rows(self.idea), [bob])
        self.assertIn("no vote to remove", self.send(self.sara_client, f"/ideas/{self.idea}/unvote"))
        self.assertEqual(self.vote_rows(self.idea), [bob])

    def test_br05_visitors_cannot_vote_or_withdraw(self):
        self.add_vote(self.sara, self.idea)
        visitor = self.app.test_client()
        for action in ["vote", "unvote"]:
            with self.subTest(action=action):
                response = self.send_raw(visitor, f"/ideas/{self.idea}/{action}")
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login", response.headers["Location"])
        self.assertEqual(self.vote_rows(self.idea), [self.sara])

    def test_only_published_ideas_receive_votes(self):
        for status in ["pending", "rejected"]:
            with self.subTest(status=status):
                idea = self.add_idea(self.author, status=status)
                html = self.send(self.client_for("ahmed"), f"/ideas/{idea}/vote")          # the author can see it
                self.assertIn("Only published ideas can receive votes", html)
                self.assertEqual(self.vote_rows(idea), [])
                self.assertEqual(self.send_raw(self.sara_client, f"/ideas/{idea}/vote").status_code, 404)  # others cannot even see it
                self.assertEqual(self.vote_rows(idea), [])

    def test_br15_archived_ideas_refuse_new_votes(self):
        bob = self.add_user("bob")
        self.add_user("owner", role="admin")
        archived = self.add_idea(self.author, status="archived")
        self.add_vote(bob, archived)                                                        # an old vote stays
        for who in ["ahmed", "owner"]:                                                      # the author and the admin can see it
            with self.subTest(who=who):
                html = self.send(self.client_for(who), f"/ideas/{archived}/vote")
                self.assertIn("Archived ideas cannot receive new votes", html)
        self.assertEqual(self.send_raw(self.sara_client, f"/ideas/{archived}/vote").status_code, 404)
        self.assertEqual(self.vote_rows(archived), [bob])

    def test_vote_routes_need_post_a_csrf_token_and_a_real_idea(self):
        self.assertEqual(self.sara_client.get(f"/ideas/{self.idea}/vote").status_code, 405)
        self.assertEqual(self.send_raw(self.sara_client, f"/ideas/{self.idea}/vote", token=False).status_code, 400)
        self.assertEqual(self.vote_rows(self.idea), [])
        for idea_id in ["9999", "99999999999999999999999999"]:
            for action in ["vote", "unvote"]:
                with self.subTest(idea=idea_id, action=action):
                    self.assertEqual(self.send_raw(self.sara_client, f"/ideas/{idea_id}/{action}").status_code, 404)

    def test_the_right_button_is_shown_to_each_kind_of_visitor(self):
        visitor = self.page(f"/ideas/{self.idea}")
        self.assertIn("Log in to vote", visitor)
        self.assertNotIn(f'/ideas/{self.idea}/vote"', visitor)
        member = self.page(f"/ideas/{self.idea}", self.sara_client)
        self.assertIn(f'/ideas/{self.idea}/vote"', member)
        pending = self.add_idea(self.author, status="pending")
        own_pending = self.page(f"/ideas/{pending}", self.client_for("ahmed"))
        self.assertNotIn(f'/ideas/{pending}/vote"', own_pending)                            # no vote button before approval


# =========================================================================== comments
class CommentTests(Stage3Case):
    def setUp(self):
        super().setUp()
        self.author = self.add_user("ahmed")
        self.sara = self.add_user("sara")
        self.idea = self.add_idea(self.author, title="Monthly Hackathon", status="approved")
        self.sara_client = self.client_for("sara")

    def test_scenario_8_member_comment_appears_on_the_published_idea(self):    # PDF scenario 8
        html = self.send(self.sara_client, f"/ideas/{self.idea}/comments", {"content": "Great idea!"})
        self.assertIn("Comment posted", html)
        self.assertEqual(self.comment_rows(self.idea), ["Great idea!"])
        page = self.page(f"/ideas/{self.idea}")                                              # a visitor sees it
        self.assertIn("Great idea!", page)
        self.assertIn("sara", page)
        self.assertIn("1 comment", page)
        self.assertIn("1 comment", self.page("/"))

    def test_comment_text_is_escaped(self):
        payload = "<script>alert(1)</script>"
        self.send(self.sara_client, f"/ideas/{self.idea}/comments", {"content": payload})
        page = self.page(f"/ideas/{self.idea}")
        self.assertNotIn(payload, page)
        self.assertIn("&lt;script&gt;", page)

    def test_empty_and_oversized_comments_are_rejected(self):
        for content, message in [("", "cannot be empty"), ("   \n  ", "cannot be empty"), ("c" * 1001, "at most 1000")]:
            with self.subTest(length=len(content)):
                self.assertIn(message, self.send(self.sara_client, f"/ideas/{self.idea}/comments", {"content": content}))
        self.assertEqual(self.comment_rows(self.idea), [])
        self.send(self.sara_client, f"/ideas/{self.idea}/comments", {"content": "c" * 1000})  # exactly the limit is fine
        self.assertEqual(len(self.comment_rows(self.idea)), 1)

    def test_br05_visitors_cannot_comment(self):
        response = self.send_raw(self.app.test_client(), f"/ideas/{self.idea}/comments", {"content": "hello"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])
        self.assertEqual(self.comment_rows(self.idea), [])

    def test_only_published_ideas_receive_comments_and_archived_ones_refuse_them(self):   # BR15
        for status, message in [("pending", "Only published ideas can receive comments"),
                                ("rejected", "Only published ideas can receive comments"),
                                ("archived", "Archived ideas cannot receive new comments")]:
            with self.subTest(status=status):
                idea = self.add_idea(self.author, status=status)
                html = self.send(self.client_for("ahmed"), f"/ideas/{idea}/comments", {"content": "hi there"})
                self.assertIn(message, html)
                self.assertEqual(self.comment_rows(idea), [])
                self.assertEqual(self.send_raw(self.sara_client, f"/ideas/{idea}/comments", {"content": "hi"}).status_code, 404)

    def test_comment_route_needs_post_csrf_and_a_real_idea(self):
        self.assertEqual(self.sara_client.get(f"/ideas/{self.idea}/comments").status_code, 405)
        self.assertEqual(self.send_raw(self.sara_client, f"/ideas/{self.idea}/comments", {"content": "x"}, token=False).status_code, 400)
        for idea_id in ["9999", "99999999999999999999999999"]:
            self.assertEqual(self.send_raw(self.sara_client, f"/ideas/{idea_id}/comments", {"content": "x"}).status_code, 404)
        self.assertEqual(self.comment_rows(self.idea), [])

    def test_comment_forms_depend_on_who_is_looking(self):
        self.assertIn("to comment", self.page(f"/ideas/{self.idea}"))                       # visitor: "Log in to comment"
        self.assertNotIn(f'/ideas/{self.idea}/comments"', self.page(f"/ideas/{self.idea}"))
        self.assertIn(f'/ideas/{self.idea}/comments"', self.page(f"/ideas/{self.idea}", self.sara_client))

    # ---- delete (BR08) ----
    def comment_id(self, content):
        return self.query("SELECT id FROM comments WHERE content = ?", (content,))[0][0]

    def test_a_member_deletes_their_own_comment(self):
        self.add_comment(self.sara, self.idea, "mine")
        html = self.send(self.sara_client, f"/comments/{self.comment_id('mine')}/delete")
        self.assertIn("Comment deleted", html)
        self.assertEqual(self.comment_rows(self.idea), [])

    def test_br08_a_member_cannot_delete_someone_elses_comment(self):
        bob = self.add_user("bob")
        self.add_comment(bob, self.idea, "bobs comment")
        response = self.send_raw(self.sara_client, f"/comments/{self.comment_id('bobs comment')}/delete")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.comment_rows(self.idea), ["bobs comment"])

    def test_the_admin_can_moderate_any_comment(self):
        self.add_user("owner", role="admin")
        self.add_comment(self.sara, self.idea, "rude comment")
        self.send(self.client_for("owner"), f"/comments/{self.comment_id('rude comment')}/delete")
        self.assertEqual(self.comment_rows(self.idea), [])

    def test_delete_comment_edge_cases(self):
        self.add_comment(self.sara, self.idea, "keep me")
        cid = self.comment_id("keep me")
        response = self.send_raw(self.app.test_client(), f"/comments/{cid}/delete")          # visitor
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.sara_client.get(f"/comments/{cid}/delete").status_code, 405)
        self.assertEqual(self.send_raw(self.sara_client, f"/comments/{cid}/delete", token=False).status_code, 400)
        for bad in ["9999", "99999999999999999999999999"]:
            self.assertEqual(self.send_raw(self.sara_client, f"/comments/{bad}/delete").status_code, 404)
        self.assertEqual(self.comment_rows(self.idea), ["keep me"])

    def test_comments_on_an_idea_the_user_cannot_see_give_404(self):
        hidden = self.add_idea(self.author, status="pending")                                # e.g. edited back to pending
        self.add_comment(self.author, hidden, "old comment")
        self.add_user("bob")
        self.assertEqual(self.send_raw(self.client_for("bob"), f"/comments/{self.comment_id('old comment')}/delete").status_code, 404)

    def test_delete_buttons_are_only_shown_to_owner_and_admin(self):
        self.add_user("owner", role="admin")
        self.add_user("bob")
        self.add_comment(self.sara, self.idea, "sara wrote this")
        marker = f'/comments/{self.comment_id("sara wrote this")}/delete"'
        self.assertNotIn(marker, self.page(f"/ideas/{self.idea}"))                           # visitor
        self.assertNotIn(marker, self.page(f"/ideas/{self.idea}", self.client_for("bob")))   # other member
        self.assertIn(marker, self.page(f"/ideas/{self.idea}", self.sara_client))            # owner
        self.assertIn(marker, self.page(f"/ideas/{self.idea}", self.client_for("owner")))    # admin


# =========================================================================== edit and resubmit
class EditIdeaTests(Stage3Case):
    def setUp(self):
        super().setUp()
        self.author = self.add_user("ahmed")
        self.add_user("sara")
        self.add_user("owner", role="admin")
        self.ahmed = self.client_for("ahmed")
        self.new = {"title": "Better title", "category": "Project", "description": "A much better description text."}

    def test_editing_a_pending_idea_keeps_it_pending(self):
        idea = self.add_idea(self.author, title="Old title", status="pending")
        html = self.send(self.ahmed, f"/ideas/{idea}/edit", self.new)
        self.assertIn("still waiting for review", html)
        self.assertEqual(self.idea_fields(idea)[:4], ("Better title", "A much better description text.", "Project", "pending"))

    def test_br13_rejected_idea_can_be_edited_and_resubmitted(self):
        idea = self.add_idea(self.author, title="Tech Podcast", status="rejected", reason="Add a schedule")
        page = self.page(f"/ideas/{idea}/edit", self.ahmed)                                  # the form shows the reason to fix
        self.assertIn("Add a schedule", page)
        self.assertIn("Resubmit for review", page)
        html = self.send(self.ahmed, f"/ideas/{idea}/edit", self.new)
        self.assertIn("resubmitted", html)
        self.assertEqual(self.idea_fields(idea)[3:], ("pending", 0, None, None))             # pending, old reason cleared
        self.assertIn("Better title", self.page("/admin", self.client_for("owner")))         # the admin sees it again
        my = self.page("/my-ideas", self.ahmed)
        self.assertIn("Waiting for admin review", my)
        self.assertNotIn("Add a schedule", my)

    def test_br14_editing_a_published_idea_returns_it_to_pending_and_hides_it(self):
        idea = self.add_idea(self.author, title="Live idea", status="approved", featured=1)
        sara = self.query("SELECT id FROM users WHERE username = 'sara'")[0][0]
        self.add_vote(sara, idea)
        self.add_comment(sara, idea, "nice")
        self.assertIn(f'href="/ideas/{idea}"', self.page("/"))
        page = self.page(f"/ideas/{idea}/edit", self.ahmed)
        self.assertIn("leaves the public feed", page)

        html = self.send(self.ahmed, f"/ideas/{idea}/edit", self.new)
        self.assertIn("back in review", html)
        self.assertEqual(self.idea_fields(idea)[3:], ("pending", 0, None, None))             # unpinned, unpublished
        self.assertNotIn(f'href="/ideas/{idea}"', self.page("/"))                            # gone from the feed
        self.assertEqual(self.client.get(f"/ideas/{idea}").status_code, 404)                 # and from the public page
        self.assertEqual(self.vote_rows(idea), [sara])                                       # votes and comments are kept
        self.assertEqual(self.comment_rows(idea), ["nice"])

        owner = self.client_for("owner")                                                     # the admin approves it again
        self.send(owner, f"/admin/ideas/{idea}/approve")
        feed = self.page("/")
        self.assertIn(f'href="/ideas/{idea}"', feed)
        self.assertIn("Better title", feed)
        self.assertIn("1 vote ·", feed)

    def test_archived_ideas_cannot_be_edited(self):
        idea = self.add_idea(self.author, title="Archived one", status="archived")
        self.assertEqual(self.idea_fields(idea)[3], "archived")
        self.assertIn("cannot be edited", self.send(self.ahmed, f"/ideas/{idea}/edit"))
        self.assertIn("cannot be edited", self.send(self.ahmed, f"/ideas/{idea}/edit", self.new))
        self.assertEqual(self.idea_fields(idea)[:4], ("Archived one", "A long enough description.", "Event", "archived"))

    def test_br08_only_the_author_can_edit(self):
        approved = self.add_idea(self.author, title="Not yours", status="approved")
        pending = self.add_idea(self.author, title="Not yours either", status="pending")
        before = [self.idea_fields(approved), self.idea_fields(pending)]
        for who in ["sara", "owner"]:                                                         # even the admin does not edit others' ideas
            client = self.client_for(who)
            with self.subTest(who=who):
                self.assertEqual(client.get(f"/ideas/{approved}/edit").status_code, 403)
                self.assertEqual(self.send_raw(client, f"/ideas/{approved}/edit", self.new).status_code, 403)
        sara = self.client_for("sara")
        self.assertEqual(sara.get(f"/ideas/{pending}/edit").status_code, 404)                # hidden ideas stay hidden
        self.assertEqual(self.send_raw(sara, f"/ideas/{pending}/edit", self.new).status_code, 404)
        self.assertEqual(before, [self.idea_fields(approved), self.idea_fields(pending)])

    def test_visitors_are_sent_to_login(self):
        idea = self.add_idea(self.author, status="pending")
        self.assertEqual(self.client.get(f"/ideas/{idea}/edit").status_code, 302)
        response = self.send_raw(self.client, f"/ideas/{idea}/edit", self.new)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.idea_fields(idea)[0], "Some idea")

    def test_invalid_edits_are_refused_and_the_form_is_prefilled(self):
        idea = self.add_idea(self.author, title="Original", status="approved")
        page = self.page(f"/ideas/{idea}/edit", self.ahmed)
        self.assertIn('value="Original"', page)
        self.assertIn("A long enough description.", page)
        for bad in [{**self.new, "title": "ab"}, {**self.new, "description": "short"}, {**self.new, "category": "Nope"}, {}]:
            with self.subTest(bad={k: v[:10] for k, v in bad.items()}):
                self.assertEqual(self.send_raw(self.ahmed, f"/ideas/{idea}/edit", bad).status_code, 200)
        self.assertEqual(self.idea_fields(idea)[0], "Original")
        self.assertEqual(self.idea_fields(idea)[3], "approved")                              # still published: nothing was saved

    def test_the_status_cannot_be_chosen_in_the_form(self):                                  # nobody approves their own idea
        idea = self.add_idea(self.author, status="rejected", reason="nope")
        self.send(self.ahmed, f"/ideas/{idea}/edit", {**self.new, "status": "approved", "is_featured": "1", "published_at": "2026-01-01"})
        self.assertEqual(self.idea_fields(idea)[3:], ("pending", 0, None, None))

    def test_edit_route_edge_cases(self):
        idea = self.add_idea(self.author, status="pending")
        self.assertEqual(self.send_raw(self.ahmed, f"/ideas/{idea}/edit", self.new, token=False).status_code, 400)
        for bad in ["9999", "99999999999999999999999999"]:
            self.assertEqual(self.ahmed.get(f"/ideas/{bad}/edit").status_code, 404)
            self.assertEqual(self.send_raw(self.ahmed, f"/ideas/{bad}/edit", self.new).status_code, 404)
        self.assertEqual(self.idea_fields(idea)[0], "Some idea")

    def test_html_in_an_edited_title_is_escaped(self):
        idea = self.add_idea(self.author, status="pending")
        payload = "<b onmouseover=alert(1)>x</b>"
        self.send(self.ahmed, f"/ideas/{idea}/edit", {**self.new, "title": payload})
        page = self.page(f"/ideas/{idea}/edit", self.ahmed)
        self.assertNotIn(payload, page)
        self.assertIn("&lt;b onmouseover", page)


# =========================================================================== withdraw
class WithdrawIdeaTests(Stage3Case):
    def setUp(self):
        super().setUp()
        self.author = self.add_user("ahmed")
        self.sara = self.add_user("sara")
        self.add_user("owner", role="admin")
        self.ahmed = self.client_for("ahmed")

    def test_the_author_withdraws_an_idea_with_its_votes_and_comments(self):
        idea = self.add_idea(self.author, title="Going away", status="approved")
        keep = self.add_idea(self.author, title="Staying", status="approved")
        self.add_vote(self.sara, idea)
        self.add_comment(self.sara, idea, "bye")
        self.add_vote(self.sara, keep)
        self.assertIn("Idea withdrawn", self.send(self.ahmed, f"/ideas/{idea}/delete"))
        self.assertEqual(self.query("SELECT id FROM ideas WHERE id = ?", (idea,)), [])
        self.assertEqual(self.vote_rows(idea), [])                                           # deleted with the idea (foreign keys on)
        self.assertEqual(self.comment_rows(idea), [])
        self.assertEqual(self.vote_rows(keep), [self.sara])                                  # other ideas untouched
        self.assertNotIn("Going away", self.page("/"))
        self.assertEqual(self.client.get(f"/ideas/{idea}").status_code, 404)

    def test_every_status_can_be_withdrawn_by_its_author(self):
        for status in ["pending", "rejected", "approved", "archived"]:
            with self.subTest(status=status):
                idea = self.add_idea(self.author, status=status)
                self.send(self.ahmed, f"/ideas/{idea}/delete")
                self.assertEqual(self.query("SELECT id FROM ideas WHERE id = ?", (idea,)), [])

    def test_br08_nobody_else_can_withdraw_an_idea(self):
        idea = self.add_idea(self.author, status="approved")
        for who in ["sara", "owner"]:
            with self.subTest(who=who):
                self.assertEqual(self.send_raw(self.client_for(who), f"/ideas/{idea}/delete").status_code, 403)
        response = self.send_raw(self.app.test_client(), f"/ideas/{idea}/delete")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(self.query("SELECT id FROM ideas WHERE id = ?", (idea,))), 1)

    def test_withdraw_route_edge_cases(self):
        idea = self.add_idea(self.author, status="approved")
        self.assertEqual(self.ahmed.get(f"/ideas/{idea}/delete").status_code, 405)
        self.assertEqual(self.send_raw(self.ahmed, f"/ideas/{idea}/delete", token=False).status_code, 400)
        for bad in ["9999", "99999999999999999999999999"]:
            self.assertEqual(self.send_raw(self.ahmed, f"/ideas/{bad}/delete").status_code, 404)
        self.assertEqual(len(self.query("SELECT id FROM ideas")), 1)

    def test_my_ideas_shows_edit_and_withdraw_buttons(self):
        pending = self.add_idea(self.author, status="pending")
        rejected = self.add_idea(self.author, status="rejected")
        archived = self.add_idea(self.author, status="archived")
        page = self.page("/my-ideas", self.ahmed)
        for idea in [pending, rejected, archived]:
            self.assertIn(f'/ideas/{idea}/delete"', page)
        self.assertIn(f'/ideas/{pending}/edit"', page)
        self.assertIn(f'/ideas/{rejected}/edit"', page)
        self.assertNotIn(f'/ideas/{archived}/edit"', page)                                   # archived ideas cannot be edited
        self.assertIn("Edit and resubmit", page)


# =========================================================================== whole journeys
class JourneyTests(Stage3Case):
    def test_everything_together_through_the_web_pages_only(self):
        self.add_user("ahmed"); self.add_user("sara"); self.add_user("owner", role="admin")
        ahmed, sara, owner, visitor = (self.client_for("ahmed"), self.client_for("sara"),
                                       self.client_for("owner"), self.app.test_client())
        self.send(ahmed, "/ideas/new", GOOD_IDEA)                                            # propose
        idea = self.query("SELECT id FROM ideas")[0][0]
        self.send(owner, f"/admin/ideas/{idea}/reject", {"reason": "Add a budget"})          # rejected
        self.assertIn("Add a budget", self.page("/my-ideas", ahmed))
        self.send(ahmed, f"/ideas/{idea}/edit", {**GOOD_IDEA, "description": "Now with a budget of 200 dollars."})  # BR13
        self.send(owner, f"/admin/ideas/{idea}/approve")                                     # approved
        self.send(sara, f"/ideas/{idea}/vote")                                               # scenario 7
        self.send(sara, f"/ideas/{idea}/vote")
        self.send(sara, f"/ideas/{idea}/comments", {"content": "Great idea!"})               # scenario 8
        self.send(ahmed, f"/ideas/{idea}/comments", {"content": "Thank you!"})
        page = self.page(f"/ideas/{idea}", visitor)
        for text in ["Monthly Hackathon", "budget of 200", "1 vote ·", "2 comments", "Great idea!", "Thank you!"]:
            self.assertIn(text, page)
        self.send(owner, f"/admin/ideas/{idea}/archive")                                     # archived: closed for new interactions
        self.assertIn("Archived ideas cannot receive new votes", self.send(ahmed, f"/ideas/{idea}/vote"))
        self.assertIn("Archived ideas cannot receive new comments", self.send(ahmed, f"/ideas/{idea}/comments", {"content": "late"}))
        self.assertEqual(self.vote_rows(idea), [self.query("SELECT id FROM users WHERE username='sara'")[0][0]])
        self.assertEqual(self.comment_rows(idea), ["Great idea!", "Thank you!"])
