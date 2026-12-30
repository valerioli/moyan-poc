"""Two-track V3.1 intake triage, without dependencies or live project data.

evaluate(project, pages, facts=None) accepts the saved application, original
page snippets and optional trusted server-side findings. Gates accept an object
with value (bool or null), reason and evidence [{id, page, name, quote}].
Case references start with "case:". Evidence-based estimates never become
review ballots, change a project, or stand in for a human signature.

aggregate(track, reviews) is the arithmetic-only entry point. Each reviewer
provides role and scores, keyed by dimension label or stable key. The caller
is responsible for authenticating assignments and recording conflict checks.
"""
import re
from decimal import Decimal, ROUND_HALF_UP

VERSION = "3.1"
ROLES = ("技术", "产业", "投资")
TRACKS = {
    "I": (("innovation", "技术创新性", 20), ("feasibility", "技术可行性", 30),
          ("market", "市场潜力", 25), ("team", "团队能力", 15),
          ("need", "验证必要性", 10)),
    "II": (("maturity", "技术指标与成熟度", 25), ("engineering", "工程化与产能方案", 20),
           ("customers", "市场与客户验证", 20), ("economics", "经济性与资金", 15),
           ("organization", "团队与组织", 10), ("compliance", "知识产权与合规", 10)),
}
FLOORS = {"I": ("feasibility", "market"), "II": ("maturity", "customers")}
GATES = (
    ("readiness", "技术就绪度", "提供当前 TRL 与早期测试或样件说明"),
    ("ip", "知识产权权属", "核对权属和争议情况，涉及共有或职务成果时补处置安排"),
    ("subsidy", "资助合规", "核对同一内容有无重复享受市级财政资助"),
    ("authenticity", "材料真实性", "核验材料、原始数据与负责人签署的诚信承诺"),
    ("intent", "团队与转化意愿", "列明负责人、核心分工、转化意愿和投入时间"),
    ("sample", "样件与数据", "提供可交付实物及实测记录"),
    ("entity", "产业化主体", "明确实施单位，未设立的需提供公司设立计划"),
    ("capital", "资金安排", "列明建设期需求和已落实、可动用的资金来源"),
)


def _weighted(raw, weight):
    # Match the worksheet's per-cell Excel ROUND before adding the rows.
    return (raw * weight / 10).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def _classification(track, total, values):
    below = [name for key, name, _ in TRACKS[track]
             if key in FLOORS[track] and values[key] < 7]
    if total < 65:
        return "C", "总分低于 65 分。"
    if total < 80:
        return "B", "总分已达 65 分，未达 80 分。"
    if below:
        return "B", "总分达到 80 分，但" + "、".join(below) + "低于 7 分，按单项底线调整。"
    return "A", "总分达到 80 分，技术、市场两项均达到 7 分。"


def _ballot(track, row):
    scores = row.get("scores", row.get("单项分"))
    if not isinstance(scores, dict):
        raise ValueError("请补齐各维度独立评分")
    values, contributions = {}, {}
    for key, label, weight in TRACKS[track]:
        number = scores.get(key, scores.get(label))
        if type(number) not in (float, int, Decimal):
            raise ValueError(label + "缺分或格式有误")
        raw = Decimal(str(number))
        if not raw.is_finite() or not (0 <= raw <= 10) or raw*2 != int(raw*2):
            raise ValueError(label + "须在 0–10 之间，以 0.5 分递增")
        values[key] = raw
        contributions[key] = _weighted(raw, weight)
    return values, contributions, sum(contributions.values())


def _num(value):
    return float(value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def aggregate(track, reviews):
    """Compute a panel independently of eligibility. No invented or copied votes."""
    result = dict(count=0, total=3, spread=None, reviewRequired=False, score=None,
                  grade="待补评", missing=list(ROLES), roles=[], issues=[], items=[],
                  reason="需技术、产业、投资三方分别评分。")
    if track not in TRACKS:
        result.update(grade="待定轨", reason="先核对申报轨道。")
        return result
    votes, ids = {}, set()
    for row in reviews if isinstance(reviews, (list, tuple)) else ():
        if not isinstance(row, dict):
            result["issues"].append("存在无法识别的评审记录。")
            continue
        role = row.get("role", row.get("角色", row.get("评审角色")))
        if role not in ROLES:
            result["issues"].append("只接受技术、产业与投资三个岗位的评分。")
            continue
        uid = str(row.get("reviewerId") or row.get("actorId") or row.get("评审代号") or "")
        if role in votes or (uid and uid in ids):
            result["issues"].append(role + "评审重复，请确认独立评委。")
            continue
        if row.get("recused") or row.get("conflict"):
            result["issues"].append(role + "评委需回避并更换。")
            continue
        try:
            ballot = _ballot(track, row)
        except ValueError as ex:
            result["issues"].append(role + "：" + str(ex))
            continue
        votes[role] = ballot
        if uid:
            ids.add(uid)
        result["roles"].append({"role":role, "score":float(ballot[2])})
    result["count"] = len(votes)
    result["missing"] = [r for r in ROLES if r not in votes]
    if result["issues"] or result["missing"]:
        result["reason"] = ("缺少" + "、".join(result["missing"]) + "独立评分。"
                            if result["missing"] else "请核对评审资格和重复记录。")
        return result
    totals = [v[2] for v in votes.values()]
    mean, spread = sum(totals)/3, max(totals)-min(totals)
    # Apply each subject floor to the unrounded mean of the corresponding
    # independent raw ratings. Keep the underlying votes for inspection.
    by_key = {}
    for key, label, weight in TRACKS[track]:
        by_key[key] = sum(v[0][key] for v in votes.values())/3
        result["items"].append(dict(key=key, label=label, weight=weight,
            raw=_num(by_key[key]), points=_num(sum(v[1][key] for v in votes.values())/3),
            votes={r:float(votes[r][0][key]) for r in ROLES}))
    level, reason = _classification(track, mean, by_key)
    result.update(score=_num(mean), spread=float(spread), reviewRequired=spread>20,
                  suggestedGrade=level, grade="待复议" if spread>20 else level,
                  reason=("总分极差超过 20 分，需指定外部专家复议。" if spread>20 else reason))
    return result


# Each row is a paraphrased evidence rule: spaces require conjunction, slashes
# allow alternatives. No keyword frequency bonus, imputation or renormalisation.
# For estimates only, use the floor of a supported band. A zero requires an
# explicit adverse finding. Missing evidence gets no numeric score.
RULES = {
    "innovation": (
        (9, "原创路线有可比改进，并已有知识产权保护", "original better granted/secret"),
        (7, "改进有对照依据，已启动保护", "innovation/original better filed/granted/secret"),
        (5, "已有改良方案，保护或对照尚不充分", "incremental/innovation/original"),
        (0, "明确披露仅复制现有方案", "copy")),
    "feasibility": (
        (9, "重复测试接近目标，同时有技术路线和备选方案", "measured repeated near route backup"),
        (7, "有实测起点、实施路线及难点应对", "measured route solution/backup"),
        (5, "有原理试验或初步实测", "principle/measured"),
        (0, "明确缺乏实测或技术路线", "no_test/no_route")),
    "market": (
        (9, "出现客户试用、意向采购或付费凭据", "trial/loi/paid"),
        (7, "已定位客户和用途，访谈验证了需求", "client scene interview"),
        (5, "有明确应用场景，客户验证未充分体现", "scene"),
        (0, "材料明确没有具体市场方向", "no_market")),
    "team": (
        (9, "技术、工程和市场分工完整，有转产履历", "rd process sales experience"),
        (7, "核心技术人员匹配并安排岗位补充", "rd hiring"),
        (5, "已有研发能力依据", "rd"),
        (0, "明确缺少可执行的团队", "no_team")),
    "need": (
        (9, "处于制样窗口，验证指标可量化且有周期安排", "prototype target cycle external"),
        (7, "拟解决的问题明确并需要外部验证能力", "task external"),
        (5, "提出了外部验证需求", "external/task"),
        (0, "明确不需要外部验证", "no_need")),
    "maturity": (
        (9, "实测指标有批次或第三方支持，并已对标", "measured repeated/third near/better"),
        (7, "量化自测与差距、追赶路径可查", "measured comparison/better route"),
        (5, "存在初步实验数值", "measured"),
        (0, "明确无量化指标", "no_metric")),
    "engineering": (
        (9, "工序、设备和场地条件完整，覆盖洁净与安全环保", "route equipment site utilities clean ehs ready"),
        (7, "主要工序有安排且给出预算", "route budget equipment/scale"),
        (5, "有工艺或放大设想", "route/scale"),
        (0, "明确无工程方案", "no_engineering")),
    "customers": (
        (9, "已有客户试样或验证并取得订单或合作协议", "trial/shipped order/agreement"),
        (7, "至少两家目标客户并有验证计划", "clients trial_plan"),
        (5, "明确目标行业或应用场景", "scene/client"),
        (0, "明确缺少客户及场景", "no_market")),
    "economics": (
        (9, "投资成本、盈利和回收测算完整，资金可用", "budget cost margin payback financed"),
        (7, "投资及成本已有测算，大部分资金有着落", "budget cost financed/mostly"),
        (5, "提供了投资规模的初估", "budget"),
        (0, "明确尚未做财务测算", "no_economics")),
    "organization": (
        (9, "研发、工艺、质量和市场齐备，有转产履历", "rd process quality sales experience"),
        (7, "有核心岗位与补位安排", "rd process/quality/sales hiring"),
        (5, "具备技术团队基础", "rd"),
        (0, "明确缺少稳定团队", "no_team")),
    "compliance": (
        (9, "专利组合、实施自由分析及认证路线均有记录", "portfolio fto certification"),
        (7, "核心专利已申请或授权，布局方向有记录", "filed/granted ip_plan"),
        (5, "已提供技术秘密保护措施、专利申请或授权线索", "secret/filed/granted"),
        (0, "缺少保护且权属存在风险", "ip_fail no_patent")),
}


# Positive patterns require a concrete claim. Plans and denials of completed
# work are not evidence of completion; explicit counter-evidence is separate.
_PATTERNS = {
    "sample": r"(?:已有|已制得|已制备|交付|已完成|制成|产出|提供).{0,9}(?:样件|样品|样机|样膜|样卷|小试样|中试样)|(?:样件|样机|样卷|样品).{0,6}(?:已制成|可交付|已交付|已完成|已提供)",
    "deliverable": r"可交付.{0,6}(?:样品|样件|样机|样卷|样膜)|(?:样件|样品|样膜|样机|样卷).{0,4}(?:可交付|已交付)|已有中试样|已交付.{0,6}样",
    "no_sample": r"(?:无法|不能)(?:交付|提供).{0,5}(?:样件|样品|样机)|明确没有可供交付的样件",
    "metric": r"(?:通量|率|厚度|强度|精度|透过|纯度|指标|残胶|选择性|电导|寿命|成本|压降|雾度|flux|rejection).{0,12}\d",
    "measured": r"(?:透氧量|面积电阻|压降|水通量)(?:由|从)\s*\d+(?:\.\d+)?\s*(?:升至|增至|降至|变为)\s*\d+(?:\.\d+)?\s*(?:cm[³3]|Ω|Pa|kPa|LMH|L/)|(?:热收缩率|剥离力|平均通量)(?:三批)?(?:分别|依次)(?:为)?\s*\d+(?:\.\d+)?\s*[%％]?[、，,]\s*\d+(?:\.\d+)?\s*[%％]?[、，,]\s*\d+(?:\.\d+)?\s*(?:[%％]|gf/|L/|LMH)|(?:实测|自测|检测结果|试验结果|批次测得|测试结果|测得|测量值|measured|tested).{0,38}\d|(?:通量|截留率|透光率|剥离力|热收缩率|厚度|良率|雾度|选择性|导电率|纯度|电导率|透氧量|压降|浊度|拉伸强度|flux|rejection)(?:分别)?(?:为|达|实测|约|[:：=])?\s*\d+(?:\.\d+)?\s*(?:[%％]|[a-zμµ㎡℃]|吨|克|倍|纳米)",
    "no_test": r"(?:暂无|尚无|没有|无)(?:任何)?实测数据|尚未开展测试",
    "no_metric": r"(?:没有|尚无|无)量化指标",
    "route": r"(?:亲水涂层中空纤维|PET.{0,12}(?:丙烯酸|压敏胶)|连续试涂\s*\d+|(?:复合|精密)涂布.{0,10}(?:烘箱|固化))|(?:工艺|技术|生产|制备)(?:路线|流程|路径|方案)(?:为|包括|采用|[：:])?.{3,}|采用.{1,16}(?:涂布|聚合|复合|烧结|纺丝|沉积|制备)|(?:涂布|配料|混料).{0,6}(?:→|、|后).{0,8}(?:干燥|固化|烘干|复合|检测)|process flow",
    "no_route": r"路线(?:尚不清晰|不清|尚未确定)|无技术路线",
    "principle": r"原理(?:试验|实验|数据|验证).{0,8}(?:完成|显示|结果|支持|通过)|已完成原理",
    "repeated": r"(?:[三四五六七八九]|[3-9]|\d{2,})\s*(?:个)?(?:批次|批|轮|次重复)(?:样品|样件|测试|复测|数据|试验|验证|实测|结果|均|分别|通量)|(?:重复|多批次)验证(?:成功|通过)|重复性良好|批量实测",
    "third": r"第三方.{0,5}(?:检测报告|实测|检验结果|验证通过)|经第三方.{0,4}验证",
    "near": r"(?:接近|达到|超过|优于)(?:预设|约定|同类|既定|考核)?(?:目标|标准|指标|竞品|同类产品|对标产品)",
    "better": r"(?:优于|领先于).{1,12}|(?:相较|对比|较现有|相比|比原).{1,24}(?:提高|降低|下降|提升|改善|增加)",
    "comparison": r"同类(?:产品|技术)|对标.{1,20}|和竞品.{1,12}差距",
    "backup": r"(?:备选|替代|备用)(?:路线|方案|工艺|路径|配方).{1,}|若.{1,14}则(?:改用|换用|采用)",
    "solution": r"(?:通过|采用|改用).{1,20}(?:解决|缓解|抑制|减少|降低|克服)|(?:瓶颈|难题).{0,15}(?:方案|改用|采用|优化)",
    "original": r"(?:首创|首次开发|原创突破|自主发明).{1,16}",
    "innovation": r"(?:创新点|技术创新|自主研发|原创工艺|新型配方|独创).{2,30}",
    "incremental": r"(?:优化|改良|改进).{0,10}(?:工艺|配方|技术|结构|界面|涂层|材料)",
    "copy": r"直接复制.{0,12}(?:工艺|技术)|仅做简单改性",
    "granted": r"(?:已获|拥有|获得).{0,12}(?:授权专利|专利授权|发明专利)|专利已授权",
    "filed": r"(?:已申请|已提交|已受理).{0,12}专利|专利(?:申请)?已(?:受理|提交)",
    "secret": r"(?:技术秘密|商业秘密|专有技术)(?:保护|管理|清单)|已形成技术秘密",
    "portfolio": r"专利(?:组合|族|群)|[2-9二三四五六七八九]项(?:已授权)?(?:发明)?专利",
    "ip_plan": r"专利布局|布局方向|专利组合|保护范围|核心专利",
    "no_patent": r"(?:未申请|未提交|暂无|尚无|没有).{0,5}专利",
    "fto": r"(?:完成|通过).{0,8}(?:自由实施|FTO)|(?:自由实施|FTO).{0,8}(?:已完成|通过)",
    "certification": r"认证(?:路径|计划|流程|安排|路线).{1,20}|通过.{0,8}认证",
    "scene": r"以.{2,18}为首个应用|光学贴合|用于.{2,12}包装|(?:用于|应用于|适用于|应用场景[：:]|验证场景[：:]|面向|目标行业[：:]).{2,40}|(?:废水|工业水|漂洗水|中水|冲洗水)回用|果汁澄清|电解制氢|锂电(?:池)?隔膜",
    "client": r"目标客户(?:为|包括|[:：])?.{1,12}|已对接.{1,10}客户|已锁定.{1,12}(?:客户|企业|工厂)",
    "clients": r"两家设备方同意评估样品|(?:锁定|对接|明确).{0,6}(?:[二两三四五六七八九]|[2-9]|\d{2,})\s*家.{0,8}(?:客户|企业|工厂)|(?:[二两三]|[2-9])\s*家目标客户",
    "interview": r"(?:完成|开展).{0,6}客户访谈|(?:访谈|走访).{0,18}(?:需求|确认|证明)",
    "trial": r"(?:客户|用户|试用方).{0,10}(?:已试用|试样通过|完成试样|已试样|已验证|验证通过|正在试用|已验收)|已通过客户验证|已完成客户试样",
    "shipped": r"(?:已|完成|已向.{1,9})(?:送样|寄样)|样品已送达",
    "trial_plan": r"拟(?:试用|送样)\s*\d+|向.{2,10}送[一二三四五六七八九\d]+卷样品|(?:验证|送样|试用|旁路测试)(?:计划|安排|方案|时间).{1,}|计划.{0,18}(?:送样|试用|客户验证)",
    "loi": r"(?:已签|已获得|取得|拿到|收到|已有).{0,10}(?:意向订单|采购意向书|试用订单)|明确付费意愿",
    "order": r"(?:已签|已获得|取得|收到|已有|已获|拿到)(?![^。；，,]{0,7}意向).{0,10}(?:订单|采购合同)",
    "agreement": r"已签.{0,10}合作协议|合作协议已签",
    "paid": r"(?:客户|用户).{0,8}(?:已付款|已支付|已付费|愿意付费)|已回款",
    "no_market": r"无(?:具体|明确)(?:客户与场景|市场方向|应用场景)",
    "rd": r"配方负责人|负责.{0,10}(?:复合张力|隔膜配方|浆料分散|膜堆|复合层|隔膜涂覆)|研发(?:负责人|人员|团队|工程师|总监)|技术(?:负责人|总监|骨干)|负责.{0,10}(?:研发|制备|配方)|材料(?:学|工程|科学).{0,6}(?:硕士|博士)|博士.{0,6}研发",
    "process": r"(?:工艺|工程|制造|生产)(?:负责人|工程师|放大|主管|经理)|负责.{0,6}(?:工艺|生产|中试|放大)",
    "sales": r"(?:市场|商务|销售|营销)(?:负责人|经理|主管|总监|团队)|负责.{0,6}(?:市场|客户|销售|商务)",
    "quality": r"(?:质量|质控|检测)(?:主管|负责人|工程师|复核|经理)|负责.{0,6}(?:质量|质控|检测)",
    "experience": r"产业化(?:经历|经验|实绩)|(?:负责过|曾主导|曾负责|参与过).{0,10}(?:量产|产业化|产线)|(?:建成|落地).{0,8}生产线",
    "hiring": r"补位(?:方案|计划)|(?:拟聘|拟招聘|计划招聘|已聘请|已引进).{1,20}",
    "no_team": r"没有常设团队|无常设团队|团队仅一人|暂无执行团队",
    "prototype": r"从实验.{0,6}(?:到|转向)样|(?:实验室|原理).{0,8}(?:样件|制样)|样件制备阶段|拟制备样件",
    "target": r"(?:目标|拟达到|不低于|不高于|要求|至少).{0,22}\d|[≥≤<>]\s*\d",
    "cycle": r"(?:\d+|[一二三四五六])\s*(?:个)?(?:周|月|天|工作日)(?:内|完成|验证|为期)?|一个验证周期",
    "external": r"(?:申请|需要|委托|借用|请中心|安排|希望|寻求).{0,16}(?:测试|复测|检测|验证|试验|装置|设备|机时|仪|涂布机|中试)",
    "task": r"(?:复测|验证|核对|测量|测定|检测).{0,14}(?:指标|率|耐久|通量|寿命|稳定性|强度|性能|批次|厚度|一致性|偏差)",
    "no_need": r"(?:无需|不需要)外部验证|中心能力不匹配",
    "scale": r"幅宽中试|单槽到整堆|工艺放大|中试线|放大方案|规模化方案|量产方案|中试方案",
    "capacity": r"(?:产能|年产|月产|日产|产量).{0,12}\d",
    "equipment": r"设备清单|设备选型|(?:涂布机|反应釜|烧结炉|试验台|辊压机).{0,10}\d",
    "site": r"(?:厂房|场地|车间).{0,12}(?:落实|租赁|签约|\d)",
    "utilities": r"公用工程|水电气|蒸汽供应|配电容量",
    "clean": r"洁净(?:等级|室|区|厂房|车间)",
    "ehs": r"\bEHS\b|环评|安全环保",
    "ready": r"全部到位|已投运|闭环运行|工艺闭环|已完成试运行",
    "no_engineering": r"尚无工程方案|没有放大方案",
    "budget": r"(?:投资|预算|建设资金|建设期需求|设备费用|建设成本).{0,16}\d+(?:\.\d+)?\s*(?:亿|万|千|元)",
    "cost": r"(?:生产成本|单位成本|每.{1,8}成本|成本测算|单方.{0,6}成本).{0,12}\d+",
    "margin": r"毛利(?:率)?.{0,9}\d+",
    "payback": r"回收期.{0,9}\d+",
    "financed": r"(?:建设期|建设|项目|所需)资金(?:已|均已)?(?:全部|全额)?(?:落实|到位)|(?:资金|自筹款).{0,9}(?:足以|可|能)覆盖建设期(?:资金|需求)",
    "mostly": r"(?:大部分|主要)资金已落实|资金已落实\s*[6-9]\d[%％]",
    "no_economics": r"(?:无|未做|尚未开展)(?:成本|收益|经济性|财务)测算",
}
_PATTERNS = {k: re.compile(r, re.I) for k,r in _PATTERNS.items()}
_ALLOW_PLAN = {"scene","client","target","cycle","trial_plan","task","external","hiring","prototype",
               "budget","scale","capacity","solution","backup","route","certification","ip_plan"}
_NEGATION = re.compile(r"(?:未|并无|无|不具备|没有|缺乏|缺少|拟于|计划|预计|目标|拟|有待|尚需|将于|待完成|尚待|预期|将)(?:[^。；，、,]{0,9})$")


def _source_index(project,pages):
    sources = []
    def add(key,name,text,number=0):
        if isinstance(text,str) and text.strip():
            sources.append((str(key),number,str(name),text))
    reg = project.get("registration") or {}
    for key, label in (("title","项目名称"),("maturity","技术成熟度"),("summary","前期基础"),("need","申请支持"),
                       ("marketPlan","应用与市场"),("org","申报主体")):
        add("form:"+key,label,project.get(key))
    for key, label in (("division","团队分工"),("scene","应用场景"),("goal","验证目标"),
                       ("patent","专利说明"),("funding","建设资金")):
        add("form:"+key,label,reg.get(key))
    for i,member in enumerate(project.get("team") or []):
        if isinstance(member,dict):
            text = "；".join(v for k in ("role","bio","education") if isinstance((v:=member.get(k)),str))
            add("form:team."+str(i),"成员职责与经历",text)
    for page in pages or []:
        if isinstance(page,dict):
            add(page.get("id",""),page.get("name","申报原件"),page.get("text"),page.get("page",1))
    return sources


def _excerpt(src,start=0,end=0):
    key,number,name,text = src
    a=max(0,start-38)
    b=min(len(text),max(start+68,end+38))
    left=max((text.rfind(c,a,start)+1 for c in "。；！\n"),default=0)
    right=min((idx+1 for c in "。；！\n" if (idx:=text.find(c,end,b))>=0),default=b)
    return {"id":key,"page":number,"name":name,"quote":text[max(a,left):right].strip()[:160]}


def _unique(refs):
    out=[]
    for ref in refs:
        if ref and ref not in out:
            out.append(ref)
    return out


def _evidence(obj,sources):
    refs=obj.get("evidence",[]) if isinstance(obj,dict) else []
    if isinstance(refs,dict):refs=[refs]
    out=[]
    for item in refs if isinstance(refs,list) else ():
        if not isinstance(item,dict):
            continue
        key=str(item.get("id") or "")
        quote=str(item.get("quote") or "").strip()
        page=item.get("page")
        if not quote:
            continue
        if key.startswith("case:") or str(item.get("url","")).startswith("https://"):
            out.append(dict(id=key, name=str(item.get("name","外部核验"))[:200],
                            page=page, quote=quote[:220]))
            if str(item.get("url","")).startswith("https://"):
                out[-1]["url"]=item["url"]
        else:
            for src in sources:
                if src[0]==key and src[1]==page and quote in src[3]:
                    out.append(dict(id=key,name=src[2],page=page,quote=quote[:220]))
                    break
    return _unique(out)[:6]


def _first(sources,pattern,assertion=False):
    regex=pattern if hasattr(pattern,"finditer") else re.compile(pattern,re.I)
    for src in sources:
        text=src[3]
        for m in regex.finditer(text):
            if assertion and (_NEGATION.search(text[max(0,m.start()-12):m.start()]) or
                              re.search(r"(?:尚未|暂无|尚无|待定|预计|计划|拟于|目标|力争)",re.sub(r"(?:接近|达到|超过|优于)(?:预设|约定|同类|既定|考核)?目标","",m[0]))):
                continue
            if text[m.end():m.end()+1] in ("？","?"):
                continue
            return _excerpt(src,*m.span())
    return None


def _signals(sources,facts):
    known={}
    given=facts.get("signals")
    for key,pattern in _PATTERNS.items():
        claim=given.get(key) if isinstance(given,dict) else None
        refs=_evidence(claim,sources)
        if refs:
            if claim.get("value") is True:known[key]=refs[0]
            continue
        evidence=_first(sources,pattern,not (key.startswith("no_") or key in _ALLOW_PLAN))
        if evidence:known[key]=evidence
    # A meaningful application field can itself describe the intended use.
    for source in sources:
        if source[0]=="form:scene" and len(source[3].strip())>=5 and not re.search("待|未知|未定|无场景",source[3]):
            known.setdefault("scene",_excerpt(source))
    return known


def _trl(sources,facts):
    supplied=facts.get("trl")
    explicit=supplied.get("value") if isinstance(supplied,dict) else supplied
    found={}
    gates=facts.get("gates")
    receipt=gates.get("readiness") if isinstance(gates,dict) else None
    if type(explicit) is int and 0<=explicit<=9:
        refs=_evidence(supplied,sources) or _evidence(receipt,sources)
        if refs:found[explicit]=refs[0]
    for src in sources:
        pattern=r"(?:(?<![A-Za-z])TRL|技术成熟度|技术就绪度)[\s:：-]*([0-9])(?!\d)"
        if src[0]=="form:maturity" and re.fullmatch(r"[0-9]级?",src[3].strip()):
            pattern=r"([0-9])"
        for m in re.finditer(pattern,src[3],re.I):
            before=src[3][max(0,m.start()-14):m.start()]
            after=src[3][m.end():m.end()+10]
            if re.search(r"(?:拟|计划|目标|预计|争取|预期|提升到|→|将达到|希望|要求|从).{0,9}$",before):
                continue
            if re.match(r"\s*(?:至|到|[-–—~～/])\s*(?:TRL)?\s*\d",after,re.I):
                continue
            found.setdefault(int(m[1]),_excerpt(src,*m.span()))
    return (next(iter(found)) if len(found)==1 else None),list(found.values())


def _gates(track,sources,signals,facts,trl,trl_refs):
    def first(pattern):
        return _first(sources,pattern)
    results=[]
    supplied=facts.get("gates")
    for key,label,prompt in GATES[:8 if track=="II" else 5]:
        yes,no=[],[]
        if key=="readiness":
            lo=4 if track=="II" else 2
            prompt=f"当前 TRL 须在 {lo}–5，并附前期数据或样件说明"
            prior=signals.get("measured") or signals.get("sample") or signals.get("principle")
            if trl is not None:
                if not lo<=trl<=5:no=trl_refs
                elif prior:yes=trl_refs+[prior]
        elif key=="ip":
            clear=first(r"(?:权属|归属|产权)(?:均|已)?(?:清晰|明确|清楚)|(?:权属|归属|专利权)(?:为|归|属于).{2,16}(?:公司|团队|申请人)")
            uncontested=first(r"(?:无|不存在|没有)(?:任何)?(?:知识产权|权属|专利)?(?:争议|纠纷)")
            contested=first(r"(?:产权|专利|权属).{0,8}(?:正在诉讼|有纠纷|存在争议|存在权属纠纷|归属不清|不明确|存在纠纷)")
            special=first(r"(?:涉及|属于|系|为|是)(?:共有|职务)(?:专利|成果|发明)")
            plan=first(r"(?:签订|已签|已提供|已说明|已有).{0,10}(?:权属协议|转让协议|许可协议|处置方案|处置协议)")
            if clear and uncontested and (not special or plan):yes=[clear,uncontested,plan]
            if contested:no=[contested]
        elif key=="subsidy":
            context=r"(?:同一(?:内容|项目|事项)|本(?:次申报内容|项目|课题|申报内容))[^。；\n]{0,12}?"
            municipal=r"(?:市级|市本级|市财政).{0,7}(?:财政资金|资金资助|资助|拨款|补助|补贴|财政支持)"
            eligible=first(context+r"(?:从未|未曾|没有|未|不曾)(?:获|得到|享受|接受).{0,5}"+municipal)
            duplicate=first(context+r"(?<!未)(?<!没有)(?<!是否)(?<!未曾)(?:已经|已|曾)(?:获|得到|享受|接受).{0,5}"+municipal)
            if eligible:yes=[eligible]
            if duplicate:no=[duplicate]
        elif key=="authenticity":
            signed=first(r"(?:负责人|项目负责人).{0,6}(?:已签署|已签字确认|签署了).{0,6}诚信承诺")
            verified=first(r"(?:申报材料|原始数据|材料与数据).{0,10}(?:已核验属实|核验通过|经核实属实)")
            if signed and verified:yes=[signed,verified]
            bad=first(r"(?:经核实|已查实|确认存在).{0,12}(?:材料造假|数据造假|伪造材料|数据伪造)|负责人拒绝签署诚信承诺")
            if bad:no=[bad]
        elif key=="intent":
            lead=first(r"(?:项目负责人|项目牵头人|团队负责人)[：:\s为是]*[\u4e00-\u9fffA-Za-z]{2,10}")
            core=first(r"核心成员.{2,20}|(?:研发|试验|技术)组.{1,10}(?:负责|承担)")
            intent=first(r"(?:愿意|计划|拟于|拟将|确定|同意|承诺).{0,18}(?:产业化|转化|商业化|量产)|有转化意愿")
            plan=signals.get("cycle") or first(r"20\d{2}\s*年\s*\d{1,2}\s*月")
            if all((lead,core,intent,plan)) and not re.search(r"负责人.{0,3}(?:未定|尚未|待定|待聘|暂无)",lead["quote"]):yes=[lead,core,intent,plan]
            absent=first(r"无转化意愿|明确拒绝转化|无项目负责人")
            if absent:no=[absent]
        elif key=="sample":
            delivery=signals.get("deliverable") or signals.get("shipped")
            if delivery and signals.get("measured"):yes=[delivery,signals["measured"]]
            no=[signals.get("no_sample"),signals.get("no_test")]
        elif key=="entity":
            plan=first(r"(?:实施主体|产业化主体|建设单位)(?:已明确)?[：:为是]\s*[^。，、\n]{2,40}(?:公司|企业|研究院)|(?:拟于|计划于).{1,20}(?:注册|设立|成立).{0,12}公司|公司设立方案[：:].{4,}")
            if plan:yes=[plan]
            bad=first(r"无实施主体且无设立计划|尚无实施主体也无公司设立方案")
            if bad:no=[bad]
        elif key=="capital":
            if signals.get("financed") and not re.search(r"意向|未落实|尚未|审批中|计划融资",signals["financed"]["quote"]):yes=[signals["financed"]]
            short=first(r"(?:资金|融资).{0,12}(?:不能|不足以|无法)覆盖建设期|建设期资金(?:存在|仍有)缺口")
            if short:no=[short]

        known=supplied.get(key) if isinstance(supplied,dict) else None
        external=_evidence(known,sources)
        state=known.get("value") if isinstance(known,dict) else None
        note=str(known.get("reason") or "")[:240] if isinstance(known,dict) else ""
        yes,no=_unique(yes),_unique(no)
        hold=bool(external and type(state) is not bool)
        if external and state is False:no+=external
        if external and state is True:yes+=external
        if key=="readiness" and trl is None:
            if len(trl_refs)>1:note="发现多个当前 TRL，需核对。"
            hold=True
        value=False if no else None if hold else True if yes else None
        if yes and no and not (key=="readiness" and trl is not None and not (4 if track=="II" else 2)<=trl<=5):
            value=None
            note="正反依据冲突，需复核。" + note
        reason=note or ("有不符合的明确依据。" if value is False else "材料中有支持线索，仍需核实。" if value else prompt)
        if key=="readiness" and value is False and trl is not None:
            reason=f"当前 TRL {trl}，{prompt}。"
        refs=_unique(no+external+yes+(trl_refs if key=="readiness" else []))
        results.append(dict(key=key,label=label,value=value,reason=reason,requirement=prompt,
                            status="不符合" if value is False else "有依据" if value else "待补证",evidence=refs))
    return results


# Descriptive evidence axes only. Grade thresholds and formal ballots are independent.
_AXES = {
    'innovation': '原创性:original 技术改良:innovation/incremental 性能对照:better 专利申请:filed/granted 技术保护:granted/secret',
    'feasibility': '实测:measured 复测:repeated 目标接近:near 工艺路线:route 备选方案:backup/solution',
    'market': '应用场景:scene 目标客户:client/clients 客户访谈:interview 客户试用:trial 采购线索:loi/paid',
    'team': '技术研发:rd 工艺工程:process 市场销售:sales 转产经验:experience 岗位补充:hiring',
    'need': '制样阶段:prototype 验证任务:task 量化目标:target 时间安排:cycle 外部支持:external',
    'maturity': '实测指标:measured 批次复测:repeated 第三方:third 对标结果:near/better 追赶路线:route',
    'engineering': '工艺路线:route 设备条件:equipment 场地:site 公用工程:utilities 安全环保:ehs',
    'customers': '目标客户:client/clients 验证计划:trial_plan 试样:trial/shipped 订单:order 合作协议:agreement',
    'economics': '投资预算:budget 成本:cost 盈利:margin 回收期:payback 资金落实:financed/mostly',
    'organization': '研发:rd 工艺:process 质量:quality 市场:sales 转产经验:experience',
    'compliance': '核心保护:filed/granted/secret 专利组合:portfolio 专利布局:ip_plan 实施自由:fto 认证路线:certification',
}


def _profile(key,signals):
    result=[]
    for pair in _AXES[key].split():
        label,choices=pair.split(':')
        hits=[signals[k] for k in choices.split('/') if k in signals]
        source=next((r for r in hits if not r['id'].startswith('form:')), hits[0] if hits else None)
        result.append(dict(label=label,source=source))
    return result


def _row(spec,signals,blocked):
    key,label,weight=spec
    row=dict(key=key,label=label,weight=weight,points=None,raw=None,band=None,claimRaw=None,evidence=[],profile=_profile(key,signals),
             reason="资格否决，跳过评分。" if blocked else "材料不足，未赋分。")
    if blocked:return row
    candidates=[]
    for raw,why,rule in RULES[key]:
        refs=[]
        for part in rule.split():
            ref=next((signals[k] for k in part.split("/") if k in signals),None)
            if ref:candidates.append(ref)
            refs.append(ref)
        if all(refs):
            band={9:"9–10",7:"7–8",5:"5–6",0:"0–4"}[raw]
            # An applicant's language alone cannot establish top-tier independent evidence.
            row["claimRaw"]=raw
            if raw>7:
                raw,band=7,"自述上限"
                why+="，仅有材料表述，需核实原件"
            row.update(raw=raw,points=float(_weighted(Decimal(raw),weight)),reason=why,
                       band=band,evidence=_unique(refs))
            break
    if row["raw"] is None:
        row["evidence"]=_unique(candidates)[:4]
        if key=="compliance" and signals.get("no_patent"):
            row["evidence"]=_unique(row["evidence"]+[signals["no_patent"]])
            row["reason"]="未申报授权专利。请核对在审申请、技术秘密保护措施及权属，暂不赋分。"
            return row
        row["reason"]="依据未齐。请补充能够说明“"+RULES[key][1][1]+"”的材料。"
    return row


def _estimate(track,rows,blocked):
    known=[x for x in rows if x["points"] is not None]
    subtotal=sum(Decimal(str(x["points"])) for x in known)
    remaining=sum(x["weight"] for x in rows if x["points"] is None)
    output=dict(coverage=len(known),total=len(rows),score=None,grade="待补证",
                subtotal=float(subtotal) if known else None,range=None,
                method="按匹配档位下沿试算；未命中的维度不计零、不按已有项放大。")
    if blocked:
        output["grade"]="不评分"
    elif known:
        output["range"]=[float(subtotal),float(subtotal+remaining)]
        if not remaining:
            grade,why=_classification(track,subtotal,{x["key"]:x["raw"] for x in rows})
            output.update(score=float(subtotal),grade=grade,reason=why)
    return output


def display_score(r):
    """The score interval is a view over the published weights, never a vote."""
    if r.get('eligibility') in ('不通过','不适用') or not r.get('items'):
        return None
    voted=r.get('score') is not None and (r.get('panel') or {}).get('count')==3
    bounds=[r['score']]*2 if voted else (r.get('estimate') or {}).get('range')
    if not bounds or len(bounds)!=2 or None in bounds:return None
    low,high=bounds
    if not 0<=low<=high<=100:return None
    delta=round(high-low,2)
    amount=f'{low:g}–{high:g}' if delta else f'{low:g}'
    return dict(low=low,high=high,gap=delta,label='合评总分' if voted else ('初筛区间' if delta else '初筛试算'),
                value=amount+' / 100',formal=voted,
                note=(f'现有材料 {low:g} 分，补证最多再计 {delta:g} 分。' if delta else
                      '三方独立合评。' if voted else '各维均已试算，待评委核定。'))


def evaluate(project,pages,facts=None):
    """Return traceable estimates, eligibility and, separately, panel arithmetic."""
    facts=facts if isinstance(facts,dict) else {}
    sources=_source_index(project,pages)
    scope=_first(sources,r"(?:^(?:本项目)?|本项目(?:仅|只|属于|仅为|是|为)|仅申请|仅有)(?:纯设备采购|纯贸易|纯代工|单纯代工|纯粹代工|仅代工|代工需求)|本项目(?:只|仅)(?:采购设备|提供代工|从事贸易)")
    signals=_signals(sources,facts)
    trl,trl_refs=_trl(sources,facts)
    requested=(project.get("registration") or {}).get("track") or project.get("track")
    inferred=requested not in ("I","II")
    scale=all(k in signals for k in ("sample","measured","scale","capacity"))
    suggested="II" if scale or trl in (4,5) else "I" if trl in (2,3) or "principle" in signals or "sample" in signals else ""
    track=suggested if inferred else requested
    # A later trial may report TRL 6+. It cannot establish eligibility on the original application date.
    post_intake=(project.get("stage") or 1)>1 and trl is not None and trl>5 and project.get("status") in ("active","completed")
    if post_intake and not track:
        track="II"
    gates=_gates(track,sources,signals,facts,trl,trl_refs)
    if post_intake:
        for g in gates:
            if g["key"]=="readiness" and g["value"] is False and not (isinstance(facts.get('gates'),dict) and facts['gates'].get('readiness')):
                g.update(value=None,status='追溯申报时点',reason=f'当前 TRL {trl} 属后续阶段记录。请按原申报时点复核成熟度。')
    denied=[g for g in gates if g["value"] is False]
    missing=[g for g in gates if g["value"] is None]
    rows=[_row(s,signals,denied or scope) for s in TRACKS.get(track,())]
    if scope:
        for item in rows:item["reason"]="受理范围外，不计分。"
    estimate=_estimate(track,rows,denied or scope)
    risks=[]
    if inferred:risks.append("未提交明确轨道，请核对材料推测。" if track else "未确认轨道，需补充样品、实测与放大方案。")
    elif scale and track=="I":
        risks.append("材料同时提及样件、实测、放大和产能，建议核查是否改报 II 轨。")
    if denied:
        risks.extend(g["label"]+"："+g["reason"] for g in denied)
    else:
        risks.extend(g["label"]+"："+g["reason"] for g in missing)
    panel=aggregate(track,[] if denied or scope else facts.get("reviews",[]))
    score=None
    if scope:
        grade="不适用"
        why="材料描述为单纯采购、贸易或代工，请先核实是否属于受理范围。"
        risks=[why]
    elif denied:
        grade="C"
        why="资格预筛未通过，停止计分。请人工复核"+ "、".join(g["label"] for g in denied)+"。"
    elif inferred:
        grade="待定轨"
        why="需申报方确认轨道，材料匹配只作参考。"
    elif missing:
        grade="待补证"
        why="资格依据未齐，不形成正式总分。"
    else:
        grade=panel["grade"]
        score=panel["score"]
        why=panel["reason"]
        risks.extend(panel["issues"])
        if panel["reviewRequired"] or panel["missing"]:risks.append(why)
    if not scope and not denied and score is None:
        risks.extend(x["label"]+"："+x["reason"] for x in rows if x["raw"] is None)
    if score is not None:
        for row,mark in zip(rows,panel["items"]):
            row["estimate"]={k:row[k] for k in ("raw","band","points","reason")}
            row.update(mark,band=None,reason="三位评委独立评分的均值，详见分票记录。")
    action={"不适用":"请核实项目是否包含独立研发或验证任务。","A":"按 II 轨对接中试立项与建设计划。" if track=="II" else "送立项评审，核对优先资源安排。",
            "B":"纳入培育，安排一次诊断，3–6 个月后复报。",
            "C":"出具书面说明并提供转介建议；6 个月后可再申报。",
            "待复议":"提请指定外部专家复议。","待补评":"请技术、产业、投资评委分别补齐评分。",
            "待补证":"按缺项清单补证后重新核对。","待定轨":"请先核定轨道。"}[grade]
    return dict(version=VERSION,track=track or None,trackInferred=inferred,trl=trl,
                trlEvidence=trl_refs,score=score,grade=grade,reason=why,items=rows,
                gates=gates,scopeEvidence=[scope] if scope else [],eligibility="不适用" if scope else "不通过" if denied else "待补证" if missing or inferred else "有依据",
                risks=risks,estimate=estimate,panel=panel,next=action,
                confirmed=False,notice="初筛辅助结果，须经人工复核确认。")
