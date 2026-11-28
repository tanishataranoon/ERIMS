"""
Turning an upload into a StoredFile row.

Images are opened with Pillow, rotated according to EXIF, resized and re-saved as JPEG.
Re-encoding strips metadata (GPS location in phone photos) and anything that isn't
really an image. PDFs are accepted for verification documents only.
"""
from io import BytesIO

from django.core.exceptions import ValidationError
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import StoredFile

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
SIZES = {
    StoredFile.Kind.AVATAR: (400, 400),     # square crop
    StoredFile.Kind.COVER: (1600, 900),     # fit inside
    StoredFile.Kind.DOCUMENT: (2000, 2000), # fit inside
}


def _check_size(upload):
    if upload.size > MAX_UPLOAD_BYTES:
        raise ValidationError("The file is larger than 5 MB. Choose a smaller file.")


def _image_bytes(upload, kind):
    try:
        image = Image.open(upload)
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError("This file is not an image we can read. Upload a JPG, PNG or WebP.") from exc
    image = ImageOps.exif_transpose(image).convert("RGB")
    if kind == StoredFile.Kind.AVATAR:
        image = ImageOps.fit(image, SIZES[kind], Image.Resampling.LANCZOS)
    else:
        image.thumbnail(SIZES[kind], Image.Resampling.LANCZOS)
    out = BytesIO()
    image.save(out, format="JPEG", quality=82, optimize=True)
    return out.getvalue(), image.width, image.height


def validate_image(upload):
    """Form-level check so errors appear next to the field."""
    _check_size(upload)
    _image_bytes(upload, StoredFile.Kind.COVER)
    upload.seek(0)
    return upload


def validate_document(upload):
    _check_size(upload)
    head = upload.read(5)
    upload.seek(0)
    if head == b"%PDF-":
        return upload
    try:
        _image_bytes(upload, StoredFile.Kind.DOCUMENT)
    except ValidationError as exc:
        raise ValidationError("Upload the letter as a PDF or a photo (JPG or PNG).") from exc
    upload.seek(0)
    return upload


def store_upload(upload, *, kind, user=None):
    """Save an uploaded file in the database and return the StoredFile."""
    _check_size(upload)
    upload.seek(0)
    name = (upload.name or "")[:150]
    if kind == StoredFile.Kind.DOCUMENT and upload.read(5) == b"%PDF-":
        upload.seek(0)
        data = upload.read()
        return StoredFile.objects.create(
            kind=kind, data=data, content_type="application/pdf", filename=name,
            size=len(data), is_public=False, uploaded_by=user,
        )
    upload.seek(0)
    data, width, height = _image_bytes(upload, kind)
    return StoredFile.objects.create(
        kind=kind,
        data=data,
        content_type="image/jpeg",
        filename=name.rsplit(".", 1)[0] + ".jpg" if name else "image.jpg",
        size=len(data),
        width=width,
        height=height,
        is_public=kind != StoredFile.Kind.DOCUMENT,
        uploaded_by=user,
    )
