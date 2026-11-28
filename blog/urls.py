from django.urls import path

from . import views

urlpatterns = [
    path("", views.post_list, name="post_list"),
    path("write/", views.post_create, name="post_create"),
    path("mine/", views.my_posts, name="my_posts"),
    path("saved/", views.saved_posts, name="saved_posts"),
    path("moderation/", views.moderation, name="moderation"),
    path("comments/<int:pk>/edit/", views.comment_edit, name="comment_edit"),
    path("comments/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
    path("<slug:slug>/", views.post_detail, name="post_detail"),
    path("<slug:slug>/edit/", views.post_edit, name="post_edit"),
    path("<slug:slug>/delete/", views.post_delete, name="post_delete"),
    path("<slug:slug>/review/", views.post_review, name="post_review"),
    path("<slug:slug>/comment/", views.comment_add, name="comment_add"),
    path("<slug:slug>/bookmark/", views.bookmark_toggle, name="bookmark_toggle"),
]
