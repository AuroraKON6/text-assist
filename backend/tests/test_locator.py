from app.services.locator import locate_quote


def test_locate_simple():
    content = "今天天气很好，我们出去走走。"
    start, end = locate_quote(content, "出去走走")
    assert start == content.find("出去走走")
    assert content[start:end] == "出去走走"


def test_locate_not_found_returns_none():
    start, end = locate_quote("任意内容", "不存在的文本")
    assert start is None
    assert end is None


def test_locate_empty_quote_returns_none():
    assert locate_quote("任意内容", "") == (None, None)


def test_locate_occurrence_second():
    content = "数据很重要。另外，数据也需要核验。数据第三处。"
    quote = "数据"
    first, _ = locate_quote(content, quote, 1)
    second, end = locate_quote(content, quote, 2)
    third, _ = locate_quote(content, quote, 3)
    assert first == 0
    assert second == content.find(quote, first + 1)
    assert content[second:end] == quote
    assert third == content.find(quote, second + 1)


def test_locate_occurrence_beyond_available():
    start, end = locate_quote("只出现一次", "一次", occurrence=2)
    assert start is None
    assert end is None
