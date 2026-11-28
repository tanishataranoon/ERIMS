from collections import defaultdict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts import roles
from accounts.roles import capability_required
from accounts.services import admins
from core.files import store_upload
from core.models import Notification, StoredFile
from core.notify import notify

from .forms import CommentForm, PostForm, ReviewPostForm
from .models import Bookmark, Category, Comment, Post

S = Post.Status
MAX_DEPTH = 3  # replies deeper than this are shown at the same indent


def _published():
    return (
        Post.objects.filter(status=S.PUBLISHED)
        .select_related("author", "author__profile", "author__profile__avatar", "category", "cover")
        .annotate(comment_count=Count("comments", filter=Q(comments__is_removed=False)))
        .order_by("-published_at", "-id")
    )


def post_list(request):
    posts = _published()
    category = request.GET.get("category", "")
    query = request.GET.get("q", "").strip()
    if category:
        posts = posts.filter(category__slug=category)
    if query:
        posts = posts.filter(Q(title__icontains=query) | Q(excerpt__icontains=query) | Q(body__icontains=query))
    page = Paginator(posts, 9).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "blog/post_list.html", {
        "page": page,
        "featured": page.object_list[0] if page.number == 1 and not query and not category and page.object_list else None,
        "categories": Category.objects.annotate(n=Count("posts", filter=Q(posts__status=S.PUBLISHED))).filter(n__gt=0),
        "selected_category": category,
        "query": query,
        "querystring": params.urlencode(),
    })


def _can_see(user, post):
    if post.status == S.PUBLISHED:
        return True
    return user.is_authenticated and (post.author_id == user.pk or roles.can(user, "moderate_blog"))


def _comment_tree(post):
    comments = list(
        post.comments.select_related("author", "author__profile", "author__profile__avatar").order_by("created_at")
    )
    children = defaultdict(list)
    for c in comments:
        children[c.parent_id].append(c)

    flat = []

    def walk(parent_id, depth):
        for c in children.get(parent_id, []):
            c.depth = min(depth, MAX_DEPTH)
            c.reply_count = len(children.get(c.id, []))
            flat.append(c)
            walk(c.id, depth + 1)

    walk(None, 0)
    return flat, sum(1 for c in comments if not c.is_removed)


def post_detail(request, slug):
    post = get_object_or_404(
        Post.objects.select_related("author", "author__profile", "author__profile__avatar", "category", "cover"),
        slug=slug,
    )
    if not _can_see(request.user, post):
        raise Http404
    if post.status == S.PUBLISHED:
        Post.objects.filter(pk=post.pk).update(view_count=F("view_count") + 1)
    comments, comment_total = _comment_tree(post)
    related = _published().filter(category=post.category).exclude(pk=post.pk)[:3] if post.category else []
    user = request.user
    return render(request, "blog/post_detail.html", {
        "post": post,
        "paragraphs": [p.strip() for p in post.body.replace("\r\n", "\n").split("\n\n") if p.strip()],
        "comments": comments,
        "comment_total": comment_total,
        "comment_form": CommentForm(),
        "can_comment": roles.can(user, "comment") and post.status == S.PUBLISHED,
        "can_edit": user.is_authenticated and (post.author_id == user.pk or roles.can(user, "moderate_blog")),
        "can_moderate": roles.can(user, "moderate_blog"),
        "is_bookmarked": user.is_authenticated and Bookmark.objects.filter(user=user, post=post).exists(),
        "related": related,
        "review_form": ReviewPostForm() if post.status == S.PENDING and roles.can(user, "moderate_blog") else None,
    })


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
def _save_post(request, form, post, *, creating):
    user = request.user
    action = request.POST.get("action", "draft")
    is_moderator = roles.can(user, "moderate_blog")
    with transaction.atomic():
        post = form.save(commit=False)
        if creating:
            post.author = user
        old_cover = post.cover
        if form.cleaned_data.get("cover_upload"):
            post.cover = store_upload(form.cleaned_data["cover_upload"], kind=StoredFile.Kind.COVER, user=user)
        elif form.cleaned_data.get("remove_cover"):
            post.cover = None

        if action == "publish" and is_moderator:
            post.status = S.PUBLISHED
            post.published_at = post.published_at or timezone.now()
            post.reviewed_by = user
            message = "Post published."
        elif action == "submit":
            post.status = S.PENDING
            post.review_note = ""
            message = "Post sent for review. An admin will publish it."
        else:
            # Saving a published post as a non-moderator sends it back for review.
            if post.status == S.PUBLISHED and not is_moderator:
                post.status = S.PENDING
                message = "Changes saved. The post is hidden until an admin approves the update."
            elif post.status == S.PUBLISHED:
                message = "Changes saved."
            else:
                post.status = S.DRAFT
                message = "Draft saved."
        post.save()
        if old_cover is not None and old_cover != post.cover:
            old_cover.delete()
    if post.status == S.PENDING:
        notify(admins(), verb=Notification.Verb.POST_PENDING, actor=user,
               message=f"{user.username} sent “{post.title}” for review.", url=post.get_absolute_url())
    messages.success(request, message)
    return post


@capability_required("write_blog")
def post_create(request):
    form = PostForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        post = _save_post(request, form, Post(), creating=True)
        return redirect(post.get_absolute_url() if post.status == S.PUBLISHED else "my_posts")
    return render(request, "blog/post_form.html", {"form": form, "title": "Write a post"})


@login_required
def post_edit(request, slug):
    post = get_object_or_404(Post, slug=slug)
    if not (post.author_id == request.user.pk and roles.can(request.user, "write_blog")) and not roles.can(
        request.user, "moderate_blog"
    ):
        raise PermissionDenied
    form = PostForm(request.POST or None, request.FILES or None, instance=post)
    if request.method == "POST" and form.is_valid():
        post = _save_post(request, form, post, creating=False)
        return redirect(post.get_absolute_url() if post.status == S.PUBLISHED else "my_posts")
    return render(request, "blog/post_form.html", {"form": form, "post": post, "title": f"Edit “{post.title}”"})


@login_required
@require_POST
def post_delete(request, slug):
    post = get_object_or_404(Post, slug=slug)
    if post.author_id != request.user.pk and not roles.can(request.user, "moderate_blog"):
        raise PermissionDenied
    if post.cover:
        post.cover.delete()
    post.delete()
    messages.success(request, "Post deleted.")
    return redirect("my_posts")


@capability_required("write_blog")
def my_posts(request):
    posts = Post.objects.filter(author=request.user).select_related("category").annotate(
        comment_count=Count("comments"))
    return render(request, "blog/my_posts.html", {"posts": posts})


@capability_required("moderate_blog")
def moderation(request):
    pending = Post.objects.filter(status=S.PENDING).select_related("author", "category").order_by("updated_at")
    recent = Post.objects.filter(reviewed_by__isnull=False).exclude(status=S.PENDING).select_related(
        "author", "reviewed_by").order_by("-updated_at")[:10]
    return render(request, "blog/moderation.html", {"pending": pending, "recent": recent, "form": ReviewPostForm()})


@capability_required("moderate_blog")
@require_POST
def post_review(request, slug):
    post = get_object_or_404(Post, slug=slug, status=S.PENDING)
    form = ReviewPostForm(request.POST)
    form.is_valid()
    note = form.cleaned_data.get("note", "")
    if request.POST.get("decision") == "approve":
        post.status = S.PUBLISHED
        post.published_at = post.published_at or timezone.now()
        verb, message = Notification.Verb.POST_APPROVED, f"Your post “{post.title}” is published."
    else:
        post.status = S.REJECTED
        verb, message = Notification.Verb.POST_REJECTED, f"Your post “{post.title}” needs changes."
        if note:
            message += f" Note: {note}"
    post.review_note = note
    post.reviewed_by = request.user
    post.save()
    notify(post.author, verb=verb, message=message, url=post.get_absolute_url(), actor=request.user)
    messages.success(request, "Post published." if post.status == S.PUBLISHED else "Post returned to the author.")
    return redirect(request.POST.get("next") or "moderation")


# ---------------------------------------------------------------------------
# Comments and bookmarks
# ---------------------------------------------------------------------------
@capability_required("comment")
@require_POST
def comment_add(request, slug):
    post = get_object_or_404(Post, slug=slug, status=S.PUBLISHED)
    form = CommentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Write something before posting a comment.")
        return redirect(post.get_absolute_url() + "#comments")
    parent = None
    if form.cleaned_data.get("parent_id"):
        parent = get_object_or_404(Comment, pk=form.cleaned_data["parent_id"], post=post)
        if parent.is_removed:
            messages.error(request, "You can't reply to a removed comment.")
            return redirect(post.get_absolute_url() + "#comments")
    comment = Comment.objects.create(post=post, author=request.user, parent=parent, body=form.cleaned_data["body"])
    url = f"{post.get_absolute_url()}#comment-{comment.pk}"
    who = request.user.username
    if parent is not None and parent.author:
        notify(parent.author, verb=Notification.Verb.REPLY, actor=request.user, url=url,
               message=f"{who} replied to your comment on “{post.title}”.")
    if post.author and (parent is None or parent.author_id != post.author_id):
        notify(post.author, verb=Notification.Verb.COMMENT, actor=request.user, url=url,
               message=f"{who} commented on “{post.title}”.")
    messages.success(request, "Reply posted." if parent else "Comment posted.")
    return redirect(url)


def _own_comment(request, pk):
    comment = get_object_or_404(Comment.objects.select_related("post"), pk=pk)
    if comment.author_id != request.user.pk and not roles.can(request.user, "moderate_blog"):
        raise PermissionDenied
    return comment


@login_required
@require_POST
def comment_edit(request, pk):
    comment = _own_comment(request, pk)
    if comment.author_id != request.user.pk:
        raise PermissionDenied  # moderators may remove, not rewrite
    body = request.POST.get("body", "").strip()
    if body and not comment.is_removed:
        comment.body = body[:2000]
        comment.save(update_fields=["body", "updated_at"])
        messages.success(request, "Comment updated.")
    return redirect(f"{comment.post.get_absolute_url()}#comment-{comment.pk}")


@login_required
@require_POST
def comment_delete(request, pk):
    comment = _own_comment(request, pk)
    url = comment.post.get_absolute_url() + "#comments"
    if comment.replies.exists():
        comment.is_removed = True
        comment.body = ""
        comment.save(update_fields=["is_removed", "body", "updated_at"])
    else:
        comment.delete()
    messages.success(request, "Comment removed.")
    return redirect(url)


@login_required
@require_POST
def bookmark_toggle(request, slug):
    post = get_object_or_404(Post, slug=slug, status=S.PUBLISHED)
    bookmark = Bookmark.objects.filter(user=request.user, post=post).first()
    if bookmark:
        bookmark.delete()
        messages.info(request, "Removed from saved posts.")
    else:
        Bookmark.objects.create(user=request.user, post=post)
        messages.success(request, "Saved. Find it under Saved posts.")
    return redirect(request.POST.get("next") or post.get_absolute_url())


@login_required
def saved_posts(request):
    bookmarks = Bookmark.objects.filter(user=request.user, post__status=S.PUBLISHED).select_related(
        "post", "post__author", "post__category", "post__cover")
    return render(request, "blog/saved.html", {"bookmarks": bookmarks})
