"""Profile pictures: whatever a person uploads, two small WebP squares come out.

The browser already crops and shrinks before sending, but nothing here trusts
that. A script can send anything to the endpoint, so the server identifies the
file by its CONTENT (never the extension or the declared type), refuses what it
does not take, and re-encodes the rest. Re-encoding is also what removes every
metadata block: a phone photo carries the GPS position it was taken at, and a
colleague's profile picture has no business carrying that.
"""
import io
import uuid

from django.conf import settings
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PIXELS = 40_000_000
LARGE = 512
SMALL = 128
ACCEPTED_FORMATS = {"JPEG", "PNG", "WEBP"}
PREFIX = "profile-photos/"


class PhotoError(ValueError):
    """A refusal whose message is written to be shown to the person."""


def max_bytes():
    return int(float(getattr(settings, "PROFILE_PHOTO_MAX_MB", 8)) * 1024 * 1024)


def _too_big():
    mb = getattr(settings, "PROFILE_PHOTO_MAX_MB", 8)
    return PhotoError(f"That picture is larger than {mb:g} MB. Pick a smaller one "
                      "or let the editor shrink it first.")


def _render(img, side):
    # LANCZOS keeps a face sharp at 128px, where a cheaper filter turns to mush.
    out = io.BytesIO()
    img.resize((side, side), Image.LANCZOS).save(
        out, format="WEBP", quality=82, method=6)
    return out.getvalue()


def process(uploaded):
    """Return `(large_bytes, small_bytes)` for an uploaded file, or raise PhotoError."""
    limit = max_bytes()
    if getattr(uploaded, "size", 0) > limit:
        raise _too_big()
    # One byte past the limit is enough to tell, whatever size was declared.
    raw = uploaded.read(limit + 1)
    if len(raw) > limit:
        raise _too_big()
    if not raw:
        raise PhotoError("That file is empty. Pick a picture and try again.")

    try:
        img = Image.open(io.BytesIO(raw))
    except Image.DecompressionBombError:
        raise PhotoError("That picture is too large to use. Pick a smaller one.")
    except (UnidentifiedImageError, OSError, ValueError):
        raise PhotoError("That file is not a picture we can read. Use a JPEG or PNG.")

    if img.format not in ACCEPTED_FORMATS:
        raise PhotoError("Save it as a JPEG or PNG and try again.")
    # Only the header has been read so far, so the pixel count is known before
    # a single pixel is decoded: a few kilobytes can claim a billion of them.
    width, height = img.size
    if width < 1 or height < 1 or width * height > MAX_PIXELS:
        raise PhotoError("That picture is too large to use. Pick a smaller one.")

    try:
        img = ImageOps.exif_transpose(img)
        img.load()
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            flat = Image.new("RGB", rgba.size, (255, 255, 255))
            flat.paste(rgba, mask=rgba.getchannel("A"))
            img = flat
        else:
            img = img.convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise PhotoError("That picture is damaged and could not be read. Pick another.")

    # Centre square: the browser editor has already chosen the crop, so this
    # only matters for a direct upload, where the middle is the best guess.
    side = min(img.size)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    img = img.crop((left, top, left + side, top + side))
    return _render(img, LARGE), _render(img, SMALL)


def new_names():
    token = uuid.uuid4().hex
    return f"{PREFIX}{token}.webp", f"{PREFIX}{token}-{SMALL}.webp"


def version_of(name):
    """The first 12 hex characters of the file's uuid, or None with no photo."""
    if not name:
        return None
    return name.rsplit("/", 1)[-1].split(".")[0].split("-")[0][:12] or None
