import pytest

from app.llm.base import LLMOutputError
from app.llm.json_utils import extract_json, parse_llm_json


def test_extract_plain_json():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_with_code_fence():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_extract_json_with_surrounding_prose():
    assert extract_json('好的，结果如下：{"a": 1}，请参考。') == {"a": 1}


async def test_parse_valid_json_no_repair():
    calls = []

    async def repair(raw):
        calls.append(raw)
        return "{}"

    result = await parse_llm_json('{"ok": true}', repair)
    assert result == {"ok": True}
    assert calls == []


async def test_parse_invalid_json_triggers_repair():
    async def repair(raw):
        assert "坏" in raw
        return '{"fixed": true}'

    result = await parse_llm_json('{"坏掉的JSON', repair)
    assert result == {"fixed": True}


async def test_parse_invalid_json_repair_still_bad_raises():
    async def repair(raw):
        return "还是不是JSON"

    with pytest.raises(LLMOutputError):
        await parse_llm_json("完全不是JSON", repair)
