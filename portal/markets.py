"""Evidence-first annual market estimates. Pure local functions, with no document text in output."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata


# These source-specific figures are context, never defaults for project sales.
_DESAL = 2_170_275
_PHONES = 1_270_000_000
_SEPARATORS = 21_000_000_000
_DUAL = ("太仓市水利局 · 2019",
         "太仓第二水厂30万立方米/日中仅5万为超滤加纳滤。单厂处理量不能外推全国膜面积。",
         "https://www.taicang.gov.cn/taicang/cxjshglzdsx/201907/9719f021808d476fa4e46aa6f55a7b53.shtml")
_REFERENCE = {
    "water": ("自然资源部 · 2025年全国海水利用报告",
              f"我国海水淡化反渗透规模{_DESAL:,}吨/日。仅适用海淡反渗透存量情景。",
              "https://www.hunan.gov.cn/zqt/zcsd/202606/33996565/files/61f63f1d568748118bf663fc38c21133.pdf"),
    "nf": _DUAL, "uf": _DUAL,
    "hydrogen": ("国家能源局 · 2026年3月底",
                 "国内可再生能源制氢投运超25万吨/年，在建超90万吨/年。技术路线和单位膜耗未拆分。",
                 "https://www.nea.gov.cn/20260427/bae47bef4f4141b2a98b0ddc68d8dcb7/c.html"),
    "battery": ("工信部 · 2024年锂电行业运行情况",
                "全国锂电隔膜产量约210亿平方米。全年产量与内需、细分产品销量口径不同。",
                "https://www.miit.gov.cn/gxsj/tjfx/dzxx/art/2025/art_f59c26cfa29d41e299f875c46f66aaff.html"),
    "electronics": ("工信部 · 2025年电子信息制造业",
                    "国内智能手机产量12.7亿台。显示用膜测算还需每台耗膜及适配机型。",
                    "https://wap.miit.gov.cn/jgsj/yxj/xxfb/art/2026/art_155f72cef6af47b5ac162968006b2655.html"),
    "packaging": ("郑州市生态环境局登封分局 · 2025年拟审批公示",
                  "单个塑料包装膜项目拟年产3000吨。规划产能不代表全国需求，吨和面积需另核克重。",
                  "https://public.dengfeng.gov.cn/D250302X/9333565.jhtml"),
    "acoustic": ("工信部 · 2025年电子信息制造业",
                 "国内智能手机产量12.7亿台。声学膜需核对每机件数和适配率。",
                 "https://wap.miit.gov.cn/jgsj/yxj/xxfb/art/2026/art_155f72cef6af47b5ac162968006b2655.html"),
    "gas": ("中科院大连化物所 · 2021",
            "气体分离研究使用约2 nm厚的纳米片。技术样本未给出商业装机量或年度需求。",
            "https://dicp.cas.cn/xwdt/ttxw/202107/t20210729_6149522.html"),
}

# Match positive quantities adjacent to explicit labels only. An annual marker
# is required even for an amount called TAM, which may be a multi-year figure.
_FIELDS = {
    "price": ("单价", r"(?:产品|销售|出厂|平均|目标|含税|不含税|膜材)?(?:单价|售价|均价)|ASP\b|每(?:平方米|平米|m2|公斤|kg|吨|片|支|件|套|卷)(?:价格|售价|单价)?"),
    "per": ("单户年采购", r"(?:单个?客户|单家|每(?:个|家|户)(?:客户|企业|水厂|工厂)?|每(?:客户|企业|水厂|工厂)|户均|单户|单厂|厂均|客户平均)(?:每年|年均|年度|年)(?:采购|购买|需求|消耗|用膜|用)(?:用量|量|金额|额)?"),
    "customers": ("潜在客户数", r"(?:潜在客户|潜在企业|目标市场客户|目标客户总数|全市场客户|客户总数)(?:总数|数量|数|共)?"),
    "reach": ("可达客户数", r"(?:可(?:触达|达|服务|覆盖|进入)|已覆盖)(?:的)?(?:客户|企业|水厂|工厂)(?!年|每年|采购|需求)(?:总数|数量|数|共)?"),
    "service": ("可服务年需求", r"(?:可(?:服务|覆盖|达|触达)(?:细分)?(?:客户|市场)?(?:每年|年度|年均|年)?(?:需求|采购|市场规模|规模|用膜|用量)(?:量|额)?|可服务市场|(?<![a-z])SAM(?![a-z]))"),
    "target": ("年可获取量", r"(?:可(?:获取|获得|赢得)(?:市场)?(?:年度|年)?(?:销量|销售额|需求量|市场规模|市场)|(?<![a-z])SOM(?![a-z]))"),
    "coverage": ("可服务比例", r"(?:可(?:服务|覆盖|触达|达)(?:客户|市场)?(?:比例|份额|占比|率)|渠道覆盖率|市场覆盖率|可服务市场占比)"),
    "share": ("可获份额", r"(?:预计|预期|计划|目标|可)?(?:可获(?:取|得)?|获得|拿下|赢得|可争取|可实现|可拿下|可得)?(?:的)?(?:市场份额|份额|市占率|市场占有率|市场渗透率|(?:预计|目标|计划)渗透率|可获得比例|可获比例)"),
    "capacity": ("可交付年上限", r"(?:(?:项目|本厂|我司|公司|有效|实际|最大|设计|规划)?(?:可交付|可售|有效|设计|实际|规划)?(?:年均|年度|年)?(?:可交付量|交付上限|可交付产能|产能上限|产能|供货能力|可供货量|可供量|有效产能)|年产)"),
    "total": ("市场年需求", r"(?:市场|国内|全国|行业|细分市场|目标市场|潜在市场|总体市场|总计|全市场|合计)?(?:每年|全年|年度|年均|年)?(?:总)?(?:需求(?:量|额|规模)?|市场规模|市场容量|用膜量|采购总量|消费量)|(?<![a-z])TAM(?![a-z])"),
    "device": ("单机用膜", r"(?:每台(?:手机)?|每部(?:手机)?|单机)(?:用膜面积|膜耗量|用膜量|用膜|耗膜|用量)(?:为)?"),
    "flux": ("设计产水通量", r"(?:设计|运行|实际)(?:净|平均)?(?:产水|膜|产水膜)通量"),
    "life": ("膜更换周期", r"(?:换膜周期|(?:膜(?:组件|元件)?)?更换周期|膜(?:使用)?寿命)"),
}

_LABEL = re.compile("|".join(f"(?P<{k}>{v[1]})" for k, v in _FIELDS.items()), re.I)
_SCALE = {"": 1, "千": 1000, "万": 10_000, "十万": 100_000, "百万": 1_000_000,
          "千万": 10_000_000, "亿": 100_000_000, "万亿": 10**12}
_NUMBER = r"(?P<n>(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,15})(?:\.[0-9]{1,8})?)"
_AMOUNT = re.compile(_NUMBER + r"\s*(?P<scale>万亿|千万|百万|十万|亿|万|千(?!克))?\s*")
_UNITS = r"(?:平方米|平米|m\^?2|公斤|千克|kg|吨|支|件|片|套|卷|张|个|块|米|组)"
_PHYSICAL = re.compile(_UNITS, re.I)
_PRICE = re.compile(r"(?:人民币)?元\s*(?:[/每]|一)\s*(" + _UNITS + ")", re.I)
_PRE = re.compile(r"^\s*(?:(?:预计|约为|约|为|是|可达|达到|共计|合计|合|有|共|人民币|每年度|每年|全年|[=:￥¥])\s*){0,5}")
_YEAR = re.compile(r"^(?:/年|/a(?![a-z])|每年|一年)", re.I)
_BAD_TAIL = re.compile(r"^(?:[/~±—–%-]|至[0-9]|或[0-9]|到[0-9]|以上|以下|起步|左右至|每(?:月|日|季度|天|小时)|美元|至约|[0-9])")
_WORLD = re.compile(r"全球|世界|境外|海外|国外|国际市场|北美|欧美|欧洲|美国|日本|东南亚|global|worldwide|竞品|竞争对手|同行|对标|友商|竞对|样例|假设", re.I)
_LOCAL = re.compile(r"国内|全国|中国(?:大陆)?|本项目|我司|本公司|本产品|本厂|本团队")
_BOUND = re.compile(r"(?:超过|不低于|至少|大于|仅有|少于|至多|小于|不足|高于|低于|未达到|不超过|多于|上限为|[<>≤≥])\s*$")
_UNAVAILABLE = re.compile(r"^(?:[<>≤≥负-]|不低于|超过|至少|大于|小于|约在|少于|至多|不足|高于|低于|不超过|待定)")
_VALID_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}$")
_HAN_SPACE = re.compile(r"(?<=[\u4e00-\u9fff])[\t ]+(?=[\u4e00-\u9fff])")
_LIMIT = Decimal(10**15)
_ONE = Decimal(1)


@dataclass(frozen=True)
class _Fact:
    number: Decimal
    unit: str
    id: str
    page: int


def _unit(token):
    token = token.lower()
    if token in ("平方米", "平米", "m2", "m^2"):
        return "平方米", 1
    if token in ("吨", "公斤", "千克", "kg"):
        return "千克", 1000 if token == "吨" else 1
    return token, 1


def _parse(key, label, tail):
    """Return a normalized magnitude and dimension, or None for an unsafe match."""
    annual_prefix = "年" in _PRE.match(tail)[0]
    tail = _PRE.sub("", tail, count=1)
    table = re.match(r"^\(([^()]{1,16})\)\s*[:=]?\s*", tail)
    if table:
        tail = tail[table.end():]
    found = _AMOUNT.match(tail)
    if not found:
        return None
    x = Decimal(found["n"].replace(",", ""))
    scale = found["scale"] or ""
    rest = tail[found.end():]
    if table:
        rest = table[1] + rest
        prefix = re.match(r"^(万亿|千万|百万|十万|亿|万|千(?!克))", rest)
        if prefix:
            if scale:
                return None
            scale = prefix[1]
            rest = rest[prefix.end():]
    x *= _SCALE[scale]
    rest = re.sub(r"[ \t]", "", rest)
    if x > _LIMIT:
        return None
    if key in ("coverage", "share"):
        if rest.startswith("%") and x <= 100:
            unit, x, rest = "%", x / 100, rest[1:]
        elif rest.startswith("成") and x <= 10:
            unit, x, rest = "%", x / 10, rest[1:]
        else:
            return None
    elif key in ("reach", "customers"):
        if not rest.startswith(("家", "户", "个")) or x != int(x) or x > 10**8:
            return None
        unit, rest = "家", rest[1:]
    elif key == "price":
        match = _PRICE.match(rest)
        prefix = re.match(r"每(" + _UNITS + ")", label, re.I)
        if match:
            unit, factor = _unit(match[1])
            rest = rest[match.end():]
        elif prefix and rest.startswith("元"):
            unit, factor = _unit(prefix[1])
            rest = rest[1:]
        else:
            return None
        x /= factor
    elif key == "life":
        if not rest.startswith("年"):
            return None
        unit, rest = "年", rest[1:]
    elif key == "flux":
        flux = re.match(r"(?:lmh|[l升]/\(?(?:m\^?2|平方米)(?:[·*/.]?)(?:h|小时)\)?)", rest, re.I)
        if not flux:
            return None
        unit, rest = "LMH", rest[flux.end():]
    else:
        physical = _PHYSICAL.match(rest)
        if physical:
            unit, factor = _unit(physical[0])
            x *= factor
            rest = rest[physical.end():]
        elif rest.startswith("元") and key not in ("capacity", "device"):
            unit, rest = "元", rest[1:]
        else:
            return None
        annual = _YEAR.match(rest)
        if annual:
            rest = rest[annual.end():]
        if key != "device" and not annual and "年" not in label and not annual_prefix:
            return None
    if _BAD_TAIL.match(rest) or x > _LIMIT or (x <= 0 and key not in ("coverage", "share", "reach", "capacity", "target", "service")):
        return None
    return x, unit


def _extract(pages):
    facts, errors, tags = {}, set(), set()
    markers = {
        "tom": r"(?<![a-z])TOM(?![a-z])",
        "cn": r"国内|中国|全国",
        "sea": r"海水淡化|海淡|海水反渗透|SWRO",
        "ro": r"反渗透|SWRO",
        "lithium": r"锂(?:离子)?电(?:池)?.{0,5}隔膜",
        "exclude": r"液流|全固态|燃料电池|铅酸|钠离子",
        "phone": r"智能手机",
    }
    budget = 1_500_000
    for item in pages or ():
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            continue
        raw = item["text"][:min(150_000, budget)]
        if len(raw) < len(item["text"]):
            tags.add("truncated")
        budget -= len(raw)
        text = _HAN_SPACE.sub("", unicodedata.normalize("NFKC", raw))
        # Keep PDF line breaks that separate unrelated sentences. Rejoin a
        # label/value or number/unit split at a narrow OCR column boundary.
        text = re.sub(r"(?<=[:=量额价数率能])\s*\n[ \t]*(?=[0-9])", " ", text)
        text = re.sub(r"(?<=[0-9])\s*\n[ \t]*(?=万|亿|平方米|m2|元|家|%|吨|千克)", "", text)
        doc = item.get("id")
        if not isinstance(doc, str) or not _VALID_ID.fullmatch(doc) or re.fullmatch(r"1[3-9]\d{9}|\d{15}|\d{17}[xX\d]", doc):
            doc = ""
        page = item.get("page")
        if type(page) is not int or not 0 < page < 1_000_000:
            page = 0
        for tag, pattern in markers.items():
            if re.search(pattern, text, re.I):
                tags.add(tag)
        # Treat a global figure and any following percentages in the same
        # sentence as foreign scope until the document explicitly switches.
        for sentence in re.split(r"[。;！!？?\n\r]+", text):
            foreign = False
            cursor = 0
            for match in _LABEL.finditer(sentence):
                prior = sentence[cursor:match.start()]
                context = prior + match[0]
                cursor = match.end()
                scopes = [(m.start(), flag) for regex, flag in ((_WORLD, True), (_LOCAL, False))
                          for m in regex.finditer(context)]
                if scopes:
                    foreign = max(scopes)[1]
                if foreign:
                    tags.add("foreign")
                    continue
                key = match.lastgroup
                tail = sentence[match.end():match.end() + 95]
                if _BOUND.search(prior) or _UNAVAILABLE.match(_PRE.sub("", tail)):
                    errors.add(key)
                    continue
                parsed = _parse(key, match[0], tail)
                if key == "share" and not parsed:
                    before = re.search(r"(?:可获|取得|预计|拿下|获得|达成|赢得|争取|占)\s*([0-9]{1,3}(?:\.[0-9]{1,8})?)\s*%\s*的?\s*$", prior)
                    if before and Decimal(before[1]) <= 100:
                        parsed = Decimal(before[1]) / 100, "%"
                if parsed is None:
                    if re.match(r"(?:\([^)]+\)\s*[:=]?\s*)?\d", _PRE.sub("", tail)):
                        errors.add(key)
                    continue
                fact = _Fact(*parsed, doc, page)
                old = facts.get(key)
                if old and (old.number, old.unit) != parsed:
                    errors.add(key)
                else:
                    facts.setdefault(key, fact)
        if budget <= 0:
            tags.add("truncated")
            break
    for key in errors:
        facts.pop(key, None)
    return facts, errors, tags


def _fmt(x):
    return f"{x:,.8f}".rstrip("0").rstrip(".")


def _describe(key, fact):
    qty = _fmt(fact.number)
    if key == "price":
        return f"{qty} 元/{fact.unit}"
    if fact.unit == "%":
        return _fmt(fact.number * 100) + "%"
    suffix = {"per": "/家/年", "device": "/台", "flux": "", "life": "",
              "customers": "", "reach": ""}.get(key, "/年")
    return f"{qty} {fact.unit}{suffix}"


def _numeric(x):
    if x is None or x < 0 or x > _LIMIT:
        return None
    return int(x) if x == int(x) else float(round(x, 8))


def estimate(domain, pages):
    """Return an annual, single-dimension estimate; unavailable values stay null."""
    facts, errors, tags = _extract(pages)
    steps, notes, english = [], [], []
    assumed = False

    def note(zh, en):
        notes.append(zh)
        english.append(en)

    def assumption(label, value):
        nonlocal assumed
        assumed = True
        steps.append(dict(label=label, value=value, source="未证实情景参数 · 仅作压力测试"))

    def formula(label, operation, result, unit):
        steps.append(dict(label=label, value=f"{operation} = {_fmt(result)} {unit}/年", source="按以上输入计算"))

    for key in _FIELDS:
        fact = facts.get(key)
        if fact:
            step = dict(label=_FIELDS[key][0], value=_describe(key, fact),
                        source="BP 自述" + (f" · 第 {fact.page} 页" if fact.page else ""))
            if fact.id:
                step["id"] = fact.id
            if fact.page:
                step["page"] = fact.page
            steps.append(step)
    if errors:
        note("未采用存在冲突、区间、单位或时段不清的字段（" +
             "、".join(_FIELDS[k][0] for k in _FIELDS if k in errors) + "）。",
             "Conflicting, ranged, invalid or nonannual fields were excluded.")
    if "foreign" in tags:
        note("全球、境外及同业口径未直接计入。", "Global, overseas and peer figures were excluded.")
    if "truncated" in tags:
        note("长文档仅核算已扫描范围。", "Only the scanned portion of the document was used.")

    def n(k):
        return facts[k].number if k in facts else None

    total, service, uptake, per, price, cap = (facts.get(k) for k in
                                               ("total", "service", "target", "per", "price", "capacity"))
    if per and not total and "total" not in errors and "customers" in facts:
        total = _Fact(n("customers") * per.number, per.unit, "", 0)
        formula("市场年需求", "潜在客户数 × 单户年采购", total.number, total.unit)
    reached = per and "reach" in facts
    if reached and not service and "service" not in errors:
        service = _Fact(n("reach") * per.number, per.unit, "", 0)
        formula("可服务年需求", "可达客户数 × 单户年采购", service.number, service.unit)

    # Supply proxies are allowed only with explicit evidence of fit. They
    # must never be used to fill an invalid field or override BP annual demand.
    proxy = None
    if not total and not service and not errors and "foreign" not in tags and "cn" in tags:
        if domain == "battery" and "lithium" in tags and "exclude" not in tags and price and price.unit == "平方米":
            total = _Fact(Decimal(_SEPARATORS), "平方米", "", 0)
            proxy = "2024年锂电隔膜产量近似同年可适配需求，未扣进出口、库存及非适配品种。"
        elif domain in ("electronics", "acoustic") and "phone" in tags and "device" in facts:
            total = _Fact(_PHONES * n("device"), facts["device"].unit, "", 0)
            proxy = "以2025年国内智能手机产量 × BP单机用膜量推算，假定全部机型适用。"
        elif domain == "water" and {"sea", "ro"} <= tags and n("flux") and n("life"):
            total = _Fact(Decimal(_DESAL) * 1000 / 24 / n("flux") / n("life"), "平方米", "", 0)
            proxy = "海淡存量换膜情景。日产能 × 1000升/吨 ÷ 24小时 ÷ BP设计通量 ÷ 换膜年数，按满负荷及均匀更换估算。"
    if isinstance(domain, str) and domain in _REFERENCE:
        label, value, url = _REFERENCE[domain]
        steps.append(dict(label="情景基数" if proxy else "行业参照 · 未计入", value=value, source=label, url=url))
    if proxy:
        assumption("供给代理需求", proxy)
        note("以公开供给近似需求，不能当作已核实的市场规模。",
             "Supply is a proxy for demand, not a verified market size.")

    # Price converts physical annual demand to CNY only when the unit matches.
    anchor = total or service
    raw_unit = anchor.unit if anchor else "元"
    valued = bool(anchor and raw_unit != "元" and price and price.unit == raw_unit)
    unit = "元" if valued else raw_unit
    if price and raw_unit not in ("元", price.unit):
        note("单价和需求单位不一致，保留需求数量。", "Price and demand units differ. Quantities are shown.")

    def convert(fact):
        if not fact:
            return None
        if fact.unit == unit:
            return fact.number
        if unit == "元" and price and price.unit == fact.unit:
            return fact.number * price.number
        return None

    tam = convert(total)
    sam = convert(service)
    limit = convert(cap)
    coverage, share = n("coverage"), n("share")
    if tam is not None:
        formula("TAM · 总潜在市场", "市场年需求 × 单价" if valued else "市场年需求", tam, unit)
    elif service:
        note("缺少全市场年需求，仅测可达范围。", "Total annual demand is missing. Only the reachable segment is sized.")
    else:
        note("缺少同口径年需求或客户数与单户年采购，未将产能、装机、全球规模算作项目市场。",
             "No comparable annual demand or customer basis was found. Capacity and global figures cannot establish this market.")

    blocked = bool(errors & {"service", "reach", "per", "coverage"})
    if service and sam is None:
        blocked = True
        note("可达需求与总量的单位无法换算。", "Reachable and total demand have incompatible units.")
    if total and per and n("customers") and tam is not None:
        implied = convert(_Fact(n("customers") * per.number, per.unit, "", 0))
        if implied is not None and implied != tam:
            note("潜在客户推算与直接年需求不一致，采用直接需求并暂停下游推算。", "Customer-based and direct demand disagree. Only direct demand is retained.")
            sam, blocked = None, True
    if sam is not None and tam is not None and coverage is not None and sam != tam * coverage:
        note("直接可达需求与覆盖率推算不一致，暂停SAM和SOM。", "Direct SAM and coverage disagree. SAM and SOM are withheld.")
        sam, blocked = None, True
    if reached and service and convert(service) is not None:
        implied = convert(_Fact(n("reach") * per.number, per.unit, "", 0))
        if implied is not None and implied != convert(service):
            note("可达客户推算与可服务需求不一致，暂停SAM和SOM。", "Reachable customer demand conflicts with stated SAM.")
            sam, blocked = None, True
    zero_reach = n("reach") == 0
    if zero_reach and sam:
        sam, blocked = None, True
        note("可达客户为零但存在可服务需求，暂停SAM和SOM。", "Positive reachable demand conflicts with zero customers.")
    if sam is None and not blocked and tam is not None:
        if zero_reach:
            coverage = Decimal(0)
        if coverage is None and n("reach") is not None and n("customers"):
            coverage = n("reach") / n("customers")
            assumption("客户等量假设", "可达客户数 ÷ 潜在客户数，假定各客户年采购相同。")
        if coverage is None:
            coverage = Decimal("0.10")
            assumption("渠道覆盖率", "10% · BP缺少可比可达需求，仅作示例")
        sam = tam * coverage
    if (sam is not None and tam is not None and sam > tam) or (
            n("reach") is not None and n("customers") is not None and n("reach") > n("customers")):
        note("可达范围超过总范围，暂停SAM和SOM。", "Reach exceeds the total. SAM and SOM are withheld.")
        sam = None
    if sam is not None:
        expression = "TAM × " + _fmt(coverage * 100) + "%" if not service else (
            "可服务年需求 × 单价" if unit != service.unit else "可服务年需求")
        formula("SAM · 可服务市场", expression, sam, unit)
    som = low = high = None
    if cap and limit is None:
        note("交付上限与需求单位不一致，暂不估计SOM。", "Capacity and demand units differ. SOM is unavailable.")
    elif sam is not None and not errors.intersection({"capacity", "share", "target"}):
        target = convert(uptake)
        if uptake and (target is None or target > sam or (share is not None and target != share * sam)):
            note("BP可获量与份额、可达总量或单位不合，暂停SOM。", "Reported uptake conflicts with share, SAM or units.")
        else:
            if target is None:
                if share is None:
                    share = Decimal("0.05")
                    assumption("可获份额", "5% · BP缺少可核份额，仅作示例")
                target = sam * share
                term = "SAM × " + _fmt(share * 100) + "%"
            else:
                term = "BP年可获取量" + (" × 单价" if uptake.unit != unit else "")
            if limit is not None:
                formula("产能约束前", term, target, unit)
                formula("交付上限", "年产能 × 单价" if cap.unit != unit else "年产能", limit, unit)
                som = min(target, limit)
                term = f"取较小值（{term}，交付上限）"
            else:
                som = target
                note("未核交付上限，SOM只反映需求侧情景。", "Delivery capacity is unknown. SOM is demand-side only.")
            formula("SOM · 可获取市场", term, som, unit)
            if valued and (not service or service.unit == raw_unit) and (not uptake or uptake.unit == raw_unit):
                low, high = som * Decimal("0.8"), som * Decimal("1.2")
                lever = "仅改变单价 ±20%，数量不变"
            else:
                low = min(target * Decimal("0.8"), som)
                high = min(target * Decimal("1.2"), sam, limit if limit is not None else sam)
                lever = "可获量 ±20%，受SAM和交付上限约束"
            steps.append(dict(label="SOM · 敏感性", value=f"{lever}，{_fmt(low)} 至 {_fmt(high)} {unit}/年",
                              source="人为压力测试 · 非概率区间"))

    if any(v is not None and _numeric(v) is None for v in (tam, sam, som, low, high)):
        steps[:] = [s for s in steps if s["source"] not in ("按以上输入计算", "人为压力测试 · 非概率区间")]
        tam = sam = som = low = high = None
        note("计算超出可展示范围，已暂停估算。", "Calculated values exceed the display range.")
    if assumed:
        note("未证实情景不代表订单、历史业绩或承诺。", "Illustrative assumptions are unverified and imply no orders or performance.")
        basis = "未证实情景 · " + ("公开基数与BP换算" if proxy else "采用示例参数")
        basis_en = "Unverified scenario with " + ("a public supply proxy" if proxy else "illustrative assumptions")
    elif tam is None and sam is None:
        basis, basis_en = "证据不足 · 暂无同口径年度测算", "Insufficient evidence for an annual estimate"
    else:
        basis, basis_en = "BP自述 · " + ("年度金额测算" if unit == "元" else "年度数量测算"), "BP-based annual estimate"
    if cap and som is not None:
        note("年产能仅作交付上界，未校准良率、爬坡及在手排产。", "Capacity is an upper bound before yield, ramp and order commitments.")
    if som is not None:
        note("±20%为单因素压力测试，非成交概率或置信区间。", "The ±20% stress is not a probability or confidence interval.")
    note(("BP提及TOM，" if "tom" in tags else "") + "TOM需确认定义和边界，未并入TAM或重复计量。",
         "TOM needs an explicit definition and is not added to TAM.")
    return dict(basis=basis, basisEn=basis_en, unit=unit + "/年", tam=_numeric(tam), sam=_numeric(sam),
                som=_numeric(som), low=_numeric(low), high=_numeric(high), steps=steps,
                caveat="".join(notes), caveatEn=" ".join(english))
