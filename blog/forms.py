from django import forms

from accounts.forms import StyledFormMixin
from core.files import validate_image

from .models import Comment, Post


class PostForm(StyledFormMixin, forms.ModelForm):
    cover_upload = forms.ImageField(required=False, label="Cover image",
                                    help_text="Optional. Landscape photos work best (JPG, PNG, WebP up to 5 MB).")
    remove_cover = forms.BooleanField(required=False, label="Remove current cover")

    class Meta:
        model = Post
        fields = ["title", "category", "excerpt", "body"]
        widgets = {
            "excerpt": forms.Textarea(attrs={"rows": 2}),
            "body": forms.Textarea(attrs={"rows": 16}),
        }
        help_texts = {"body": "Plain text. Leave an empty line between paragraphs."}

    def clean_cover_upload(self):
        upload = self.cleaned_data.get("cover_upload")
        return validate_image(upload) if upload else upload


class CommentForm(StyledFormMixin, forms.ModelForm):
    parent_id = forms.IntegerField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Comment
        fields = ["body"]
        labels = {"body": ""}
        widgets = {"body": forms.Textarea(attrs={"rows": 3, "placeholder": "Add to the discussion"})}

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if not body:
            raise forms.ValidationError("Write something first.")
        return body


class ReviewPostForm(StyledFormMixin, forms.Form):
    note = forms.CharField(required=False, max_length=255, label="Note to the author")
