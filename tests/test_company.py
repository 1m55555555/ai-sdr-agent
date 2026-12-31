from app import company
from app.company import resolve, scan_brands
from app.extract import split
from app.models import Call, Fact
from app.workflow import analyze


def test_brand_dictionary_restores_full_name():
    d = analyze(
        Call(text="销售：您好。\n客户：我们这边是杭州做全屋定制的，叫木里木外，设计部15人。"),
        [],
    )
    assert d["company"]["selected"] == "上海木里实业发展有限公司"
    assert d["lead"]["company_name"] == "上海木里实业发展有限公司"


def test_brand_alias_uses_longest_span():
    facts = scan_brands(split("客户：我们是欧派全屋定制，想做效果图。"))
    assert [f.value for f in facts] == ["欧派全屋定制"]


def test_unlabeled_full_name_confirmed_same_turn():
    d = analyze(
        Call(
            text="120 有这个梧州市智能整装建筑装饰工程有限公司是吧？对，好的。"
        ),
        [],
    )
    assert d["company"]["selected"] == "梧州市智能整装建筑装饰工程有限公司"


def test_short_name_fills_when_no_full_name_source():
    d = analyze(
        Call(text="客户：我们叫国义装饰，在大连做装修，设计部5个人。"),
        [],
    )
    assert d["company"]["selected"] is None
    assert d["company"]["short_name"] == "国义装饰"
    assert d["lead"]["company_name"] == "国义装饰"
    assert any("口述名称" in x for x in d["review_reasons"])


def test_readout_with_interruption_and_affirmation():
    d = analyze(
        Call(text="销售：您自己填了一个叫我看一下，青松装饰，这是您登记的吗？\n客户：对对对对。"),
        [],
    )
    assert d["lead"]["company_name"] == "青松装饰"
    assert d["company"]["selected"] is None


def test_readout_next_turn_repeated_name():
    d = analyze(
        Call(text="销售：那您的公司名称麻烦说一下。\n客户：青松家居呃，青松家居哦。"),
        [],
    )
    assert d["lead"]["company_name"] == "青松家居"


def test_expanded_dictionary_alias_restores_full_name():
    d = analyze(Call(text="客户：我们叫生活家地板，做地板生意，设计部5个人。"), [])
    assert d["company"]["selected"] == "巴洛克木业（中山）有限公司"
    assert d["lead"]["company_name"] == "巴洛克木业（中山）有限公司"


def test_repeated_affirmation_confirms_company():
    assert company.same_turn_affirmed("就是这个青松装饰吗？对对对对，好的", "青松装饰")
    assert not company.same_turn_affirmed("青松装饰吗？不是，早就注销了", "青松装饰")


def test_denial_not_selected():
    d = analyze(Call(text="销售：是欧派全屋定制吗？\n客户：不是，我们不是欧派。"), [])
    assert d["company"]["selected"] is None


def test_homophone_brand_variants_restore_full_name():
    cases = {
        "木礼木外": "上海木里实业发展有限公司",
        "欧牌": "欧派家居集团股份有限公司",
        "索非亚": "索菲亚家居股份有限公司",
        "三颗树": "三棵树涂料股份有限公司",
        "生活加": "巴洛克木业（中山）有限公司",
    }
    for variant, full in cases.items():
        d = analyze(
            Call(text=f"客户：我们这边是{variant}，做全屋定制，设计部5个人。"),
            [],
        )
        assert d["company"]["selected"] == full, (variant, d["company"]["selected"])
        assert d["lead"]["company_name"] == full


def test_vendor_mishearing_not_brand_guojia():
    facts = scan_brands(split("客户：我们是顾家乐，想了解一下企业版。"))
    assert not any(f.value == "顾家" for f in facts)


def test_vendor_name_not_used_as_customer_company():
    facts = [
        Fact(
            field="company",
            source="客户",
            value="杭州顾家乐",
            quote="我们是杭州顾家乐",
            turn=1,
        )
    ]
    flags = []
    d = resolve(
        facts, {}, [], False, flags, semantic=False, turns=split("客户：我们是杭州顾家乐")
    )
    assert d["selected"] is None
    assert d["short_name"] is None
    assert "缺少企业名称" in flags


def test_llm_cold_candidates_are_suggestions_only(monkeypatch):
    monkeypatch.setattr(
        company,
        "request_json",
        lambda *a: {
            "candidates": [{"name": "杭州青松家居有限公司", "reason": "测试"}]
        },
    )
    facts = [
        Fact(
            field="company",
            source="客户",
            value="青松家居",
            quote="我们叫青松家居",
            turn=1,
        )
    ]
    flags = []
    d = resolve(facts, {}, [], False, flags, semantic=True, turns=split("客户：我们叫青松家居"))
    assert d["selected"] is None
    assert d["suggested"] == "杭州青松家居有限公司"
    assert d["candidates"][0]["origin"] == "llm"
    assert "模型候选待核验" in flags
