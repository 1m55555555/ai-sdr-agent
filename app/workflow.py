import re

import httpx

from . import extract, speaker
from .company import resolve, scan_brands
from .models import Lead
from .intent import decide, validate_fields, service_route

LABELS = dict(
    need="需求",
    timing="时间",
    action="主动行为",
    payment="付费",
    authority="决策",
    fit="匹配",
)
BASIC = {
    "industry",
    "area",
    "contact_name",
    "contact_title",
    "phone",
    "demand_summary",
    "mendian",
    "shejishi",
}


def validate(facts, turns, flags):
    accepted = []
    for f in facts:
        t = turns[f.turn - 1] if 1 <= f.turn <= len(turns) else None
        if (
            not t
            or f.quote not in t.text
            or (
                f.field in (BASIC - {"demand_summary"}) | {"company"}
                and f.value not in f.quote
            )
        ):
            flags.append("存在无原文支持的字段")
            continue
        if (
            t.role != "未知"
            and f.source != t.role
            and not (t.role == "客户" and f.source == "附和")
        ):
            flags.append("证据角色冲突")
            continue
        if f.field in extract.CARD and f.value not in extract.CARD[f.field]:
            flags.append("未知评分档位")
            continue
        if f.field == "negative" and f.value not in extract.PENALTY:
            flags.append("未知负向档位")
            continue
        if f.source == "客户" and re.fullmatch(
            r"[对嗯啊好行的可以是，。！\s]+", f.quote
        ):
            f = f.model_copy(update={"source": "附和"})
        accepted.append(f)
    return accepted


def score(facts, flags):
    points = dict.fromkeys(LABELS, 0)
    supporting = {}
    negative = {}
    for f in facts:
        if f.source not in ("客户", "附和"):
            continue
        if f.field == "negative" and f.source == "客户":
            negative[f.value] = extract.PENALTY[f.value]
        if f.field not in points:
            continue
        weight = 0.4 if f.source == "附和" else 1
        value = round(weight * extract.CARD[f.field][f.value], 1)
        if value > points[f.field]:
            points[f.field] = value
            supporting[f.field] = f
    total = max(0, round(sum(points.values()) - sum(negative.values()), 1))
    level = (
        "high"
        if total >= 70
        and points["need"] >= 15
        and (points["action"] >= 12 or points["timing"] >= 15)
        else "medium"
        if total >= 35
        else "low"
    )
    if {"拒绝", "不匹配"} & negative.keys():
        level = "low"
    if negative and total >= 60:
        flags.append("购买信号冲突")
    if min(abs(total - 35), abs(total - 70)) <= 3:
        flags.append("接近分级边界")
    if not supporting and not negative:
        flags.append("缺少客户意向证据")
    reasons = [f"{LABELS[k]}·{f.value}（U{f.turn}）" for k, f in supporting.items()]
    reasons.extend(negative)
    return dict(
        points=points,
        penalties=negative,
        total=total,
        level=level,
        reason="，".join(reasons) or "缺少可靠客户表达，待人工判断",
    )


def analyze(call, local):
    flags = []
    turns = extract.split(call.text)
    judgment = None
    mode = "rules"
    if not turns or len(turns) > 600:
        raise ValueError("对话需包含 1 到 600 段")
    split_mode = "original"
    if call.use_llm and call.separate_speakers and any(t.role == "未知" for t in turns):
        try:
            turns = speaker.separate(turns)
            split_mode = "inferred"
            flags.append("说话人由文本推断，需核对")
        except (ValueError, KeyError, IndexError, TypeError, httpx.HTTPError):
            split_mode = "fallback"
            flags.append("角色分离失败，保留原分段")
    if any(t.role == "未知" for t in turns):
        flags.append("存在未标注说话人的片段")
    if call.use_llm:
        try:
            result = extract.llm(turns)
            if getattr(result, "_dropped", 0):
                flags.append("已剔除格式异常的事实")
            raw = result.facts
            judgment = result.judgment
            mode = "llm"
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            msg = "模型账户余额不足" if code == 402 else "模型请求失败"
            flags.append(f"{msg}（HTTP {code}），已降级")
            raw = extract.rules(turns)
        except (KeyError, ValueError, TypeError, IndexError, httpx.HTTPError):
            flags.append("模型未配置或返回异常，已降级")
            raw = extract.rules(turns)
    else:
        raw = extract.rules(turns)
    if mode == "rules":
        flags.append("规则初筛需复核")
    facts = validate(raw, turns, flags)
    if mode == "llm":
        # 合并明确的原文事实，防止小模型漏掉主体否认、主动拒绝等强信号。
        known = {(f.field, f.value, f.turn) for f in facts}
        for f in validate(extract.rules(turns), turns, flags):
            if (f.field, f.value, f.turn) not in known:
                facts.append(f)
    known = {(f.field, f.value, f.turn) for f in facts}
    for f in scan_brands(turns):
        if (f.field, f.value, f.turn) not in known:
            known.add((f.field, f.value, f.turn))
            facts.append(f)
    if not any(t.role == "客户" for t in turns) and not any(
        f.source == "客户" for f in facts
    ):
        flags.append("缺少可归属的客户表述")
    basic = {}
    for f in facts:
        if f.field in BASIC and f.source == "客户":
            if (
                f.field in basic
                and basic[f.field] != f.value
                and f.field != "demand_summary"
            ):
                flags.append(f.field + " 存在多值")
            basic.setdefault(f.field, f.value)
    validate_fields(basic, turns, flags)
    if call.phone:
        basic.setdefault("phone", call.phone)
    route = [f.value for f in facts if f.field == "route" and f.source == "客户"]
    company = resolve(
        facts,
        basic,
        local,
        call.use_web,
        flags,
        semantic=judgment is not None,
        turns=turns,
    )
    if judgment:
        intent = decide(judgment, turns, flags)
        service = judgment.level == "service" or (
            "售后" in route and not set(route) & {"新购", "升级"}
        )

        strength = min(1, len(intent["quotes"]) / 2)
    else:
        intent = score(facts, flags)
        intent["method"] = "rules"
        service = "售后" in route and not set(route) & {"新购", "升级"}
        strength = min(1, sum(v > 0 for v in intent["points"].values()) / 4)
        if "缺少客户意向证据" in flags or not any(f.source == "客户" for f in facts):
            intent.update(level=None, reason="证据不足，待人工判定")
    service = service_route(turns, service, flags)
    route = [r for r in route if r != "售后"]
    if service:
        route.append("售后")
        flags.append("存量服务需分流")
        intent.update(level=None, reason="优先处理存量服务")
    unknown = intent["level"] is None
    certainty = round(
        0.45 * bool(company["selected"])
        + 0.35 * (not unknown) * strength
        + 0.2 * min(1, len(basic) / 4),
        2,
    )
    if mode == "rules" or unknown or flags:
        certainty = min(certainty, 0.69)
    if certainty < 0.8:
        flags.append("综合置信度偏低")
    action = {
        "high": "优先联系并安排试用演示",
        "medium": "发送方案，确认预算和决策人",
        "low": "按需提供资料，避免重复打扰",
        None: "回听原文并补充信息",
    }
    draft = dict(
        **basic,
        call_time=call.call_time,
        company_name=company["selected"] or company.get("short_name"),
        intent_level=intent["level"],
        intent_reason=intent["reason"],
        next_action="转账号服务团队" if service else action[intent["level"]],
        confidence_score=certainty,
        need_human_review=bool(flags),
    )
    draft = {k: draft.get(k) for k in Lead.model_fields}
    if not unknown:
        Lead.model_validate(draft)
    return dict(
        lead=draft,
        mode=mode,
        speaker_mode=split_mode,
        review_reasons=list(dict.fromkeys(flags)),
        routes=route,
        company=company,
        intent=intent,
        turns=[t.model_dump() for t in turns],
        evidence=[
            dict(
                **f.model_dump(),
                segment_start_sec=turns[f.turn - 1].second,
                char_start=turns[f.turn - 1].text.index(f.quote),
                char_end=turns[f.turn - 1].text.index(f.quote) + len(f.quote),
            )
            for f in facts
        ],
    )
