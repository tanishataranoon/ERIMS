from django.contrib import admin

from .models import Bookmark, Category, Comment, Post


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "category", "status", "published_at", "view_count")
    list_filter = ("status", "category")
    search_fields = ("title", "body")
    raw_id_fields = ("author", "reviewed_by", "cover")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("post", "author", "parent", "created_at", "is_removed")
    list_filter = ("is_removed",)
    raw_id_fields = ("post", "author", "parent")


admin.site.register(Bookmark)
