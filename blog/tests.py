from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts import roles
from core.models import Notification
from core.testing import PASSWORD, make_user

from .models import Bookmark, Comment, Post


class BlogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("boss", roles.ADMIN)
        cls.writer = make_user("writer", roles.COORDINATOR)
        cls.reader = make_user("reader", roles.COMMUNITY)
        cls.other = make_user("other", roles.COMMUNITY)
        cls.post = Post.objects.create(title="Hello field", author=cls.writer, excerpt="e", body="One\n\nTwo",
                                       status=Post.Status.PUBLISHED, published_at=timezone.now())

    def login(self, name):
        self.client.login(username=name, password=PASSWORD)

    def test_staff_post_waits_for_review_then_admin_publishes(self):
        self.login("writer")
        self.client.post(reverse("post_create"), {"title": "New update", "excerpt": "x", "body": "y",
                                                  "action": "submit"})
        post = Post.objects.get(title="New update")
        self.assertEqual(post.status, Post.Status.PENDING)
        self.assertTrue(Notification.objects.filter(recipient=self.admin, verb="POST_PENDING").exists())
        self.client.logout()
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 404)  # hidden from the public
        self.login("boss")
        self.client.post(reverse("post_review", args=[post.slug]), {"decision": "approve"})
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.PUBLISHED)
        self.assertIsNotNone(post.published_at)
        self.assertTrue(Notification.objects.filter(recipient=self.writer, verb="POST_APPROVED").exists())

    def test_community_member_cannot_write(self):
        self.login("reader")
        self.assertEqual(self.client.get(reverse("post_create")).status_code, 403)

    def test_editing_published_post_sends_it_back_for_review(self):
        self.login("writer")
        self.client.post(reverse("post_edit", args=[self.post.slug]),
                         {"title": "Hello field", "excerpt": "e", "body": "changed", "action": "draft"})
        self.post.refresh_from_db()
        self.assertEqual(self.post.status, Post.Status.PENDING)

    def test_others_cannot_edit(self):
        self.login("reader")
        self.assertEqual(self.client.get(reverse("post_edit", args=[self.post.slug])).status_code, 403)

    def test_comment_reply_and_notifications(self):
        self.login("reader")
        self.client.post(reverse("comment_add", args=[self.post.slug]), {"body": "Great"})
        top = Comment.objects.get()
        self.assertTrue(Notification.objects.filter(recipient=self.writer, verb="COMMENT").exists())
        self.login("other")
        self.client.post(reverse("comment_add", args=[self.post.slug]), {"body": "Agree", "parent_id": top.pk})
        reply = Comment.objects.get(parent=top)
        self.assertEqual(reply.author, self.other)
        self.assertTrue(Notification.objects.filter(recipient=self.reader, verb="REPLY").exists())
        self.login("writer")
        self.client.post(reverse("comment_add", args=[self.post.slug]), {"body": "Thanks", "parent_id": reply.pk})
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, "depth-2")  # reply to a reply is indented twice

    def test_guest_cannot_comment(self):
        response = self.client.post(reverse("comment_add", args=[self.post.slug]), {"body": "Hi"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Comment.objects.exists())

    def test_removing_a_comment_with_replies_keeps_the_thread(self):
        top = Comment.objects.create(post=self.post, author=self.reader, body="Top")
        Comment.objects.create(post=self.post, author=self.other, body="Reply", parent=top)
        self.login("reader")
        self.client.post(reverse("comment_delete", args=[top.pk]))
        top.refresh_from_db()
        self.assertTrue(top.is_removed)
        self.assertEqual(Comment.objects.count(), 2)

    def test_only_author_edits_comment(self):
        c = Comment.objects.create(post=self.post, author=self.reader, body="Mine")
        self.login("other")
        self.assertEqual(self.client.post(reverse("comment_edit", args=[c.pk]), {"body": "x"}).status_code, 403)
        self.login("reader")
        self.client.post(reverse("comment_edit", args=[c.pk]), {"body": "Edited"})
        c.refresh_from_db()
        self.assertEqual(c.body, "Edited")

    def test_bookmark_toggle(self):
        self.login("reader")
        self.client.post(reverse("bookmark_toggle", args=[self.post.slug]))
        self.assertTrue(Bookmark.objects.filter(user=self.reader, post=self.post).exists())
        self.assertContains(self.client.get(reverse("saved_posts")), "Hello field")
        self.client.post(reverse("bookmark_toggle", args=[self.post.slug]))
        self.assertFalse(Bookmark.objects.exists())

    def test_home_shows_latest_posts(self):
        self.assertContains(self.client.get(reverse("home")), "Hello field")

    def test_slugs_are_unique(self):
        p = Post.objects.create(title="Hello field", author=self.writer, excerpt="e", body="b")
        self.assertNotEqual(p.slug, self.post.slug)
