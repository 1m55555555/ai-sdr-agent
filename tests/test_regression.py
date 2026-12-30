from app.models import Call
from app.workflow import analyze


def test_mixed_asr_denial():
    result = analyze(Call(text="120 有这个星河装饰有限公司，那就不是的嘛。"), [])
    assert result["company"]["excluded"] == ["星河装饰有限公司"]
    assert result["lead"]["intent_level"] is None


def test_similar_sound_only():
    rows = [
        dict(
            name="杭州青松装饰有限公司",
            area="杭州",
            aliases=["青松装饰"],
            industry="家装",
            source="独立测试",
        )
    ]
    result = analyze(Call(text="客户：我们叫轻松装饰，在杭州做家装。"), rows)
    assert result["company"]["candidates"]
    assert not result["company"]["selected"]


def test_sales_timing():
    result = analyze(Call(text="销售：下周就买？\n客户：这个还要和老板商量。"), [])
    assert result["intent"]["points"]["timing"] == 0


def test_segment_offsets():
    result = analyze(Call(text="120 有这个星河装饰有限公司，那就不是的嘛。"), [])
    assert result["evidence"]
    for f in result["evidence"]:
        assert f["segment_start_sec"] == 120
        assert result["turns"][0]["text"][f["char_start"] : f["char_end"]] == f["quote"]


def test_balance_failure(monkeypatch):
    import httpx
    from app import extract

    def reject(_):
        httpx.Response(
            402, request=httpx.Request("POST", "https://example.org")
        ).raise_for_status()

    monkeypatch.setattr(extract, "llm", reject)
    result = analyze(Call(text="客户：多少钱？", use_llm=True), [])
    assert result["mode"] == "rules"
    assert any("402" in s for s in result["review_reasons"])
