import hashlib
import logging
import tempfile
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image, ImageOps
from django.conf import settings

logger = logging.getLogger(__name__)

ALLOWED_HOSTS = {"upload.meeshosupplyassets.com"}
THUMBNAIL_SIZE = (120, 160)
THUMBNAIL_QUALITY = 75
CACHE_DIRECTORY = "sku_thumbnails"
MAX_DOWNLOAD_SIZE = 15 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000


def is_allowed_url(url):
    try:
        parsed = urlparse(url)
        return (
            parsed.scheme == "https"
            and parsed.hostname in ALLOWED_HOSTS
            and parsed.port in (None, 443)
            and not parsed.username
            and not parsed.password
        )
    except (ValueError, TypeError):
        return False


def thumbnail_filename(url):
    key = f"v1:{url}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest() + ".webp"


def thumbnail_path(url):
    return (
        Path(settings.MEDIA_ROOT)
        / CACHE_DIRECTORY
        / thumbnail_filename(url)
    )


def get_thumbnail_url(url):
    if not url or not is_allowed_url(url):
        return url

    if thumbnail_path(url).is_file():
        return (
            settings.MEDIA_URL.rstrip("/")
            + "/"
            + CACHE_DIRECTORY
            + "/"
            + thumbnail_filename(url)
        )

    return url


def generate_thumbnail(url):
    if not url or not is_allowed_url(url):
        return False

    target = thumbnail_path(url)

    if target.is_file():
        return True

    temp_path = None

    try:
        target.parent.mkdir(parents=True, exist_ok=True)

        with requests.get(
            url,
            timeout=(5, 20),
            stream=True,
            allow_redirects=False,
        ) as response:
            if response.status_code != 200:
                return False

            data = bytearray()

            for chunk in response.iter_content(65536):
                data.extend(chunk)

                if len(data) > MAX_DOWNLOAD_SIZE:
                    raise ValueError("Image exceeds download limit")

        with Image.open(BytesIO(data)) as original:
            if original.width * original.height > MAX_IMAGE_PIXELS:
                raise ValueError("Image exceeds pixel limit")

            image = ImageOps.exif_transpose(original)
            image.thumbnail(
                THUMBNAIL_SIZE,
                Image.Resampling.LANCZOS,
            )

            image = image.convert("RGB")

            with tempfile.NamedTemporaryFile(
                dir=target.parent,
                suffix=".webp",
                delete=False,
            ) as temp:
                temp_path = Path(temp.name)

            image.save(
                temp_path,
                format="WEBP",
                quality=THUMBNAIL_QUALITY,
                method=4,
            )

        temp_path.chmod(0o644)
        temp_path.replace(target)

        return True

    except Exception as exc:
        logger.warning(
            "SKU thumbnail generation failed: %s",
            type(exc).__name__,
        )
        return False

    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()
