from app import company
from app.models import Fact, Call, Judgment
from app.intent import decide
from app.extract import split
from app.workflow import analyze


def mention():
    return [
        Fact(
            field="company",
            source="客户",
            value="青松装饰",
            quote="我们叫青松装饰",
            turn=1,
        )
    ]


def row(name):
    return dict(
        name=name, aliases=["青松装饰"], source="测试", area="杭州", industry="装修"
    )


def test_invalid_id(monkeypatch):
    monkeypatch.setattr(
        company, "request_json", lambda *a: {"action": "SELECT", "index": 8}
    )
    flags = []
    d = company.resolve(
        mention(), {"area": "杭州"}, [row("青松甲"), row("青松乙")], False, flags, True
    )
    assert not d["selected"] and not d["suggested"] and "候选消歧失败" in flags


def test_retry(monkeypatch):
    results = iter([{"action": "RETRY", "index": 0}, {"action": "SELECT", "index": 0}])
    monkeypatch.setattr(company, "request_json", lambda *a: next(results))
    monkeypatch.setattr(company, "search", lambda q: [row("青松甲")])
    d = company.resolve(
        mention(), {"area": "杭州", "industry": "装修"}, [], True, [], True
    )
    assert (
        len(set(d["queries"])) == 2 and d["suggested"] == "青松甲" and not d["selected"]
    )


def test_refuse(monkeypatch):
    monkeypatch.setattr(company, "request_json", lambda *a: {"action": "ABSTAIN"})
    d = company.resolve(
        mention(), {"area": "杭州"}, [row("青松甲"), row("青松乙")], True, [], True
    )
    assert not d["queries"] and not d["selected"]


def test_seller_cannot_commit():
    d = decide(
        Judgment(level="high", reason="买", quotes=["下周购买"]),
        split("销售：下周购买？"),
        [],
    )
    assert d["level"] is None and d["proposed"] == "high"


def test_mixed_numbers():
    d = analyze(Call(text="0 有2到3位设计师需要用是吗？对对。"), [])
    assert d["lead"]["shejishi"] == "2-3"
    assert (
        analyze(Call(text="客户：设计师不好说，内部人员10个以内。"), [])["lead"][
            "shejishi"
        ]
        is None
    )
