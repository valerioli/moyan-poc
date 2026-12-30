"""Local, auditable triage of project claims. No network, identities or credit checks."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

# Trial weights, not the centre's official rubric. The mapping is deliberately
# explicit so each row can be challenged by a reviewer.
_ROWS = [
    ("团队执行", 16, "按任务列明负责人、已交付成果和对应验收记录。"),
    ("技术先进性", 18, "提交同工况下与现用膜的原始对照曲线和样品编号。"),
    ("验证质量", 14, "核对报告原件、样品批号、测试条件、重复次数和误差。"),
    ("工程化", 10, "复核中试批记录、连续时长、产线良率和异常停机。"),
    ("知识产权", 8, "查验专利法律状态、权利人及覆盖目标应用的许可链。"),
    ("客户匹配（PMF）", 14, "回访真实使用方，核对试用验收、付费订单和复购记录。"),
    ("可触达市场与前景", 12, "按同一年份和单位核查客户清单、年采购量、可得份额与产能。"),
    ("单位经济性", 8, "按同一规格核对成交价、良率、材料与加工费用及含税口径。"),
]
# Index 0 is a documented contradiction. Unknown is a distinct null state.
_BANDS = [
    ["关键成员退出、团队解散或交付中断", "有相关从业年限或明确的获奖线索", "角色与具体研发或交付任务对应", "团队已完成具体研发或转化成果", "成果有责任分工，并有批次、项目数或验收投产线索"],
    ["实测未达要求或指标取值异常", "有带单位的技术指标", "另有工况、定量对照、实测记录之一", "工况、定量对照、实测记录具备两项", "指标同时有工况、定量对照和实测记录"],
    ["复测不通过、结果不可复现或报告撤销", "有测试结果或报告编号", "另有工况、重复记录、外部或编号凭据之一", "上述三类佐证具备两类", "同时有工况、重复或时长、外部验证或编号"],
    ["放大失败、产线中止或批次不合格", "有小试或试制完成记录", "另有中试以上、批次时长、量化良率之一", "上述三类工程佐证具备两类", "已进入中试或生产，有批次或时长和量化良率"],
    ["失效、驳回或存在权属争议", "有申请、受理、编号或归属线索", "申请可查编号，或陈述授权许可", "有授权许可，且载明编号或归属", "授权许可、可查编号与权属三者齐备"],
    ["试用失败、客户拒收、退货或撤单", "已访谈、寄样或送样", "已试用或有书面采购意向", "客户验收、下单或签署商业合同", "客户已付费、已回款或有复购"],
    ["需求下降或目标渠道受阻", "有同口径年度需求依据", "有可服务年需求或可达客户与单户年采购", "总年需求与可达年需求均有依据", "两类需求齐备且同口径金额链完整，无替代假设"],
    ["同单位售价不高于成本或出现负毛利", "有单位成本，尚无匹配售价", "同币种同单位价差为正", "正价差另有成本明细、税费或成交依据", "正价差兼有成本或税费说明与成交依据"],
]

_METHOD = ("试行规则｜各项按证据强度1至4档计权重的25%至100%，四舍五入。明确反证归零，缺证留空。"
           "总分为已获分之和。至少5维且含团队、技术和客户或市场才分级。"
           "A≥75且至少7维、验证充分、无反证。B≥45，其余C。技术、验证或权属反证暂列C。"
           "非投资概率，须人工复核。")
# A failure needs an explicit event, never mere silence about an item.
_ADVERSE = [
    (r"核心(?:团队|成员|人员|负责人).{0,10}(?:离职|离队|退出|解散)|团队(?:已)?解散|关键岗位空缺|交付逾期", "关键交付责任存在中断", False),
    (r"(?:通量|截留率|脱盐率|选择性|透过率|性能|技术指标|膜寿命).{0,18}(?:不达标|未达标|低于要求|未达预期|未达到|劣于对照|严重衰减)|膜层破裂", "实测表现未满足要求", True),
    (r"(?:检测|测试|复测|验证|对照试验).{0,10}(?:未通过|失败|不合格|不一致)|无法复现|未能复现|报告(?:被)?撤销", "测试未通过或结果无法复现", True),
    (r"(?:中试|放大|量产|试产|产线|试制|良率).{0,15}(?:失败|停产|暂停|未达标|不合格|未通过|严重下降)|批次报废", "制造放大或批次稳定性受阻", False),
    (r"(?:专利|许可|知识产权|权属).{0,15}(?:失效|被驳回|已驳回|无效宣告|被撤销|存在争议|有争议|侵权纠纷|到期未续)|权属不清|存在权属争议", "权属或许可存在实质障碍", True),
    (r"(?:客户|采购方|用户).{0,16}(?:拒收|取消订单|退货|终止试用|拒绝采购|拒绝复购)|订单(?:已|被)?取消|试用失败|客户验收未通过", "试用、验收或订单出现逆转", False),
    (r"(?:可达市场|可达客户|目标市场|市场需求|客户需求).{0,12}(?:消失|大幅萎缩|连续下降|同比下降)|渠道被封锁", "目标市场或渠道收缩", False),
    (r"负毛利|毛利率.{0,5}(?:为负|-\s*[0-9.]+\s*%)|(?:售价|单价)低于(?:单位)?成本|成本高于售价|单件亏损", "单位销售不能覆盖成本", False),
]
_EXCLUDE = re.compile(r"模拟(?:核验|验证结果|背调|征信|查询|档案|背景|情景|假设)|情景参数|未证实情景|行业参照|压力测试参数|国家信用|个人征信|信用评分|社保记录|信用等级|竞品介绍|示例参数")
_FUTURE = re.compile(r"计划|拟于|预计|有望|力争|争取|目标(?:值|为|达到|是|[:：]|性能|截留|脱盐|通量|透过|良率|纯度|孔径|厚度|指标)|技术要求|设计指标|预设指标|尚未|暂无|未曾|待补|待核|假设|预测|预计将|将于|准备|拟申请|拟建|拟开展|预期|争取|模拟测算")
_ABSENT = re.compile(r"(?:尚?未|无|没有|并无|缺少|不曾)(?:能|有|提供|披露|完成|取得|获得|开展|签署|签订|形成|通过|进行|验证|实现|提交|收到|达成|发生|发现|被|获|见|经|得到|做过|有过)?(?:试用|复购|订单|测试|送样|专利|合同|授权|签约|量产|中试|验证|第三方|付费|交付|回款|验收|实测|负责|报告|数据|复测|检测|获得|完成|签署|签订|提交|开展|实现|转让|达成|取得|采购|通过|申请|受理|交货|获奖)")
_METRIC = (r"通量|选择性|分离系数|截留率|脱盐率|阻隔率|透氧率|透湿率|孔径|电阻|电导率|渗透率|"
           r"强度|透过率|透射率|透光率|耐温|透气度|水汽透过量|氧气透过量|穿刺力|收缩率|衰减率|"
           r"雾度|耐压|厚度|产水量|电流密度|WVTR|OTR|rejection|flux|porosity|selectivity|permeability|conductivity|transmittance|pore size|water permeability|thickness")
_MEASURE = re.compile(r"(?P<metric>" + _METRIC + r")\s*(?:实测|平均|稳定|达到|约为|达到约|为|达|约|of |was |is |reached |[:=≥≤<>]){0,3}\s*"
                      r"(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>%|LMH|L\s*/|nm|μm|um|mm|MPa|bar|°C|m3/|GPa|S/cm|m?A/cm|g/|cm3/|dB|Ω|N\b)", re.I)
_CONDITION = r"\d+(?:\.\d+)?\s*(?:°C|bar|MPa|kPa|mg/L|ppm|mol/L|RH|pH)|pH\s*\d|测试温度|测试压力"
_BATCH = r"(?:[1-9]\d*|[二三四五六七八九十两])\s*(?:个)?(?:批次|批|轮|次|组|份样品|batches|replicates|runs|tests)"
_DURATION = r"[1-9]\d*(?:\.\d+)?\s*(?:小时|天|个月|h\b|hours?|days?|months?)"
_UNIT = r"(?:平方米|平米|m2|千克|公斤|kg|吨|支|件|米|片|套|卷|个)"
_PRICE = re.compile(r"(?P<kind>单价|售价|成交价|销售价|出厂价|成本|报价)\s*(?:约为|为|约|[:=])?\s*"
                    r"(?P<num>[0-9]+(?:\.[0-9]+)?)\s*元\s*[/每]\s*(?P<unit>" + _UNIT + ")", re.I)


_LOCATOR = (r"主导|牵头|交付|研发|完成|获奖", _METRIC, r"实测|复测|检测|测试|验证",
            r"中试|产线|试制|试产|量产", r"专利|许可|权属", r"复购|订单|签订|已送样|试用",
            r"年需求|年采购|可达客户", r"售价|成本|报价|成交价|单价")


def _has(pattern, text):
    return bool(re.search(pattern, text, re.I))


def _short(text, at=0):
    # Do not return contact details or a neighbouring personal paragraph.
    text = re.sub(r"[\w.+-]+@[\w.-]+|\d{15,18}[xX]?|1[3-9]\d{9}", "〔已隐去〕", text)
    left = max(0, min(at - 25, len(text) - 110))
    return ("…" if left else "") + text[left:left + 110] + ("…" if left + 110 < len(text) else "")


def _flag(page):
    return str(page.get("id") or ""), int(page.get("page") or 0) if str(page.get("page")).isdigit() else 0


# English evidence follows the same rubric. Keep all quotes in the source language.
_EN_FAILURE = [
    r"(?:co-?founder|team lead|principal engineer|CTO|CEO) (?:has )?(?:resigned|left the team|departed)|team disbanded|missed delivery",
    r"(?:flux|rejection|selectivity|performance|purity).{0,20}(?:below spec|missed target|failed to meet|below requirement)|membrane ruptured",
    r"(?:retest|validation|test|replication) (?:has )?failed|failed (?:the )?(?:retest|validation|test)|not reproducible|could not reproduce",
    r"(?:pilot|scale.up|production line|trial run).{0,14}(?:failed|halted|suspended|shut down)|batch rejected",
    r"(?:patent|licen[cs]e).{0,18}(?:expired|revoked|rejected|invalidated)|ownership (?:is )?(?:disputed|unclear)",
    r"(?:customer|client).{0,18}(?:cancelled|canceled|rejected|returned the)|order (?:was )?cancell?ed|customer trial failed",
    r"(?:target market|market demand|customer demand).{0,14}(?:declined|shrank|collapsed|contracted)",
    r"negative gross margin|gross margin.{0,6}-\d+%|sold below cost|cost exceed(?:s|ed) price",
]
_EN_MISSING = re.compile(r"\b(?:planning to|plan(?:s)? to|expected|future|proposed|aim(?:s)? to|will|assum(?:e|ed|ption)|"
                         r"projected|forecast|hypothetical|illustrative|not yet|no|never|not|without|might|could|would|if|"
                         r"target(?:ing)? (?:flux|rejection|performance|yield|price|cost)|potential sales)\b", re.I)
_EN_SKIP = re.compile(r"(?:simulated|mock|sample) (?:checks?|verification|background|records?)|scenario inputs?|"
                      r"credit (?:score|history|rating)|background checks?|industry benchmark", re.I)
_EN_UNIT = r"(?:m2|sqm|square met(?:er|re)s?|kg|kilograms?|tons?|tonnes?|sheets?|pieces?|units?|rolls?|modules?)"
_EN_PRICE = re.compile(r"(?P<kind>\b(?:unit |selling |sales |realized |transaction )?price|\b(?:unit |production )?cost|\bCOGS)"
                      r"\s*(?:is|of|was|[:=])?\s*(?P<ccy>USD|CNY|RMB|EUR|[$¥€])?\s*(?P<num>\d+(?:\.\d+)?)"
                      r"\s*(?P<suffix>USD|CNY|RMB|EUR)?\s*(?:/|per)\s*(?P<unit>" + _EN_UNIT + r")\b", re.I)
_EN_QTY = r"(?:of|is|was|at|[:=])?\s*(?:[1-9][\d,]*(?:\.\d+)?|0\.\d*[1-9]\d*)\s*(?:million|billion|thousand|M|k)?\s*(" + _EN_UNIT + r")\b"


def _canonical_unit(unit):
    key = unit.lower().rstrip("s")
    return {"sqm": "m2", "square meter": "m2", "square metre": "m2", "kilogram": "kg"}.get(key, key)


def _english(text):
    if _has(r"\b(?:team|founder|co-?founder|CTO|CEO|principal investigator|engineer|project lead|technical director)\b", text):
        task = _has(r"\b(?:led|leads|managed|manages|responsible for|in charge of|headed|oversaw|directed)\b", text)
        output = _has(r"\b(?:membranes?|filtration|polymers?|coatings?|scale.up|pilot|production|manufacturing|R&D|prototypes?|electroly[sz]ers?)\b", text)
        delivered = _has(r"\b(?:completed|delivered|commissioned|launched|deployed|commerciali[sz]ed|scaled|built|developed)\b", text)
        if delivered and output:
            strong = task and _has(r"\b(?:commissioned|commerciali[sz]ed|mass production|acceptance|[1-9]\d* (?:pilot )?(?:projects?|batches|lines?))\b", text)
            yield 0, 4 if strong else 3, "团队交付与责任分工可定位" if strong else "有明确团队交付陈述"
        elif task and output:
            yield 0, 2, "成员与具体项目任务对应"
        elif (output and _has(r"\b[1-9]\d?\+?\s*(?:years?|yrs?)\b", text)) or _has(r"\b(?:won|received) .{2,35}(?:prize|award)\b", text):
            yield 0, 1, "有相关年限或奖项线索，需核实实际贡献"

    if _has(r"\b(?:pilot(?:[- ](?:line|plant|scale|production|batch|run))|production line|prototype|trial production|manufacturing|scale.up)\b", text):
        pilot = _has(r"\b(?:pilot|production line|trial production|manufacturing|scale.up)\b", text)
        quality = _has(r"(?:yield\s*(?:of|was|at|:)?\s*(?:100|[1-9]?\d(?:\.\d+)?)\s*%|(?:100|[1-9]?\d(?:\.\d+)?)\s*%\s*(?:production )?yield)", text)
        repeated = _has(_BATCH + "|" + _DURATION, text)
        if _has(r"\b(?:completed|delivered|achieved|built|commissioned|operated|ran|launched|produced)\b", text) or (quality and repeated):
            yield 3, 1 + int(pilot) + int(quality) + int(repeated), "已有试制或放大成果" + ("与良率记录" if quality else "，尚缺良率")

    if _has(r"\b(?:patents?|technology licen[cs]e|IP rights)\b", text):
        number = _has(r"\b(?:CN|ZL|US|WO|EP)\s*[\d,./-]{6,}", text)
        owner = _has(r"assigned to|owned by|patent holder|exclusive licen[cs]e|assignee|company owns", text)
        granted = _has(r"\b(?:granted|issued|licensed|executed (?:an? )?licen[cs]e)\b", text)
        if number or owner or granted or _has(r"\b(?:filed|pending|applied for|published)\b", text):
            yield 4, 1 + int(number) + int(granted) + int(granted and owner), "有授权许可陈述" if granted else "仅有申请或权属线索"

    client = _has(r"\b(?:customers?|clients?|buyers?|users?|purchasers?|purchase orders?|contracts?|LOIs?|letters? of intent)\b", text)
    if client or _has(r"\b(?:repeat orders?|reorders?|repurchases?)\b", text):
        if _has(r"\b(?:paid|paying) (?:customers?|clients?|pilots?)\b|(?:client|customer)s? (?:have |has )?paid\b|"
                r"\b(?:reordered|repurchased|repeat purchase|repeat orders?|reorders?|payment received|received payment|invoice paid)\b", text):
            yield 5, 4, "披露付费、回款或复购"
        elif not _has(r"\b(?:LOIs?|intent|non.binding|framework|MoU)\b", text) and _has(
                r"(?:signed|executed|received|secured|placed|won) (?:.{0,24})(?:purchase orders?|orders?|contracts?)|"
                r"(?:orders?|contracts?) (?:were |was )?(?:signed|received|placed)|customer acceptance (?:passed|completed)|accepted by (?:the )?(?:client|customer)", text):
            yield 5, 3, "披露签单或客户验收"
        elif _has(r"(?:signed|executed|obtained|received).{0,22}(?:LOIs?|letters? of intent)|(?:LOIs?|letters? of intent) (?:were )?signed|"
                  r"(?:completed|started|conducted|undergoing|running).{0,25}(?:trial|pilot)|(?:trial|pilot)s? (?:underway|completed|in progress)|customers? (?:are )?testing", text):
            yield 5, 2, "已试用或签署意向"
        elif _has(r"\b(?:interviewed|sent samples|shipped samples|samples (?:were )?(?:sent|delivered))\b|completed.{0,20}interviews", text):
            yield 5, 1, "完成客户访谈或送样"

    prices = {}
    for match in _EN_PRICE.finditer(text):
        currency = (match["ccy"] or match["suffix"] or "").upper()
        if not currency:
            continue
        currency = {"¥": "CNY", "RMB": "CNY", "€": "EUR"}.get(currency, currency)
        pair = prices.setdefault((currency, _canonical_unit(match["unit"])), {})
        kind = "price" if "price" in match["kind"].lower() else "cost"
        pair.setdefault(kind, set()).add(Decimal(match["num"]))
    for pair in prices.values():
        if len(pair.get("cost", ())) != 1:
            continue
        cost = next(iter(pair["cost"]))
        if len(pair.get("price", ())) == 1:
            if cost >= next(iter(pair["price"])):
                yield 7, 0, "同币种同单位售价未超过成本"
            elif cost > 0:
                detail = _has(r"\b(?:tax|VAT|labor|labour|depreciation|materials|scrap|yield)\b", text)
                paid = _has(r"\b(?:realized price|transaction price|invoice|purchase contract|payment received)\b", text)
                yield 7, 2 + int(detail) + int(paid), "同币种同单位价差为正"
        elif cost > 0:
            yield 7, 1, "有单位成本，尚无同口径售价"

    # English annual quantities are useful evidence on their own. No currency
    # conversion or model extrapolation is performed here.
    if not _has(r"\b(?:global|worldwide|industry average|competitor)\b", text):
        total = re.search(r"(?<!reachable )(?<!serviceable )(?<!accessible )\bannual (?:market )?demand\s*" + _EN_QTY, text, re.I)
        served = re.search(r"\b(?:reachable|serviceable|accessible) annual demand\s*" + _EN_QTY, text, re.I)
        if not served and _has(r"(?:[1-9]\d* (?:reachable|accessible) (?:customers|clients)|reachable (?:clients|customers)\s*[:=]\s*[1-9]\d*)", text):
            served = re.search(r"\b(?:average annual purchase per customer|annual purchases? per (?:client|customer)|per.customer annual demand|each buying annually)\s*" + _EN_QTY, text, re.I)
        if served and total and _canonical_unit(total[1]) == _canonical_unit(served[1]):
            yield 6, 3, "有同单位市场年需求和可达年用量陈述，未作币种换算"
        elif served:
            yield 6, 2, "有年度可达需求陈述，未外推总量"
        elif total:
            yield 6, 1, "有带单位的年需求陈述，尚待校核可达市场"


def _evidence(text):
    """Yield one independently supported maturity level per observed milestone."""
    if _has(r"[a-z]{3}", text):
        yield from _english(text)
    if _has(r"CEO|CTO|联合创始人|项目负责人|负责人|牵头人|联合创始|核心团队|研发团队|技术团队|团队|工程师|技术总监|研发总监|课题组|创始人", text):
        task = _has(r"负责(?:研发|技术|工艺|生产|测试|项目|中试|制备|市场|量产)|分管|承担|主导|牵头|分工|负责(?!人).{1,8}(?:研发|交付|中试|工艺|验证|制备)", text)
        delivered = _has(r"完成|通过验收|已交付|已建成|实现量产|已投产|已落地|成功转化|成功开发|已开发", text)
        output = _has(r"膜|试制|中试|工艺|产线|技术转化|小试|样件|样品|交付|研发|验收|量产|试验", text)
        experience = _has(r"[1-9]\d?\s*\+?\s*年(?:以上|多)?", text) and _has(r"膜|过滤|涂布|研发|中试|产业化|高分子|量产|材料|工艺",text)
        if delivered and output:
            strong = task and _has(_BATCH + r"|验收|投产|量产|[1-9]\d*\s*(?:条产线|项成果|个项目)", text)
            yield 0, 4 if strong else 3, "角色与可查交付里程碑同时出现" if strong else "陈述了团队已完成的项目成果"
        elif task and output:
            yield 0, 2, "存在具体任务分工，尚待查验交付"
        elif experience:
            yield 0, 1, "有相关从业年限，需核实项目经历"
        elif _has(r"(?:获得|获评|荣获).{2,25}(?:科技进步奖|技术发明奖|一等奖|二等奖)", text):
            yield 0, 1, "团队自述获奖，需确认与项目的关系"

    measured = _MEASURE.search(text)
    cond = _has(_CONDITION, text)
    repeated = _has(_BATCH + "|" + _DURATION + r"|标准差|误差范围", text)
    compare = _has(r"(?:对照|基准|竞品|对比|相比|较原|control|benchmark|vs\.?|compared|baseline).{0,25}\d+(?:\.\d+)?\s*(?:%|LMH|nm|MPa|bar|倍)", text)
    if measured:
        if measured["unit"] == "%" and measured["metric"] in ("截留率", "脱盐率", "透光率", "收缩率", "透过率") and Decimal(measured["num"]) > 100:
            yield 1, 0, "百分率超出通常取值范围，须核对指标和单位"
        else:
            level = 1 + int(cond) + int(compare) + int(_has(r"实测|测得|检测|测试|测量|验证|实验证明|复测|连续运行|tested|measured|testing|verified|test report|tests? showed", text))
            yield 1, level, ("指标、工况、测试和定量对照齐备" if level == 4 else
                             "指标含量纲及量化对照" if compare else
                             "指标含量纲和工况，尚缺同条件对照" if cond else "识别到带单位指标，需复核工况与基线")
    independent = _has(r"第三方|CNAS|CMA|外部机构|独立实验室|客户现场|third.party|independent lab|external lab", text)
    report = _has(r"(?:(?:报告|检测|样品|试验)(?:编号|号|代码|ID)|report (?:id|number|no|#))\s*[:#]?\s*[A-Z0-9-]{4,}", text)
    test = _has(r"测试|实测|复测|检测|实验证明|测得|复验|验证通过|对照试验|连续运行|试验结果|tested|measured|testing|verified|test report|tests? showed", text)
    if test and (measured or report or _has(r"通过|合格|完成|达标|passed|completed", text)):
        level = 1 + int(cond) + int(repeated) + int(independent or report)
        yield 2, level, "披露测试结果" + ("、条件" if cond else "") + ("、批次或时长" if repeated else "") + ("及独立验证线索" if independent else "及报告编号" if report else "")

    if _has(r"中试|试制|小试|试产|放大试验|量产|产线|生产线|制造良率|连续生产", text):
        pilot = _has(r"中试|试产|放大试验|量产|生产线|产线|连续生产", text)
        quality = _has(r"(?:成品率|良率|合格率|收率)\s*(?:为|达|达到|:)?\s*(?:100|[1-9]?\d(?:\.\d+)?)\s*%", text)
        if _has(r"已投产|已完成|完成|交付|成功|建成|已量产|通过验收|连续运行|连续生产|已试制", text) or (quality and repeated):
            level = 1 + int(pilot) + int(repeated) + int(quality)
            yield 3, level, ("中试或生产里程碑" if pilot else "小试或试制成果") + ("含良率" if quality else "尚缺良率") + ("及运行记录线索" if repeated else "")

    if _has(r"专利|技术许可|技术转让|知识产权", text) and not _has(r"尚无|没有|未获|未授权|待授权|无授权|未申请", text):
        identifier = _has(r"(?:CN|ZL|US|WO|EP)\s*[\d./-]{6,}", text)
        owned = _has(r"权利人为|专利权人|权属归|归本公司|归我司|独占许可|已签署.{0,6}许可|已转让至", text)
        grant = _has(r"(?:已获|获得|获|已|取得)授权|授权(?:发明)?专利|专利已授权|已签署.{0,6}许可|已转让至", text)
        filed = _has(r"已申请|已受理|获受理|申请受理|已提交|已公开", text)
        if grant or filed or identifier or owned:
            level = 1 + int(identifier) + int(grant) + int(owned and grant)
            yield 4, level, ("已陈述授权或许可" if grant else "仅有申请、编号或权属线索") + ("及可查编号" if identifier else "") + ("，载明权属" if owned else "")

    if _has(r"客户|订单|试用|试单|复购|送样|采购合同|采购方|用户|采购意向|意向书|付费验证|采购商", text) and not _has(r"未下单|未获订单|未试用|尚无订单|无复购", text):
        if _has(r"已复购(?!0)|复购率[1-9]|已收款|付费客户|付费试用|再次采购|复购订单|重复采购|完成复购|复购[1-9]|已回款|到账|已付款|已付费", text):
            yield 5, 4, "有复购或已付款陈述，待核实际凭据"
        elif _has(r"已签订|签署|签约|签订|已获订单|已有订单|已签单|获得订单|收到订单|首单成交|下单|完成验收|验收通过", text) and not _has(r"意向|框架|备忘录", text):
            yield 5, 3, "有客户验收或订单签署线索"
        elif _has(r"客户试用中|已签署意向书|签署采购意向书|试用通过|试用合格|正在试用|开始试用|已试用|完成试用|已签.{0,9}意向|签署.{0,8}意向|出具.{0,6}意向", text):
            yield 5, 2, "已进入试用或书面意向阶段"
        elif _has(r"已向.{0,8}送样|已送样|完成送样|已访谈|完成访谈|已交样|已寄样|完成客户访谈", text):
            yield 5, 1, "完成接触或送样，尚无成交依据"

    values = {}
    for match in _PRICE.finditer(text):
        unit = match["unit"].lower()
        unit = {"m2": "平方米", "平米": "平方米", "kg": "千克", "公斤": "千克"}.get(unit, unit)
        values.setdefault(unit, {}).setdefault("cost" if match["kind"] == "成本" else "price", set()).add(Decimal(match["num"]))
    for pair in values.values():
        if len(pair.get("cost", ())) == len(pair.get("price", ())) == 1:
            cost, price = next(iter(pair["cost"])), next(iter(pair["price"]))
            if cost >= price:
                yield 7, 0, "同单位售价未超过成本"
            elif cost > 0:
                detail = _has(r"含税|不含税|含人工|折旧|材料费|加工费|良率|含损耗", text)
                paid = _has(r"成交价|发票|回款|已收款|实付|采购合同", text)
                yield 7, 2 + int(detail) + int(paid), "同单位价差为正" + ("，说明成本或税费口径" if detail else "") + ("，有成交线索" if paid else "")
        elif pair.get("cost"):
            yield 7, 1, "披露单位成本，尚缺同口径售价"


def evaluate(pages, market):
    """Produce an advisory, nonbinding assessment solely from local BP evidence."""
    best, negatives, market_pages = {}, {}, {}
    simulated = False

    def observe(i, level, reason, p, quote):
        if level == 0:
            negatives.setdefault(i, (0, reason, p, quote))
        elif i not in best or best[i][0] < level:
            best[i] = level, reason, p, quote

    for p in pages or []:
        if not isinstance(p, dict) or not isinstance(p.get("text"), str):
            continue
        name = str(p.get("name", ""))
        if _EXCLUDE.search(name) or _EN_SKIP.search(name) or p.get("source") in ("background", "simulation", "scenario", "benchmark"):
            continue
        raw = p["text"][:150000]
        simulated |= "模拟" in raw or "模拟" in name
        if _has(r"^(?:模拟核验|模拟背调|模拟背景|模拟查询|情景参数|行业参照)", raw.lstrip()):
            continue
        for x in re.split(r"[。！？；;\n\r]+|(?<=[a-zA-Z0-9%])\.\s+(?=[A-Z])", raw):
            x = x.strip()
            if not x or _EXCLUDE.search(x) or _EN_SKIP.search(x):
                continue
            for start in range(0, len(x), 260):
                fragment = x[start:start+260]
                text = unicodedata.normalize("NFKC", fragment)
                # Forecast clauses do not invalidate adjacent completed milestones.
                if _FUTURE.search(text) and "," in text:
                    retained = [clause for clause in re.split(r"(?<!\d),|,(?!\d)", text) if not _FUTURE.search(clause)]
                    text = ",".join(retained)
                for i, (pattern, risk, _) in enumerate(_ADVERSE):
                    failure = re.search(pattern, text)
                    if failure and not _has(r"未发现|预防|避免|若|如果|可能|防止|风险提示|不存在|未发生|假设|尚未|未取消|未退货|未拒收|未失效|未曾|从未|没有", text[:failure.end()]):
                        observe(i, 0, risk, p, _short(fragment, failure.start()))
                for i, pattern in enumerate(_EN_FAILURE):
                    failure = re.search(pattern, text, re.I)
                    if failure and not _EN_MISSING.search(text[:failure.start()]):
                        observe(i, 0, _ADVERSE[i][1], p, _short(fragment, failure.start()))
                if _FUTURE.search(text) or _ABSENT.search(text) or _EN_MISSING.search(text):
                    continue
                if _has(r"年需求|年采购|年度需求|市场规模|市场容量|可达客户|可触达客户|潜在客户|可服务客户|\bTAM\b|\bSAM\b", text):
                    market_pages.setdefault(_flag(p), (p, _short(fragment)))
                for i, level, reason in _evidence(text):
                    token = re.search(_LOCATOR[i], fragment, re.I)
                    observe(i, level, reason, p, _short(fragment, token.start() if token else 0))

    # A market model needs a matching source page. Public benchmarks and
    # assumed channel shares never count as business traction.
    market = market if isinstance(market, dict) else {}
    tied = {}
    for step in market.get("steps") or []:
        if not isinstance(step, dict) or not str(step.get("source", "")).startswith("BP"):
            continue
        if _flag(step) in market_pages and step.get("label") in (
            "市场年需求", "可服务年需求", "可达客户数", "潜在客户数", "单户年采购"):
            tied[step["label"]] = market_pages[_flag(step)]
    modeled = _has("假设|情景|未证实", str(market.get("basis", "")))
    if tied:
        p, quote = next(iter(tied.values()))
        demand = "市场年需求" in tied or {"单户年采购", "潜在客户数"} <= tied.keys()
        reachable = "可服务年需求" in tied or {"单户年采购", "可达客户数"} <= tied.keys()
        if demand or reachable:
            level = 1 + int(reachable) + int(demand and reachable)
            if demand and reachable and not modeled and all(market.get(k) for k in ("tam", "sam", "som")) and market.get("unit") == "元/年":
                level += 1
            observe(6, level, ("年需求与可达客户可交叉计算" if demand and reachable else
                               "有可达需求量依据" if reachable else "仅有市场年需求口径") +
                    ("，假设未计分" if modeled else "，仍须核实客户范围"), p, quote)

    dimensions, risks = [], []
    for i, (label, weight, action) in enumerate(_ROWS):
        row = negatives.get(i) or best.get(i)
        level, reason, p, quote = row or (None, "缺少可定位的有效材料", {}, "")
        risk = reason if i in negatives else ""
        if risk:
            risks.append(label + " · " + risk)
            reason = "出现反证，该项暂记0分"
        elif level is None:
            risk = "待补证，不能判断"
        elif level < 3:
            risk = "证据尚弱，需进一步核实"
        points = (weight * level + 2) // 4 if level is not None else None
        ident, page = _flag(p)
        dimensions.append(dict(label=label, weight=weight, points=points, reason=reason,
                               bands=list(_BANDS[i]), level=level,
                               risk=risk, action=action, id=ident, page=page, quote=quote))
    seen = set(best) | set(negatives)
    coverage = len(seen)
    score = sum(d["points"] or 0 for d in dimensions) if coverage else None
    missing = [label for i, (label, _, _) in enumerate(_ROWS) if i not in seen]
    if missing:
        risks.append("待补证 · " + "、".join(missing))
    enough = coverage >= 5 and {0, 1} <= seen and bool({5, 6} & seen)
    blocked = any(_ADVERSE[i][2] for i in negatives)
    eligible = coverage >= 7 and not negatives and 2 in best and best[2][0] >= 3
    if not enough:
        grade, advice = "待补证", "需先补足核心证据，至少覆盖五维并含团队、技术与客户或市场。"
    elif blocked:
        grade, advice = "C", "存在关键技术、验证或权属反证，建议优先排查后再评。"
    elif score >= 75 and eligible:
        grade, advice = "A", "建议优先安排技术与商业双维复核。"
    elif score >= 45:
        grade, advice = "B", "建议先做针对性验证，再决定支持方式。"
    else:
        grade, advice = "C", "当前已获分较低，建议先核实薄弱环节后再评。"
    conclusion = ("模拟BP预演。" if simulated else "仅按BP自述初筛。") + advice + "评级及扶持须人工确认，看板收录独立判断。"
    return dict(score=score, grade=grade, blocked=blocked, eligible=eligible, coverage=coverage, dimensions=dimensions, risks=risks,
                conclusion=conclusion, method=_METHOD)
