from uuid import UUID

from pydantic import Field

from common.web import Input

from .book_settings import Language


class ProjectIn(Input):
    title: str = Field(min_length=1, max_length=200)
    synopsis: str | None = None
    genre: str | None = None
    language: Language = Field("zh-Hans", exclude_if=lambda value: value == "zh-Hans")
    cover_base64: str | None = Field(None, exclude_if=lambda value: value is None)


class ChapterIn(Input):
    title: str = Field(min_length=1, max_length=200)
    volume_id: UUID | None = None
    sort_key: int | None = None
    chapter_kind: str = "body"
    display_number: str | None = None
    client_chapter_id: UUID | None = None
    initial_text: str = Field("", exclude_if=lambda value: value == "")


class DraftIn(Input):
    plain_text: str
    content_json: list[dict] | None = None


class FinalizeIn(Input):
    revision_id: UUID


class VolumeIn(Input):
    title: str = Field(min_length=1, max_length=200)
    sort_key: int = 0
