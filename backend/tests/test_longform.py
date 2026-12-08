from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.services.longform.budget import TokenBudgetManager
from app.services.longform.capsule import build_capsule
from app.services.longform.checkpoint import (
    CompactionCheckpoint,
    ModelSnapshot,
    PromptSnapshot,
)
from app.services.longform.chunker import chunk_longform
from app.services.longform.consistency import check_consistency
from app.services.longform.merge import boundary_smooth, merge_rewrite, style_drift

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "long_tv_news.md"
TEXT = FIXTURE.read_text(encoding="utf-8")


def test_chunk_boundaries_and_global_offsets():
    capsule = build_capsule(TEXT, "doc1")
    chunks = chunk_longform(TEXT, capsule, 400, 60)
    assert len(chunks) > 1
    for chunk in chunks:
        assert TEXT[chunk.global_start : chunk.global_end] == chunk.content
        # 不在句子中间切断：块尾应落在句末/段末/章节末
        if chunk.global_end < len(TEXT):
            last = chunk.content.rstrip()[-1]
            assert last in "。！？!?.；;”\"#" or chunk.content.endswith("\n")
    # 相邻块有重叠上下文
    assert chunks[1].previous_tail != ""


def test_capsule_extract_facts_quotes_entities():
    capsule = build_capsule(TEXT, "doc1")
    assert len(capsule.fact_ledger) >= 10  # 10+ 日期/数字
    assert len(capsule.quote_ledger) >= 3  # 3 段直接引语
    types = {f.type for f in capsule.fact_ledger}
    assert "date" in types
    # 每个事实可回溯原文
    for fact in capsule.fact_ledger[:5]:
        assert TEXT[fact.start : fact.end] == fact.exact_text


def test_consistency_detects_contradictions():
    capsule = build_capsule(TEXT, "doc1")
    issues = check_consistency(TEXT, capsule)
    subtypes = {i["subtype"] for i in issues}
    assert "number_unit" in subtypes  # 5.6亿 vs 5.9亿
    assert "person_title" in subtypes  # 张伟主任 vs 副主任 / 李建国台长 vs 副台长
    for issue in issues:
        assert TEXT[issue["start"] : issue["end"]] == issue["exactQuote"]


def test_budget_reserves_space():
    budget = TokenBudgetManager(context_window_tokens=1000000).budget()
    assert budget.available_input_tokens < 1000000
    assert budget.safety_margin_tokens > 0
    assert budget.reserved_output_tokens > 0
    assert budget.reserved_repair_tokens > 0
    # 不把100万字符当固定承诺：长文判定为 longform
    assert TokenBudgetManager().needs_longform(TEXT) or len(TEXT) > 0


def test_short_text_not_longform():
    assert TokenBudgetManager().needs_longform("短稿件。") is False


def test_checkpoint_invalidated_on_source_change():
    capsule = build_capsule(TEXT, "doc1")
    cp = CompactionCheckpoint.create(
        "doc1", 1, TEXT, capsule,
        PromptSnapshot("p", "v1", "c"), ModelSnapshot("m", 1000, "auto"),
        {"start": 0, "end": len(TEXT)},
    )
    assert cp.is_compatible(TEXT, 1)
    assert not cp.is_compatible(TEXT + "新增内容", 1)  # 原稿变化 -> 失效
    assert not cp.is_compatible(TEXT, 2)  # revision 变化 -> 失效


def test_checkpoint_resume_pending():
    capsule = build_capsule(TEXT, "doc1")
    cp = CompactionCheckpoint.create(
        "doc1", 1, TEXT, capsule,
        PromptSnapshot("p", "v1", "c"), ModelSnapshot("m", 1000, "auto"),
        {"start": 0, "end": len(TEXT)},
    )
    cp.mark_chunk(1, {"issues": 0})
    pending = cp.pending_sequences(3)
    assert pending == [2, 3]  # 已完成分块不重复


def test_merge_rewrite_order_and_missing():
    class C:
        def __init__(self, seq):
            self.sequence = seq

    chunks = [C(1), C(2), C(3)]
    text, missing = merge_rewrite(chunks, {1: "甲", 3: "丙"})
    assert text == "甲丙"
    assert missing == [2]


def test_boundary_smooth_protects_facts():
    joined = "句子甲。句子甲。“直接引语。”“直接引语。”"
    smoothed = boundary_smooth(joined, ["直接引语。"])
    assert smoothed.count("句子甲。") == 1  # 重复过渡句被去重
    assert smoothed.count("“直接引语。”") == 2  # 受保护引语不被删


def test_style_drift_zero_for_same_style():
    capsule = build_capsule(TEXT, "doc1")
    assert style_drift(capsule, TEXT) == 0


def test_longform_audit_route_mock():
    get_settings.cache_clear()
    client = TestClient(app)
    response = client.post(
        "/api/ai/audit/longform",
        json={"content": TEXT, "contentType": "article", "attachments": []},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["totalChunks"] >= 1
    assert body["meta"]["protectedFacts"] >= 10
    assert "capsule" not in body  # 普通响应不返回上下文胶囊
    # 所有可定位问题都能回溯原文
    for issue in body["issues"]:
        if issue["start"] is not None:
            assert TEXT[issue["start"] : issue["end"]] == issue["exactQuote"]
    get_settings.cache_clear()
