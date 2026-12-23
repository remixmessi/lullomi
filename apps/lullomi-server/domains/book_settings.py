"""作者手动写作偏好与私有封面。自动调用由 automation 独立管理。"""

from base64 import b64decode
from io import BytesIO
from typing import Literal, get_args
from uuid import UUID

from django.utils.timezone import now
from PIL import Image, ImageOps

from common.db import Problem, active, add, change, require

from . import models as m
from .connections import profile
from .files import policy, store

Language = Literal["zh-Hans", "zh-Hant", "en", "ja", "ko"]
BookStatus = Literal["active", "paused", "completed"]
MAX_COVER = 5 * 1024**2
MANUAL_DEFAULTS = {"language": "zh-Hans", "writer_model_id": None, "review_model_id": None}


def cover_bytes(value):
    require(
        isinstance(value, str) and len(value) <= 4 * ((MAX_COVER + 2) // 3), 422, "invalid_cover"
    )
    try:
        raw = b64decode(value, validate=True)
        limit = min(policy().upload_bytes, MAX_COVER)
        require(len(raw) <= limit, 413, "cover_too_large")
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as source:
            require(
                source.width * source.height <= 12_000_000
                and not getattr(source, "is_animated", False),
                422,
                "invalid_cover",
            )
            source.thumbnail((1440, 1440))
            image = ImageOps.exif_transpose(source).convert("RGBA")
            clean = Image.new("RGB", image.size, "white")
            clean.paste(image, mask=image.getchannel("A"))
            output = BytesIO()
            clean.save(output, "JPEG", quality=88)
            require(output.tell() <= limit, 413, "cover_too_large")
            return output.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Problem(422, "invalid_cover", "请上传有效的静态 JPG、PNG 或 WebP 图片。") from None


def preferences(p):
    return active(
        m.ProjectOverride, owner_id=p.owner_id, project_id=p.id, feature="manual_writing"
    ).first()


def describe(p):
    entry = preferences(p)
    return MANUAL_DEFAULTS | (entry.value_json if entry else {})


def goal(p):
    return (
        active(m.WritingGoal, owner_id=p.owner_id, project_id=p.id, period="total", metric="words")
        .values_list("target", flat=True)
        .first()
    )


def update(p, data):
    """调用者持作品行锁。消费偏好字段，剩余内容与作品资料一起写入。"""
    if "status" in data:
        require(data["status"] in get_args(BookStatus))
    if "word_target" in data:
        target = data.pop("word_target")
        require(target is None or (type(target) is int and 0 < target <= 2**53 - 1))
        m.WritingGoal.objects.update_or_create(
            owner_id=p.owner_id,
            project_id=p.id,
            period="total",
            metric="words",
            defaults={"target": target},
        )
    if "cover_base64" in data:
        value = data.pop("cover_base64")
        next_cover = (
            store(p.owner_id, cover_bytes(value), "image/jpeg") if value is not None else None
        )
        if p.cover_id:
            active(m.FileObject, owner_id=p.owner_id, id=p.cover_id).update(expires_at=now())
        data["cover_id"] = next_cover.id if next_cover else None
    if not MANUAL_DEFAULTS.keys() & data.keys():
        return
    entry = preferences(p)
    settings = MANUAL_DEFAULTS | (entry.value_json if entry else {})
    for key in MANUAL_DEFAULTS.keys() & data.keys():
        value = data.pop(key)
        if key == "language":
            require(value in get_args(Language))
        elif value is not None:
            require(isinstance(value, str))
            try:
                value = str(UUID(value))
            except ValueError:
                raise Problem() from None
            profile(p.owner_id, value)
        settings[key] = value
    if entry:
        change(entry, value_json=settings)
    elif settings != MANUAL_DEFAULTS:
        add(
            m.ProjectOverride,
            owner_id=p.owner_id,
            project_id=p.id,
            feature="manual_writing",
            mode="custom",
            value_json=settings,
        )
