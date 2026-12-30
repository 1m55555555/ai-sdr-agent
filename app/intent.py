"""语义判级和证据校验。分数仅用于离线降级。"""

import re

MASK = re.compile(r"示例|甲地|乙地|某市|某姓|某人|已隐去|脱敏|未提供|未知|^某$")


def validate_fields(basic, turns, flags):
    text = " ".join(t.text for t in turns if t.role != "销售")
    for key in ("area", "contact_name", "contact_title", "phone", "industry"):
        if key in basic and MASK.search(basic[key]):
            del basic[key]
            flags.append("剔除脱敏占位")
    name = basic.get("contact_name")
    if name and not any(
        name in t.text
        and (
            t.role == "客户"
            or re.search(r"(我姓|我叫|叫我|贵姓.{0,6})" + re.escape(name), t.text)
        )
        for t in turns
    ):
        del basic["contact_name"]
        flags.append("联系人身份未确认")
    if "phone" in basic and not re.fullmatch(r"1[3-9]\d{9}", basic["phone"]):
        basic.pop("phone")
        flags.append("号码不完整")
    # 仅接受人数和设计师在同一局部短语出现，保留区间。
    n = r"[零一二三四五六七八九十百两\d]+(?:[到至~-][零一二三四五六七八九十百两\d]+)?"
    for key, unit, entity in [
        ("shejishi", "位个人名", "设计师|设计部"),
        ("mendian", "家", "门店|店"),
    ]:
        matches = []
        for m in re.finditer(
            rf"({n})[{unit}](?:{entity})|(?:{entity})(?:的话|也就|就|大概|有|共|约|这|是|现在|一共|\s){{0,6}}({n})[{unit}]",
            text,
        ):
            if re.search(
                "计划|以后|未来|打算|要开|明年",
                text[max(0, m.start() - 10) : m.start()],
            ):
                continue
            if re.match(r"[^。？]{0,8}？(?!对|是|嗯)", text[m.end() :]):
                continue
            v = (m[1] or m[2]).replace("到", "-").replace("至", "-")
            matches.append("1" if v == "一" else v)
        if len(set(matches)) == 1:
            basic[key] = matches[0]
        elif key in basic or matches:
            basic.pop(key, None)
            flags.append(key + " 数量证据不足或冲突")


def locate(q, t):
    """只容忍空白与标点差异，返回映射回原文的半开区间。"""
    if t.role == "销售" or MASK.search(q) or "隐去" in q:
        return None
    clean = re.sub(r"[^\w]", "", q)
    if not clean or re.fullmatch(r"[对嗯好行是的啊可以哦吧]+", clean):
        return None
    start = t.text.find(q)
    end = start + len(q)
    if start < 0:
        if len(clean) < 4:
            return None
        offsets = [m.start() for m in re.finditer(r"\w", t.text)]
        flat = "".join(t.text[i] for i in offsets)
        n = flat.find(clean)
        if n < 0 or flat.count(clean) > 1:
            return None
        start, end = offsets[n], offsets[n + len(clean) - 1] + 1
    quote = t.text[start:end]
    if t.role == "未知":
        nearby = t.text[max(0, start - 15) : end + 12]
        if re.search(
            r"您|对吧|是吧|是吗|我让商务|我让他|安排我们同事|你这边|他那边|我们官网|我们业务",
            quote,
        ):
            return None
        if re.search("购买|开通|考虑|合适|要用", quote) and re.search(
            "对吧|是吧|您|你这边", nearby
        ):
            return None
    return dict(
        quote=quote,
        turn=t.id,
        char_start=start,
        char_end=end,
        segment_start_sec=t.second,
    )


def service_route(turns, suggested, flags):
    """服务紧迫性与采购推进分开；有并行需求则保留采购判断。"""
    body = " ".join(t.text for t in turns if t.role != "销售")
    buy = re.search(
        r"(?:我(?:们)?|公司)(?:这边|现在|已经|另外|还|也|近期|下周|今天){0,2}(?:决定|确定|还要|要|准备|打算)(?:再|另外)?(?:续费|增购|加购|买|采购|升级|签约)|(?<!不)(?<!不要)给我发合同|(?<!不)(?<!不要)给我续费",
        body,
    )
    incident = re.search(
        r"停用|停机|到期|打不开|无法使用|停[停]?在|登不上|账号被锁", body
    )
    remedy = re.search(
        r"换人|换个对接|更换.{0,4}(?:销售|对接|人员)|投诉|换绑|恢复|找回|解封|历史方案",
        body,
    )
    if buy and (suggested or incident or remedy):
        flags.append("存量服务与采购并存，核对独立购买诉求")
        return False
    if suggested and not re.search(
        "账号|账户|授权|售后|故障|到期|续费|投诉|换绑|停用|换人|权限|客服", body
    ):
        flags.append("缺少售后事实")
        return False
    return suggested or bool(incident and remedy)


def recover_reply(q, t):
    """混合转写中，仅恢复问答边界后、有独立行动内容的陈述子句。"""
    if t.role != "未知" or not q or t.text.count(q) != 1:
        return None
    start = t.text.index(q)
    before = t.text[max(0, start - 24) : start]
    if not re.search(
        r"[？?][^，。！？?]{0,4}[，, ]*(?:对对|是的|没错|对)[，, ]*(?:就是|我们要|我要)?$",
        before,
    ):
        return None
    clause, sep, tail = q.partition("，")
    if not sep or not re.search(r"(?:是吧|对吧|是吗)[？?]?$", tail):
        return None
    if not re.match(
        r"^(?:我(?:们)?(?:想|要|准备|打算|决定))?(?:买|采购|开通|升级|增购|续费)",
        clause,
    ):
        return None
    if (
        len(clause) < 6
        or re.search(r"你|您|不|没|吗|吧|[？?]|如果|假如", clause)
        or t.text.count(clause) != 1
    ):
        return None
    # 已验证问答边界，前一问的语气词不参与本子句判断。
    if MASK.search(clause) or "隐去" in clause:
        return None
    return dict(
        quote=clause,
        turn=t.id,
        char_start=start,
        char_end=start + len(clause),
        segment_start_sec=t.second,
        recovered=True,
    )


def decide(j, turns, flags):
    refs = []
    for q in dict.fromkeys(j.quotes):
        hits = [hit for t in turns if (hit := locate(q, t))]
        if not hits:
            hits = [hit for t in turns if (hit := recover_reply(q, t))]
            if len(hits) == 1:
                flags.append("从混合引文恢复陈述，需核对发言人")
        if len(hits) == 1:
            refs.append(hits[0])
    level = j.level if j.level in ("high", "medium", "low") else None
    if len(refs) != len(j.quotes) or any(r.get("recovered") for r in refs):
        flags.append("意向引用缺失或疑似销售话术")
    if not refs and level:
        flags.append("缺少客户意向证据")
        level = None
    if level == "high" and any(
        re.search("不买|不考虑|只用免费|拒绝购买", t.text)
        for t in turns
        if t.role != "销售"
    ):
        flags.append("高意向与拒绝信号冲突")
    reason = j.reason
    if refs and (len(refs) != len(j.quotes) or any(r.get("recovered") for r in refs)):
        reason = (
            "原文可定位片段："
            + "；".join(r["quote"] for r in refs)
            + "。发言归属或意向依据需复核。"
        )
    return dict(
        model_reason=j.reason,
        method="semantic",
        proposed=j.level,
        level=level,
        quotes=refs,
        reason=reason if level or j.level == "service" else "证据不足，待人工判定",
    )
