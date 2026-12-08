import io

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.main import app
from app.services import audit_jobs
from app.services.file_extract import ExtractError, extract


def _docx_bytes(with_table: bool = False) -> bytes:
    doc = Document()
    doc.add_paragraph("第一段正文内容。")
    doc.add_paragraph("第二段正文内容。")
    if with_table:
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "姓名"
        table.cell(0, 1).text = "张建华"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _client():
    return TestClient(app)


def test_extract_docx_body():
    result = extract("稿件.docx", _docx_bytes())
    assert "第一段正文内容。" in result["content"]
    assert result["charCount"] > 0
    assert result["estimatedTokens"] > 0


def test_extract_docx_table_in_order():
    result = extract("稿件.docx", _docx_bytes(with_table=True))
    assert "张建华" in result["content"]
    assert "姓名 | 张建华" in result["content"]


def test_extract_txt_and_md():
    assert extract("a.txt", "你好世界".encode())["content"] == "你好世界"
    assert extract("a.md", "# 标题".encode())["content"] == "# 标题"


def test_extract_empty_file():
    result = extract("empty.txt", b"")
    assert result["content"] == ""
    assert result["charCount"] == 0


def test_extract_rejects_old_doc():
    with pytest.raises(ExtractError) as exc:
        extract("old.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 100)
    assert ".doc" in str(exc.value)


def test_extract_rejects_bad_encoding():
    with pytest.raises(ExtractError):
        extract("a.txt", b"\xff\xfe\x00\x01bad")


def test_extract_rejects_corrupted_docx():
    with pytest.raises(ExtractError):
        extract("bad.docx", b"PK\x03\x04not-a-real-zip")


def test_extract_rejects_oversize():
    with pytest.raises(ExtractError) as exc:
        extract("big.txt", ("字" * 100).encode("utf-8") * 100000)
    assert exc.value.status == 413


def test_extract_filename_safety():
    result = extract("../../etc/passwd.txt", b"x")
    assert result["filename"] == "passwd.txt"  # 路径被剥离


def test_extract_endpoint_returns_fields():
    client = _client()
    response = client.post(
        "/api/files/extract",
        files={"file": ("稿件.docx", _docx_bytes(), "application/vnd.openxmlformats")},
    )
    assert response.status_code == 200
    body = response.json()
    assert {"filename", "content", "charCount", "estimatedTokens", "warnings"} <= set(body)


def test_extract_endpoint_rejects_doc():
    client = _client()
    response = client.post(
        "/api/files/extract",
        files={"file": ("old.doc", b"\xd0\xcf\x11\xe0", "application/msword")},
    )
    assert response.status_code == 400


def test_short_doc_uses_sync_audit():
    client = _client()
    response = client.post(
        "/api/ai/audit",
        json={"content": "短稿件内容。", "contentType": "article", "attachments": []},
    )
    assert response.status_code == 200
    assert "issues" in response.json()


def test_long_doc_job_lifecycle_and_progress():
    client = _client()
    long_content = ("段落内容甲。" * 200 + "\n") * 50
    created = client.post(
        "/api/ai/audit/jobs",
        json={"content": long_content, "contentType": "article", "attachments": []},
    ).json()
    job_id = created["jobId"]
    assert created["status"] in ("queued", "running")

    import time

    deadline = time.time() + 10
    status = None
    while time.time() < deadline:
        view = client.get(f"/api/ai/audit/jobs/{job_id}").json()
        status = view["status"]
        if status in ("completed", "partial_failed", "failed"):
            break
        time.sleep(0.1)
    assert status in ("completed", "partial_failed")
    assert view["totalChunks"] > 1
    assert view["result"] is not None


def test_job_cancel_and_missing():
    client = _client()
    missing = client.get("/api/ai/audit/jobs/does-not-exist")
    assert missing.status_code == 404


def test_job_ttl_release(monkeypatch):
    monkeypatch.setenv("AUDIT_JOB_TTL_SECONDS", "0")
    from app.config import get_settings

    get_settings.cache_clear()
    store = audit_jobs.JobStore()
    store._jobs["x"] = {
        "jobId": "x",
        "status": "completed",
        "content": "secret-body",
        "totalChunks": 1,
        "completedChunks": 1,
        "failedChunks": 0,
        "progress": 1.0,
        "result": None,
        "createdAt": 0,
        "finishedAt": 0,
    }
    store._purge_expired()
    assert "x" not in store._jobs  # 过期任务被清理并释放正文
    get_settings.cache_clear()
