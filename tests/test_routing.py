from app.intent import locate, service_route
from app.extract import split


def test_punctuation():
    t = split("客户：我想试试，怎么收费？")[0]
    r = locate("我想试试怎么收费", t)
    assert r["quote"] == t.text[r["char_start"] : r["char_end"]] == "我想试试，怎么收费"
    assert locate("我想买，怎么收费", t) is None


def test_role_guards():
    assert locate("你们怎么收费", split("嗯你们怎么收费啊")[0])
    assert not locate("下周考虑购买", split("您下周考虑购买对吧？")[0])
    assert not locate("这周开通", split("销售：这周开通")[0])
    assert not locate("嗯嗯", split("客户：嗯嗯")[0])


def test_routing():
    assert service_route(split("客户：突然停用了，我想换人。"), False, [])
    assert not service_route(
        split("客户：账号到期，帮我恢复。另外我们决定增购三个账号。"), True, []
    )
    assert not service_route(split("客户：个人买就可以吧。"), True, [])
    assert service_route(
        split("销售：您要续费吗？\n客户：账号停用了，先帮我恢复。"), True, []
    )


def test_upgrade_question_is_not_a_purchase():
    assert service_route(
        split("客户：账号到期了，我是不是需要升级，我不知道。"), True, []
    )
    assert service_route(split("客户：账号停用了，我不打算续费，先恢复。"), True, [])


def test_partial_fact_error(monkeypatch):
    from app import extract
    from app.models import Call
    from app.workflow import analyze

    monkeypatch.setattr(
        extract,
        "request_json",
        lambda *a: dict(
            facts=[{"field": "invalid"}],
            judgment=dict(
                level="medium", reason="比较报价", quotes=["我们想先看看报价"]
            ),
        ),
    )
    d = analyze(Call(text="客户：我们想先看看报价", use_llm=True), [])
    assert d["mode"] == "llm" and d["lead"]["intent_level"] == "medium"
    assert "已剔除格式异常的事实" in d["review_reasons"]


def test_mixed_reply_recovery():
    from app.intent import recover_reply

    q = "开通我们自己的账号，比较方便是吧？"
    t = split("需要独立管理吗？对对，就是" + q)[0]
    hit = recover_reply(q, t)
    assert hit and t.text[hit["char_start"] : hit["char_end"]] == "开通我们自己的账号"
    assert not recover_reply(q, split("销售：" + q)[0])
    assert not recover_reply(q, split("那你是想" + q)[0])
    assert not recover_reply(q, split("这样吗？对，我不想" + q)[0])
