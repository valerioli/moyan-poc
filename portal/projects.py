"""先进膜材概念验证。接口为 POST /api/projects/<下列动作>。

调用方先鉴权，传入当前用户字典 {id, role, name}。sqlite3.Row，外层写事务
BEGIN IMMEDIATE，成功提交，失败回滚。init(db) 可反复执行。无客户端角色切换。
每次成功返回 (200, {project: p})，列表和历史版本例外。失败返回 (4xx, {error})。
除 list、create 外均传 id。变更操作还须传本人最近读取的整数 version。
版本冲突返回 409，应保留输入并重新核对，禁止自动覆盖。未授权的单号统一 404。

list {} → {projects:[p]}，中心另有 experts:[{id,name}]。
get {id} → {project:p}，单项含 events（按时间正序），list 不含 events。
revisions {id} → {revisions:[{revision,at,...申报字段}]}，最近提交的在前。
p 含 id、ownerId、owner 姓名、createdAt、updatedAt（东八区 ISO 8601）、
version、revision（申报版次，草稿 0，重交递增）、stage（1 至 5）、stageName、
status、request（本轮公开退补要求）、申报字段和公开节点字段。中心与受派专家
另见 grade、review、reviewer、reviewedAt、expertId。events 每条有 at、actor、
role、kind（动作名）、text、stage、revision、internal。只向允许的身份返回可见部分。

申报人 applicant 只能访问自己的项目。
create 新建草稿，save 局部更新，传入 team 则替换全组。字段均为文本，括号内是
最大字数。title 项目名(160)、org 公司或机构(200，可空)、field 领域(120)、
summary 前期基础(12000)、need 需求(4000)、marketPlan 应用与市场(4000)、
maturity 技术成熟度(120)。team 是最多 50 人的数组，每人包括 name 姓名(80)、
role 分工(100)、bio 经历(2000)、education 教育背景(500)、awards 奖项(1000)。
registration 是按字段合并的登记表，字段和长度见 REGISTRATION。日期用 YYYY-MM-DD。
submit 单独校验并提交已保存内容，重交同样校验。须填写 REQUIRED_FORM 与
REGISTRATION 全部 24 项，并由本人勾选 confirmed。仅 noCompany 严格为 true 时
免填并清空 org 及 COMPANY_KEYS 七项。team 可不填，成员须有姓名与分工。
中心只见已提交的登记表。专家在详情、列表、历史版次中均不可见 registration。
可附 text 说明(4000)。初交即进第 1 列，与投决分开。仅 draft 草稿、returned 退补
可改。首次提交前只本人可见。补件仍属原单原阶段，中心重交前只能看上次已交版。
submitted 首阶段已提交、active 后续阶段进行中，stopped 已终止、completed 已办结
两个状态只读。申报人与中心在已提交且未结束的单上可 message 对方，text(4000)。

中心 staff 仅能查看已提交的单。可 update 选择性传入 manager 负责人(100)、
due 截止日(YYYY-MM-DD 或空)、node 当前节点(160)、next 下一步(1000)、
tech / market 技术和市场报告状态(pending 待开始、working 进行中、done 已交付)。
上述更新对申报人可见。expertId 指定专家账号，空串立即撤销，该字段仅内部可见。
request 公开退补，stop 公开终止，均须 text 理由(4000)。退补使现行评级失效。
advance 逐阶段推进，需最新申报版已人工复核。可附 text 公开说明(4000)及
manager、due、node、next，后三项未指定则清空。进入验收及第 5 阶段办结均需
双报告 done。服务完结不自动投资。

专家 expert 仅可访问获派项目。中心或受派专家可 review 在办单，须 grade
(A/B/C/service，service 表示只做验证) 及 text 理由(4000)，申请人不可见。
note 内部备注 text(8000)，中心可见所有内部记录，专家可见评级及自己备注。
access、info 用于独立附件模块，每次读写都要重新判权。附件另行限制可见版本。
"""
from __future__ import annotations

import datetime as dt
import json
import re
import secrets
import sqlite3
import unicodedata

STAGES = ("申报与初筛", "立项评估", "方案与立项", "实施与管控", "验收转化")
FIELDS = {"title": 160, "org": 200, "field": 120, "summary": 12000,
          "need": 4000, "marketPlan": 4000, "maturity": 120}
MEMBER_FIELDS = {"name": 80, "role": 100, "bio": 2000, "education": 500,
                 "awards": 1000}
METADATA = {"node": 160, "next": 1000, "manager": 100, "due": 10,
            "tech": 12, "market": 12}
LABELS = {"node": "当前节点", "next": "下一步", "manager": "负责人",
          "due": "期限", "tech": "技术报告", "market": "市场报告"}
REPORTS = {"pending": "待开始", "working": "进行中", "done": "已交付"}
GRADES = {"A": "A", "B": "B", "C": "C", "service": "只做验证"}
CLOSED = ("stopped", "completed")
OPEN = ("submitted", "active")
BASE = "/api/projects/"


def init(db):
    for sql in (
        """CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY, ownerId TEXT NOT NULL, owner TEXT NOT NULL,
            stage INTEGER NOT NULL CHECK(stage BETWEEN 1 AND 5),
            status TEXT NOT NULL CHECK(status IN ('draft','submitted','returned',
                                                 'active','stopped','completed')),
            revision INTEGER NOT NULL, version INTEGER NOT NULL,
            publicVersion INTEGER NOT NULL, expertVersion INTEGER NOT NULL,
            centerVersion INTEGER NOT NULL DEFAULT 1,
            createdAt TEXT NOT NULL, updatedAt TEXT NOT NULL, publicAt TEXT NOT NULL,
            expertAt TEXT NOT NULL, form TEXT NOT NULL, submitted TEXT,
            manager TEXT NOT NULL DEFAULT '', due TEXT NOT NULL DEFAULT '',
            node TEXT NOT NULL DEFAULT '', next TEXT NOT NULL DEFAULT '',
            tech TEXT NOT NULL DEFAULT 'pending', market TEXT NOT NULL DEFAULT 'pending',
            request TEXT NOT NULL DEFAULT '', expertId TEXT NOT NULL DEFAULT '',
            grade TEXT NOT NULL DEFAULT '', review TEXT NOT NULL DEFAULT '',
            reviewer TEXT NOT NULL DEFAULT '', reviewedAt TEXT NOT NULL DEFAULT ''
        )""",
        "CREATE INDEX IF NOT EXISTS pr_owner ON projects(ownerId, publicAt DESC)",
        "CREATE INDEX IF NOT EXISTS pr_expert ON projects(expertId, expertAt DESC)",
        "CREATE INDEX IF NOT EXISTS pr_center ON projects(updatedAt DESC)",
        """CREATE TABLE IF NOT EXISTS project_events (
            seq INTEGER PRIMARY KEY, projectId TEXT NOT NULL REFERENCES projects(id),
            at TEXT NOT NULL, actorId TEXT NOT NULL, actor TEXT NOT NULL,
            role TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
            stage INTEGER NOT NULL, revision INTEGER NOT NULL, version INTEGER NOT NULL,
            scope TEXT NOT NULL CHECK(scope IN ('draft','public','review','internal','expert'))
        )""",
        "CREATE INDEX IF NOT EXISTS pr_events ON project_events(projectId,seq)",
        """CREATE TABLE IF NOT EXISTS project_revisions (
            projectId TEXT NOT NULL REFERENCES projects(id), revision INTEGER NOT NULL,
            at TEXT NOT NULL, actorId TEXT NOT NULL, form TEXT NOT NULL,
            PRIMARY KEY(projectId,revision)
        )""",
    ):
        db.execute(sql)
    if 'coExpertId' not in {col[1] for col in db.execute('PRAGMA table_info(projects)')}:
        db.execute("ALTER TABLE projects ADD COLUMN coExpertId TEXT NOT NULL DEFAULT ''")


class Rejected(Exception):
    def __init__(self, text, status=400):
        self.status = status
        super().__init__(text)


def _now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="milliseconds")


def _text(value, limit, required=False):
    if not isinstance(value, str):
        raise Rejected("请使用文本填写。")
    value = value.strip()
    if required and not value:
        raise Rejected("请填写说明。")
    if len(value) > limit:
        raise Rejected(f"该字段最多可填 {limit} 个字符。")
    if any(c not in "\n\t\r" and (unicodedata.category(c) in ("Cc", "Cs")
           or unicodedata.bidirectional(c) in ("RLO", "LRO", "RLE", "LRE", "PDF"))
           for c in value):
        raise Rejected("请移除文本中的特殊控制符。")
    return value


REQUIRED_FORM = {"title": "项目名称", "org": "公司名称", "summary": "前期基础",
                 "maturity": "技术成熟度", "need": "申请支持"}
REGISTRATION = {
    "channel": ("申报渠道", 160), "filledDate": ("填报日期", 10),
    "creditCode": ("统一社会信用代码", 18), "founded": ("成立日期", 10),
    "address": ("注册地址", 500), "registered": ("注册资本", 100),
    "paid": ("实缴资本", 100), "legal": ("法定代表人", 100), "insured": ("参保人数", 12),
    "contact": ("项目联系人", 100), "phone": ("办公电话", 50), "track": ("申请轨道", 2),
    "scene": ("验证场景", 4000), "division": ("团队分工", 4000),
    "patent": ("核心授权专利", 4000), "goal": ("验证目标", 4000),
    "funding": ("建设资金", 4000), "attachments": ("随附材料", 4000), "author": ("填报人", 100),
}
COMPANY_KEYS = frozenset(("creditCode", "founded", "address", "registered", "paid", "legal", "insured"))
PLACEHOLDERS = frozenset((
    "无", "暂无", "未知", "不详", "不适用", "未填", "未填写", "待填写", "待填", "待补",
    "待补充", "待完善", "待提供", "待确认", "待定", "未定", "未提供", "未确认", "空",
    "请填写", "请输入", "占位", "占位符", "测试", "示例", "同上", "略", "保密", "无可奉告",
    "na", "none", "tbc", "tbd", "todo", "null", "undefined", "unknown", "placeholder",
))


def _registration(patch, existing=None):
    if not isinstance(patch, dict):
        raise Rejected("请使用登记表填写申报信息。")
    old = existing or {}
    data = {}
    for key in ("noCompany", "confirmed"):
        flag = patch.get(key, old.get(key, False))
        if type(flag) is not bool:
            raise Rejected("请用勾选项填写公司状态和本人确认。")
        data[key] = flag
    for key, (_, limit) in REGISTRATION.items():
        if data["noCompany"] and key in COMPANY_KEYS:
            data[key] = ""
        else:
            data[key] = _text(patch.get(key, old.get(key, "")), limit)
    return data


def _present(value, allow_zero=False):
    # Ignore spacing, formatting, punctuation and invisible-only input.
    word = "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())
    if word and set(word) == {"0"}:
        return allow_zero and value == "0"
    return bool(word and word not in PLACEHOLDERS and not re.fullmatch(r"[x某]+", word))


def _valid_date(value):
    try:
        return dt.date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _valid_phone(value):
    # Mainland mobile or local/area-code landline, optional country code and extension.
    phone = re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))
    country = re.match(r"^(?:\+86|0086|86(?=[0-9]{10}))-?", phone)
    if country:
        phone = phone[country.end():].replace("(0)", "0")
    if re.fullmatch(r"(?:400|800)-?[0-9]{3}-?[0-9]{4}", phone):
        return True
    if re.fullmatch(r"1[3-9][0-9]-?[0-9]{4}-?[0-9]{4}", phone):
        return True
    area = r"0?[1-9][0-9]{1,2}" if country else r"0[1-9][0-9]{1,2}"
    return bool(re.fullmatch(r"(?:(?:"+area+r"|\("+area+r"\))-?)?"
                             r"[1-9][0-9]{6,7}(?:(?:-|转|分机|x|#|ext\.?)[0-9]{1,6})?", phone, re.I))


def _form(data, old=None):
    obj = dict(old or {})
    reg = _registration(data.get("registration", {}), obj.get("registration"))
    obj["registration"] = reg
    for k, n in FIELDS.items():
        obj[k] = "" if k == "org" and reg["noCompany"] else _text(data.get(k, obj.get(k, "")), n)
    team = data.get("team", obj.get("team", []))
    if not isinstance(team, list) or len(team) > 50:
        raise Rejected("团队最多可填 50 位成员。")
    obj["team"] = []
    for person in team:
        if not isinstance(person, dict):
            raise Rejected("请核对团队成员姓名和分工。")
        member = {k: _text(person.get(k, ""), n) for k, n in MEMBER_FIELDS.items()}
        if any(member.values()):
            obj["team"].append(member)
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _check_form(form):
    # Validate the persisted snapshot on every submission, including legacy returns.
    reg = _registration(form.get("registration", {}))
    exempt = reg["noCompany"]
    missing = [label for key, label in REQUIRED_FORM.items()
               if not (exempt and key == "org") and not _present(form.get(key, ""))]
    missing += [label for key, (label, _) in REGISTRATION.items()
                if not (exempt and key in COMPANY_KEYS) and not _present(reg[key], key in ("insured", "paid", "funding", "registered"))]
    if missing:
        raise Rejected("提交前请补全登记表中的" + "、".join(missing) + "。")
    if not _valid_date(reg["filledDate"]):
        raise Rejected("填报日期须为有效日期，格式为 YYYY-MM-DD。")
    if not exempt:
        if not _valid_date(reg["founded"]):
            raise Rejected("成立日期须为有效日期，格式为 YYYY-MM-DD。")
        if reg["founded"] > reg["filledDate"]:
            raise Rejected("成立日期不能晚于填报日期。")
        if not re.fullmatch(r"[A-Z0-9]{18}", reg["creditCode"]) or len(set(reg["creditCode"])) == 1:
            raise Rejected("统一社会信用代码须为 18 位大写字母或数字。")
        if not re.fullmatch(r"[0-9]+", reg["insured"]):
            raise Rejected("参保人数须为非负整数。")
    if not _valid_phone(reg["phone"]):
        raise Rejected("请填写有效的办公座机或手机号码。")
    if reg["track"] not in ("I", "II"):
        raise Rejected("请选择申请轨道 I 或 II。")
    if any(not _present(m["name"]) or not _present(m["role"]) for m in form.get("team", [])):
        raise Rejected("请补全团队成员的姓名和分工，或移除未填写的成员。")
    if not reg["confirmed"]:
        raise Rejected("提交前请勾选本人确认。")


def _visible_form(raw, role):
    form = json.loads(raw)
    if role == "expert":
        form.pop("registration", None)
    else:
        # Old snapshots must remain readable without inventing confirmations.
        form.setdefault("registration", {})
    return form


def _meta(data):
    result = {k: _text(data[k], n) for k, n in METADATA.items() if k in data}
    if result.get("due"):
        try:
            date = dt.date.fromisoformat(result["due"])
            if date.isoformat() != result["due"]:
                raise ValueError()
        except ValueError:
            raise Rejected("请填写有效日期，格式为 YYYY-MM-DD。") from None
    for k in ("tech", "market"):
        if k in result and result[k] not in REPORTS:
            raise Rejected("请检查报告状态。")
    return result


def _scope(user):
    if not user or not user.get("id"):
        return "0", ()
    if user["role"] == "staff":
        return "revision>0", ()
    if user["role"] == "applicant":
        return "ownerId=?", (user["id"],)
    if user["role"] == "expert":
        return "revision>0 AND (expertId=? OR coExpertId=?)", (user["id"],user["id"])
    return "0", ()


def _find(db, project_id, user):
    if not isinstance(project_id, str) or len(project_id) > 128:
        return None
    clause, args = _scope(user)
    row = db.execute(f"SELECT * FROM projects WHERE id=? AND {clause}",
                     (project_id, *args)).fetchone()
    return dict(row) if row else None


def _clock(role):
    return {"applicant": ("publicVersion", "publicAt"),
            "staff": ("centerVersion", "updatedAt"), "expert": ("expertVersion", "expertAt")}[role]


def info(db, project_id, user):
    """Return minimal gate metadata or None. Check again within each transaction."""
    row = _find(db, project_id, user)
    if not row:
        return None
    version, _ = _clock(user["role"])
    return {"status": row["status"], "revision": row["revision"], "stage": row["stage"],
            "version": row[version], "ownerId": row["ownerId"]}


def access(db, project_id, user, write=False):
    """File-level visibility and sensitivity are further restricted by the file service."""
    row = info(db, project_id, user)
    if not row or not write:
        return row is not None
    if user["role"] == "applicant":
        return row["status"] in ("draft", "returned")
    return user["role"] == "staff" and row["status"] not in CLOSED


def _event(db, row, actor, now, kind, text, scope):
    db.execute("""INSERT INTO project_events(projectId,at,actorId,actor,role,kind,text,
                   stage,revision,version,scope) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
               (row["id"], now, actor["id"], actor["name"], actor["role"], kind, text,
                row["stage"], row["revision"], row["version"], scope))


def _timeline(db, row, user):
    # Filter at SQL level. No raw event IDs, reviewer IDs or hidden-event counters.
    role = user["role"]
    clauses = ["scope='public'"]
    args = [row["id"]]
    if role == "applicant":
        clauses.append("scope='draft'")
    elif role == "staff":
        clauses.append("scope IN ('review','internal','expert')")
    elif role == "expert":
        clauses.append("scope IN ('review','expert') AND actorId=?")
        args.append(user["id"])
    where = " OR ".join(clauses)
    records = db.execute(f"""SELECT at,actor,role,kind,text,stage,revision,scope
        FROM project_events WHERE projectId=? AND ({where}) ORDER BY seq""", args)
    events = []
    for record in records:
        event = dict(record)
        event["internal"] = event.pop("scope") in ("review", "internal", "expert")
        events.append(event)
    return events


def _view(db, row, user, detail=True):
    role = user["role"]
    version, updated = _clock(role)
    p = {k: row[k] for k in ("id", "status", "owner", "ownerId", "stage", "revision",
                              "createdAt", "request", *METADATA)}
    p["version"], p["updatedAt"] = row[version], row[updated]
    form = _visible_form(row["form" if role == "applicant" else "submitted"], role)
    p.update(form)
    p["stageName"] = STAGES[p["stage"] - 1]
    if role != "applicant":
        p.update({k: row[k] for k in ("grade", "review", "reviewer", "reviewedAt", "expertId")})
    if role=='staff':
        p['coExpertId']=row['coExpertId']
    if role=='expert':
        p.pop('ownerId',None)
        p['advisory']=user['id']==row['coExpertId']
        if p['advisory']:
            for k in ('grade','review','reviewer','reviewedAt','expertId'):p.pop(k,None)
            p['advised']=bool(db.execute("SELECT 1 FROM project_events WHERE projectId=? AND actorId=? AND revision=? AND scope='expert' AND kind='note'",(row['id'],user['id'],row['revision'])).fetchone())
    if detail:
        p["events"] = _timeline(db, row, user)
    return p


def _experts(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auth_users'").fetchone():
        return []
    return [dict(u) for u in db.execute("""SELECT id,name FROM auth_users
                     WHERE enabled=1 AND role='expert' ORDER BY name,id""")]


def _create(db, data, user, now):
    if user["role"] != "applicant":
        raise Rejected("请使用申报账号创建项目。", 403)
    key = secrets.token_hex(16)
    form = _form(data)
    db.execute("""INSERT INTO projects(id,ownerId,owner,stage,status,revision,version,
               publicVersion,expertVersion,createdAt,updatedAt,publicAt,expertAt,form)
               VALUES(?,?,?,1,'draft',0,1,1,1,?,?,?,?,?)""",
               (key, user["id"], user["name"], now, now, now, now, form))
    row = _find(db, key, user)
    _event(db, row, user, now, "create", "新建申报草稿", "draft")
    return row


def _change_text(row, changes):
    def fmt(k, v):
        if k in ("tech", "market"):
            return REPORTS[v]
        return v or "未设置"
    return "；".join(f"{LABELS[k]}由{fmt(k,row[k])}改为{fmt(k,v)}"
                    for k, v in changes.items() if k in METADATA and row[k] != v)


def _forbid():
    raise Rejected("当前身份不能执行这项操作。", 403)


def _need_open(row):
    if row["status"] not in OPEN:
        raise Rejected("当前状态不能执行这项操作，请先核对项目进度。", 409)


def _decision(db, row, data, actor, op, now):
    """Build the changes and their audience-specific log entries without partial writes."""
    role = actor["role"]
    applicant = role == "applicant"
    staff = role == "staff"
    changes, entries = {}, []
    if row["status"] in CLOSED:
        raise Rejected("项目已结束，仅可查阅。", 409)
    if op in ("save", "submit"):
        if not applicant:
            _forbid()
        if row["status"] not in ("draft", "returned"):
            raise Rejected("已提交的材料只能在退补后修改。", 409)
        if op == "save":
            saved = _form(data, json.loads(row["form"]))
            if row["form"] != saved:
                changes["form"] = saved
                entries.append(("draft", "保存申报草稿"))
        else:
            # The checkbox applies only to the saved version checked by _dispatch.
            # Never accept replacement fields from a submission request.
            snapshot = row["form"]
            if data.get("confirmSaved") is True:
                snapshot = _form({"registration":{"confirmed":True}}, json.loads(snapshot))
                changes["form"] = snapshot
            _check_form(json.loads(snapshot))
            revision = row["revision"] + 1
            changes.update(revision=revision, submitted=snapshot, request="",
                           status="submitted" if row["stage"] == 1 else "active")
            verb = "提交" if revision == 1 else "补交"
            reason = _text(data.get("text", ""), 4000)
            entries.append(("public", f"{verb}第 {revision} 版申报材料" + ("。"+reason if reason else "")))
    elif op == "message":
        if role not in ("staff", "applicant"):
            _forbid()
        if row["status"] == "draft":
            raise Rejected("提交项目后才能发送消息。", 409)
        entries.append(("public", _text(data.get("text", ""), 4000, True)))
    elif op == "note":
        if applicant:
            _forbid()
        entries.append(("internal" if staff else "expert", _text(data.get("text", ""), 8000, True)))
    elif op == "review":
        if applicant or (not staff and row["expertId"]!=actor["id"]):
            _forbid()
        _need_open(row)
        grade = _text(data.get("grade", ""), 12)
        if staff and row["expertId"]:
            raise Rejected("请等待获派专家提交复核，或先取消委派。",409)
        if grade not in GRADES:
            raise Rejected("请选择 A、B、C 或只做验证。")
        text = _text(data.get("text", ""), 4000, True)
        changes.update(grade=grade, review=text, reviewer=actor["name"], reviewedAt=now)
        entries.append(("review", f"人工复核第 {row['revision']} 版，{GRADES[grade]}。{text}"))
    elif not staff:
        _forbid()
    elif op == "request":
        _need_open(row)
        text = _text(data.get("text", ""), 4000, True)
        changes.update(status="returned", request=text, grade="", review="", reviewer="", reviewedAt="")
        entries.append(("public", text))
    elif op == "stop":
        text = _text(data.get("text", ""), 4000, True)
        changes.update(status="stopped", request="", next="", due="")
        entries.append(("public", text))
    elif op == "update":
        changes.update(_meta(data))
        diff = _change_text(row, changes)
        if diff:
            entries.append(("public", diff))
        if "expertId" in data:
            key = _text(data["expertId"], 128)
            if key != row["expertId"]:
                names = {u["id"]: u["name"] for u in _experts(db)}
                if key and key not in names:
                    raise Rejected("未找到可用的专家账号。")
                changes.update(expertId=key,grade="",review="",reviewer="",reviewedAt="")
                entries.append(("internal", "指定专家 " + names[key] if key else "取消专家委派"))
        if 'coExpertId' in data:
            second=_text(data['coExpertId'],128)
            if second!=row['coExpertId']:
                labels={e['id']:e['name'] for e in _experts(db)}
                if second and second not in labels:raise Rejected('请选择有效的协审专家')
                changes['coExpertId']=second
                entries.append(('internal','指定协审 '+labels[second] if second else '取消专家协审'))
        second=changes.get('coExpertId',row['coExpertId'])
        if second and second==changes.get('expertId',row['expertId']):
            raise Rejected('主审与协审须为不同人员')
    elif op == "advance":
        _need_open(row)
        if not row["grade"]:
            raise Rejected("请先对最新提交的材料完成人工复核，可选择只做验证。", 409)
        if row["stage"] >= 4 and (row["tech"] != "done" or row["market"] != "done"):
            raise Rejected("技术与市场报告均需交付后才能进入验收或办结。", 409)
        if row["stage"] == 5:
            changes.update(status="completed", next="", due="")
            action = "验收转化完成，项目已办结"
        else:
            changes.update(status="active", stage=row["stage"] + 1, node="", next="", due="")
            changes.update(_meta({k: data[k] for k in ("manager","node","next","due") if k in data}))
            action = "进入" + STAGES[row["stage"]]
        text = _text(data.get("text", ""), 4000)
        entries.append(("public", "。".join(filter(None, [action, text, _change_text(row, changes)]))))
    else:
        raise Rejected("未找到操作。", 404)
    return changes, entries


def _apply(db, row, changes, entries, actor, op, now):
    if not entries:
        return row
    audience = {kind for kind, _ in entries}
    old = row["version"]
    changes["version"] = old + 1
    if audience & {"draft", "public"}:
        changes.update(publicVersion=row["publicVersion"] + 1, publicAt=now)
    if audience != {"draft"}:
        changes.update(centerVersion=row["centerVersion"] + 1, updatedAt=now)
    if audience & {"public", "expert", "review"} or "expertId" in changes or "coExpertId" in changes:
        changes.update(expertVersion=row["expertVersion"] + 1, expertAt=now)
    # Only server field names enter this statement. Stale writers cannot replace
    # a later draft, merge a review onto another revision or advance twice.
    sets = ", ".join(k+"=?" for k in changes)
    result = db.execute(f"UPDATE projects SET {sets} WHERE id=? AND version=?",
                        (*changes.values(), row["id"], old))
    if not result.rowcount:
        raise Rejected("项目刚有更新，请重新查看后再操作。", 409)
    row.update(changes)
    if op == "submit":
        db.execute("""INSERT INTO project_revisions(projectId,revision,at,actorId,form)
                      VALUES(?,?,?,?,?)""",
                   (row["id"], row["revision"], now, actor["id"], row["submitted"]))
    for scope, text in entries:
        _event(db, row, actor, now, op, text, scope)
    return row


def _dispatch(db, op, data, user):
    role = user.get("role") if user else None
    if not user or not user.get("id") or role not in ("applicant", "staff", "expert"):
        raise Rejected("请先登录。", 401)
    if not isinstance(data, dict):
        raise Rejected("请核对请求格式。")
    if op == "list":
        where, args = _scope(user)
        _, clock = _clock(role)
        query = f"SELECT * FROM projects WHERE {where} ORDER BY {clock} DESC, id"
        result = {"projects": [_view(db, row, user, False) for row in db.execute(query, args)]}
        if role == "staff":
            result["experts"] = _experts(db)
        return result
    now = _now()
    if op == "create":
        row = _create(db, data, user, now)
    else:
        row = _find(db, data.get("id"), user)
        if not row:
            raise Rejected("找不到此项目或您没有访问权限。", 404)
        if op == "revisions":
            records = db.execute("""SELECT revision,at,form FROM project_revisions
                                    WHERE projectId=? ORDER BY revision DESC""", (row["id"],))
            return {"revisions": [dict(_visible_form(r["form"], role), revision=r["revision"], at=r["at"])
                                  for r in records]}
        if op != "get":
            version, _ = _clock(role)
            if type(data.get("version")) is not int or data["version"] != row[version]:
                raise Rejected("项目刚有更新，请重新查看后再操作。", 409)
            changes, entries = _decision(db, row, data, user, op, now)
            row = _apply(db, row, changes, entries, user, op, now)
    return {"project": _view(db, row, user)}


def handle(db: sqlite3.Connection, path: str, data: dict, user: dict) -> tuple[int, dict]:
    """Routes are POST /api/projects/<action>, actor supplied from the session."""
    if not path.startswith(BASE):
        return 404, {"error": "未找到操作。"}
    try:
        return 200, _dispatch(db, path[len(BASE):], data, user)
    except Rejected as exc:
        return exc.status, {"error": str(exc)}
