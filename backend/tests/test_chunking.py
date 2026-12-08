from app.services.chunker import chunk_text
from app.services.tokenizer import ConservativeTokenEstimator, estimate_tokens


def test_token_estimator_conservative_and_estimated():
    est = ConservativeTokenEstimator()
    assert est.precise is False
    # CJK-heavy text should not be underestimated vs char count/2
    text = "汉字" * 100
    assert estimate_tokens(text) >= 100


def test_paragraph_split_keeps_global_offsets():
    text = "第一段。" * 50 + "\n" + "第二段。" * 50
    chunks = chunk_text(text, 60, 0)
    assert len(chunks) > 1
    for chunk in chunks:
        assert text[chunk.start : chunk.end] == chunk.text


def test_sentence_split_not_mid_sentence():
    text = ("句子甲。" * 30) + ("句子乙。" * 30)
    chunks = chunk_text(text, 40, 0)
    # 每个分段边界应落在句末标点之后
    for chunk in chunks:
        if chunk.end < len(text):
            assert text[chunk.end - 1] in "。！？!?.;；"


def test_hard_split_overlong_single_sentence():
    text = "长" * 5000  # 无句子边界的超长句
    chunks = chunk_text(text, 100, 0)
    assert len(chunks) > 1
    joined = "".join(c.text for c in chunks)
    assert joined == text  # 覆盖完整且不丢字


def test_overlap_carries_context():
    text = "甲。" * 100 + "\n" + "乙。" * 100
    no_overlap = chunk_text(text, 50, 0)
    with_overlap = chunk_text(text, 50, 20)
    # 有重叠时分段起点会回退，产生交叠区间
    assert with_overlap[1].start < no_overlap[1].start


def test_no_mid_unicode_split():
    text = "" * 1000  # 非BMP字符（代理对）
    chunks = chunk_text(text, 50, 0)
    for chunk in chunks:
        # 每个分段不能以孤立代理结尾/开头
        assert not (0xD800 <= ord(chunk.text[-1]) <= 0xDBFF)
        assert not (0xDC00 <= ord(chunk.text[0]) <= 0xDFFF)
