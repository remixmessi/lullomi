"""纯文本解析，不解包到磁盘，不解析外部链接。"""

from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree
from ninja import File, UploadedFile
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from common.db import Problem, actor, add, fields, require
from common.web import api

from . import models as m
from .files import decode, policy, store
from .flows import NAMES, Version, check, save_version


def safe_zip(raw, skill=False, excluded=None):
    try:
        with ZipFile(BytesIO(raw)) as archive:
            entries = archive.infolist()
            names = set()
            require(0 < len(entries) <= 256 and sum(i.file_size for i in entries) <= 32 * 1024**2)
            files = {}
            for i in entries:
                name = i.filename
                path = PurePosixPath(name)
                require(
                    name not in names
                    and not path.is_absolute()
                    and ".." not in path.parts
                    and "\\" not in name
                    and ":" not in name
                    and not i.flag_bits & 1
                    and (i.external_attr >> 16) & 0o170000 != 0o120000
                )
                names.add(name)
                if i.is_dir():
                    continue
                if skill:
                    if excluded is not None and path.suffix.lower() not in {".md", ".txt"}:
                        excluded.append(name)
                        continue
                    limit = 1024**2 if excluded is not None and name == "SKILL.md" else 256 * 1024
                    require(path.suffix.lower() in {".md", ".txt"} and i.file_size <= limit)
                    files[name] = decode(archive.read(i))
                elif name == "word/document.xml":
                    require(i.file_size <= 8 * 1024**2)
                    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                    doc = ElementTree.fromstring(archive.read(i))
                    files[name] = "\n".join(
                        "".join(t.text or "" for t in p.iter(ns + "t")) for p in doc.iter(ns + "p")
                    )
            require("SKILL.md" in files if skill else "word/document.xml" in files)
            return files
    except (BadZipFile, ValueError, ElementTree.ParseError, NotImplementedError, EOFError):
        raise Problem(422, "invalid_archive") from None


def extract(raw, name):
    require(0 < len(raw) <= policy().upload_bytes, 413, "upload_limit")
    suffix = PurePosixPath(name).suffix.lower()
    if suffix == ".docx":
        text = safe_zip(raw)["word/document.xml"]
    elif suffix == ".pdf":
        require(raw.startswith(b"%PDF-"))
        try:
            reader = PdfReader(BytesIO(raw), strict=True)
            require(not reader.is_encrypted and len(reader.pages) <= 500)
            text = "\f".join(p.extract_text() for p in reader.pages)
        except (PdfReadError, ValueError, KeyError, IndexError, TypeError, RecursionError):
            raise Problem(422, "invalid_pdf") from None
    else:
        require(suffix in (".txt", ".md", ".markdown"))
        text = decode(raw)
    require(
        text.strip() and "\0" not in text and len(text.encode()) <= policy().upload_bytes,
        422,
        "no_text",
    )
    return text


@api.post("/resources/upload")
def upload_document(request, file: File[UploadedFile]):
    uid = request.user.id
    raw = file.read(policy().upload_bytes + 1)
    text = extract(raw, file.name)
    with actor(uid):
        f = store(uid, raw, "application/octet-stream")
        asset = add(
            m.Asset,
            owner_id=uid,
            kind="document",
            title=file.name,
            file_id=f.id,
            body=text,
            tags=[],
            checksum=sha256(raw).hexdigest(),
        )
        return fields(asset, "title body file_id checksum")


@api.post("/skills/preview")
def preview_skill(request, file: File[UploadedFile]):
    # ZIP 目录和文件名会增加少量字节。解压后的纯文本另有总量限制。
    raw = file.read(2 * 1024**2 + 1)
    require(len(raw) <= 2 * 1024**2, 413, "upload_limit")
    excluded = []
    if file.name.lower().endswith(".zip"):
        files = safe_zip(raw, True, excluded)
        text = files.pop("SKILL.md")
    else:
        require(file.name.lower().endswith((".md", ".txt")))
        text, files = decode(raw), {}
    require(text.strip())
    definition = {"text": text, "files": files}
    check("skills", definition)
    return {"definition": definition, "excluded": excluded}


@api.post("/skills/upload")
def upload_skill(request, file: File[UploadedFile]):
    raw = file.read(1024**2 + 1)
    require(len(raw) <= 1024**2)
    if file.name.lower().endswith(".zip"):
        files = safe_zip(raw, True)
        text = files.pop("SKILL.md") + "".join(
            f"\n\n## {name}\n{body}" for name, body in sorted(files.items())
        )
    else:
        require(file.name.lower().endswith((".md", ".txt")))
        text = decode(raw)
    require(text.strip() and len(text.encode()) <= 1024**2)
    return fields(
        save_version(
            request.user.id, "skills", Version(title=file.name[:160], definition={"text": text})
        ),
        NAMES,
    )
