from app import speaker, extract
from app.models import Call
from app.workflow import analyze


def test_roles(monkeypatch):
    monkeypatch.setattr(speaker, "label", lambda _: {"1": "S", "2": "S", "3": "C"})
    raw = "24 您好，下周购买对吧？嗯。"
    turns = speaker.separate(extract.split(raw))
    assert [t.role for t in turns] == ["销售", "客户"]
    assert "".join(t.text for t in turns) == raw[3:]
    assert all(t.second == 24 for t in turns)


def test_partial(monkeypatch):
    monkeypatch.setattr(speaker, "label", lambda _: {"1": "S", "2": "C"})
    result = speaker.separate(extract.split("客户：我来问问。\n48 买了吗？回答。"))
    assert [t.role for t in result] == ["客户", "客户", "未知"]


def test_fallback(monkeypatch):
    def broken(_):
        raise ValueError()

    monkeypatch.setattr(speaker, "label", broken)
    monkeypatch.setattr(extract, "llm", lambda t: broken(t))
    assert (
        analyze(Call(text="你好", use_llm=True, separate_speakers=True), [])[
            "speaker_mode"
        ]
        == "fallback"
    )
    assert (
        analyze(Call(text="你好", use_llm=True, separate_speakers=False), [])[
            "speaker_mode"
        ]
        == "original"
    )
