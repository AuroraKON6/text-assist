"""Local document extraction (docx / txt / md), in-memory only.

Security: files are never written to disk; filenames are sanitized and never
used as server paths; size, magic header and compression ratio are validated;
macro / encrypted / corrupted documents are rejected. Logs record only type,
size and extracted char count — never the body.
"""
from __future__ import annotations

import io
import posixpath
import zipfile

from docx import Document
from docx.oxml.ns import qn

from app.config import get_settings
from app.services.tokenizer import estimate_tokens

_ZIP_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_MAX_COMPRESSION_RATIO = 100

SUPPORTED = {".docx", ".txt", ".md"}


class ExtractError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def safe_filename(name: str) -> str:
    base = posixpath.basename(name.replace("\\", "/"))
    return base or "upload"


def _read_docx(data: bytes) -> list[str]:
    parts: list[str] = []
    doc = Document(io.BytesIO(data))
    body = doc.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            text = "".join(node.text or "" for node in child.iter(qn("w:t")))
            if text.strip():
                parts.append(text.strip())
        elif child.tag == qn("w:tbl"):
            for row in child.iterchildren():
                cells = []
                for cell in row.iterchildren():
                    ctext = "".join(
                        node.text or "" for node in cell.iter(qn("w:t"))
                    )
                    if ctext.strip():
                        cells.append(ctext.strip())
                line = " | ".join(cells)
                if line:
                    parts.append(line)
    return parts


def _check_zip_safety(data: bytes) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ExtractError("文件已损坏或不是有效的 .docx。") from exc
    with zf:
        names = zf.namelist()
        if "word/vbaProject.bin" in names:
            raise ExtractError("不支持含宏的文档（.docm），请另存为不含宏的 .docx。")
        if "EncryptedPackage" in names or "EncryptionInfo" in names:
            raise ExtractError("不支持加密的 Word 文档，请先解密。")
        compressed = sum(i.compress_size for i in zf.infolist())
        uncompressed = sum(i.file_size for i in zf.infolist())
        if compressed > 0 and uncompressed / compressed > _MAX_COMPRESSION_RATIO:
            raise ExtractError("文件压缩比异常，已拒绝解析。")


def extract(filename: str, data: bytes) -> dict:
    settings = get_settings()
    if len(data) > settings.max_upload_bytes:
        raise ExtractError("文件过大，超过上传限制。", status=413)

    ext = posixpath.splitext(filename)[1].lower()
    if ext == ".doc":
        raise ExtractError("暂不支持旧版.doc格式，请在Word中另存为.docx后重新上传。")
    if ext not in SUPPORTED:
        raise ExtractError("暂不支持该文件格式，请上传 .docx / .txt / .md。")

    warnings: list[str] = []
    if ext == ".docx":
        if data[:4] == _OLE_MAGIC:
            raise ExtractError("该文件为旧版/加密二进制 Word 文档，请另存为 .docx。")
        if data[:4] != _ZIP_MAGIC:
            raise ExtractError("文件已损坏或不是有效的 .docx。")
        _check_zip_safety(data)
        try:
            parts = _read_docx(data)
        except ExtractError:
            raise
        except Exception as exc:
            raise ExtractError("文件已损坏，无法解析 .docx。") from exc
        content = "\n".join(parts)
    else:
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ExtractError("文件编码不是 UTF-8，无法安全读取。") from exc

    if len(content) > settings.max_document_chars:
        raise ExtractError("文档字符数超过允许上限，请拆分后导入。", status=413)

    return {
        "filename": safe_filename(filename),
        "content": content,
        "charCount": len(content),
        "estimatedTokens": estimate_tokens(content),
        "warnings": warnings,
    }
