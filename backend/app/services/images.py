"""Saving uploaded photos.

Every upload is opened with Pillow, so only real images get through. It is turned
upright from its EXIF data, scaled down, stripped of metadata (which can hold GPS
positions) and saved as WebP in two sizes: a large one and a thumbnail.
"""

import logging
import uuid
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

from app.core.config import settings

log = logging.getLogger(__name__)

Image.MAX_IMAGE_PIXELS = 50_000_000  # refuse "decompression bomb" images
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "MPO"}  # MPO: JPEGs from some phone cameras
LARGE_SIZE = 1920
THUMB_SIZE = 640


@dataclass
class SavedImage:
    file_path: str
    thumb_path: str
    width: int
    height: int


async def _read_limited(upload: UploadFile) -> bytes:
    limit = settings.max_upload_mb * 1024 * 1024
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"{upload.filename or 'The file'} is larger than {settings.max_upload_mb} MB.",
        )
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"{upload.filename or 'The file'} is empty.")
    return data


def _open(data: bytes, filename: str) -> Image.Image:
    bad = HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=f"{filename} is not a photo we can use. Upload a JPG, PNG or WebP file.",
    )
    try:
        with Image.open(BytesIO(data)) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise bad
        image = Image.open(BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise bad from exc
    return image


def _prepare(image: Image.Image) -> Image.Image:
    image = ImageOps.exif_transpose(image)
    has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
    return image.convert("RGBA" if has_alpha else "RGB")


def _save(image: Image.Image, max_side: int, path: Path, quality: int) -> tuple[int, int]:
    copy = image.copy()
    copy.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    copy.save(path, "WEBP", quality=quality, method=4)
    return copy.size


async def save_upload(upload: UploadFile, folder: str) -> SavedImage:
    """Save an uploaded photo. Resizing runs in a worker thread so other requests are not held up."""
    data = await _read_limited(upload)
    return await run_in_threadpool(save_image_bytes, data, upload.filename or "The file", folder)


def save_image_bytes(data: bytes, filename: str, folder: str) -> SavedImage:
    """Check a photo, then store a large and a thumbnail WebP copy under media/<folder>/."""
    image = _prepare(_open(data, filename))
    name = uuid.uuid4().hex
    rel_large = f"{folder}/{name}.webp"
    rel_thumb = f"{folder}/{name}_thumb.webp"
    root = settings.media_root
    try:
        width, height = _save(image, LARGE_SIZE, root / rel_large, quality=82)
        _save(image, THUMB_SIZE, root / rel_thumb, quality=78)
    except Exception:
        delete_files(rel_large, rel_thumb)
        raise
    return SavedImage(file_path=rel_large, thumb_path=rel_thumb, width=width, height=height)


def delete_files(*paths: str) -> None:
    root = settings.media_root.resolve()
    for rel in paths:
        if not rel:
            continue
        target = (root / rel).resolve()
        if not target.is_relative_to(root):
            log.warning("Refusing to delete a file outside the media folder: %s", rel)
            continue
        try:
            target.unlink(missing_ok=True)
        except OSError:
            log.exception("Could not delete %s", target)
