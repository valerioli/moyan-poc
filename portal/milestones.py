"""Project-specific service milestones, separate from the five approval stages.

The route authenticates the actor first and wraps handle() in BEGIN IMMEDIATE.
Read with {id}. Replace the ordered set with {id, version, nodes:[...]}. The
version is the staff project clock, not an applicant's draft clock. No client
identifiers, authors or completion times are accepted for new milestones.
"""
from __future__ import annotations

import datetime
import json
import secrets
import unicodedata

import projects

MAX_NODES = 32
KEYS = {"diligence", "registration", "sample", "testing", "pilot", "industrial",
        "demo", "contest", ""}
FIELDS = {"id", "title", "key", "owner", "due", "note", "done", "doneAt"}


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS project_milestones (
        projectId TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL, actor TEXT NOT NULL, at TEXT NOT NULL,
        nodes TEXT NOT NULL, PRIMARY KEY(projectId,seq)
    )""")


def _latest(db, pid):
    record = db.execute("""SELECT seq,nodes FROM project_milestones
        WHERE projectId=? ORDER BY seq DESC LIMIT 1""", (pid,)).fetchone()
    if record is None:
        return 0, []
    return record["seq"], json.loads(record["nodes"])


def _summary(nodes, status):
    unfinished = [n for n in nodes if not n["done"]]
    closed = status in projects.CLOSED
    current = unfinished[0] if unfinished and not closed else {}
    today = projects._now()[:10]
    return {"total": len(nodes), "done": len(nodes)-len(unfinished),
            "next": current.get("title", ""), "key": current.get("key", ""),
            "owner": current.get("owner", ""), "due": current.get("due", ""),
            "late": not closed and any(n["due"] and n["due"] < today for n in unfinished)}


def summary(db, project_id):
    """For rows already scoped by projects.handle only. Not a public endpoint."""
    row = db.execute("""SELECT p.status, m.nodes FROM projects p
        LEFT JOIN project_milestones m ON p.id=m.projectId
        WHERE p.id=? ORDER BY m.seq DESC LIMIT 1""", (project_id,)).fetchone()
    if row is None:
        return _summary([], "draft")
    return _summary(json.loads(row["nodes"] or "[]"), row["status"])


def _text(value, limit):
    if not isinstance(value, str) or len(value)>limit or any(
            unicodedata.category(c) in ("Cc","Cs","Cf") for c in value):
        raise ValueError("请检查节点字段长度和格式")
    return value.strip()


def _clean(raw, previous, now):
    if not isinstance(raw,list) or len(raw)>MAX_NODES:
        raise ValueError("每个项目最多设置 32 个服务节点")
    prior = {item["id"]: item for item in previous}
    used = set()
    nodes = []
    for item in raw:
        if not isinstance(item,dict) or set(item)-FIELDS:
            raise ValueError("请检查服务节点内容")
        key = _text(item.get("key",""), 20)
        uid = _text(item.get("id",""), 40)
        if uid and (uid in used or uid not in prior):
            raise ValueError("节点来源无效或重复，请重新载入")
        uid = uid or secrets.token_hex(12)
        used.add(uid)
        title = _text(item.get("title",""), 80)
        owner = _text(item.get("owner",""), 50)
        note = _text(item.get("note",""), 240)
        due = _text(item.get("due",""), 10)
        done = item.get("done",False)
        if not title or key not in KEYS or type(done) is not bool:
            raise ValueError("请检查服务节点名称和状态")
        if due:
            try:
                if datetime.date.fromisoformat(due).isoformat()!=due:
                    raise ValueError
            except ValueError:
                raise ValueError("请填写有效的节点日期") from None
        original = prior.get(uid, {})
        when = (original.get("doneAt") or now) if done else ""
        nodes.append({"id":uid,"title":title,"key":key,"owner":owner,"due":due,
                      "note":note,"done":done,"doneAt":when})
    return nodes


def _change_log(before, after):
    old, new = ({n["id"]:n for n in group} for group in (before,after))
    events = []
    verbs = {"新增":[], "移除":[], "完成":[], "重开":[], "调整":[]}
    for k, n in new.items():
        if k not in old:
            verbs["新增"].append(n["title"])
        elif n["done"] != old[k]["done"]:
            verbs["完成" if n["done"] else "重开"].append(n["title"])
        elif n != old[k]:
            verbs["调整"].append(n["title"])
    for k, n in old.items():
        if k not in new:
            verbs["移除"].append(n["title"])
    for verb, names in verbs.items():
        if names:
            events.append(verb+"、".join(names[:2])+(f"等 {len(names)} 项" if len(names)>2 else ""))
    if [k for k in old if k in new] != [k for k in new if k in old]:
        events.append("已调整顺序")
    return "服务节点 · "+"；".join(events)


def handle(db, d, u):
    if not isinstance(d,dict):
        raise ValueError("请检查服务节点内容")
    pid=d.get("id")
    project=projects._find(db,pid,u)
    if not project:
        raise PermissionError("没有访问权限")
    allowed = u["role"]=="staff" and project["status"] not in projects.CLOSED
    clock, when = projects._clock(u["role"])
    seq, nodes = _latest(db,pid)
    event = None
    if "nodes" in d:
        if not allowed:
            raise PermissionError("仅中心可编辑在办项目的服务节点")
        if type(d.get("version")) is not int or d["version"]!=project[clock]:
            raise ValueError("项目已有更新，请重新载入后再保存")
        now = projects._now()
        replacement = _clean(d["nodes"], nodes, now)
        if replacement != nodes:
            log = _change_log(nodes, replacement)
            try:
                projects._apply(db, project, {}, [("public", log)], u, "nodes", now)
            except projects.Rejected as exc:
                raise ValueError("项目已有更新，请重新载入后再保存") from exc
            nodes = replacement
            db.execute("""INSERT INTO project_milestones(projectId,seq,actor,at,nodes)
                          VALUES(?,?,?,?,?)""", (pid,seq+1,u["id"],now,
                          json.dumps(nodes, ensure_ascii=False, separators=(",",":"))))
            event={"at":now, "actor":u["name"], "role":u["role"], "kind":"nodes",
                   "text":log,"stage":project["stage"],"revision":project["revision"],
                   "internal":False}
    return {"nodes":nodes,"version":project[clock],"updatedAt":project[when],
            "summary":_summary(nodes,project["status"]),"editable":allowed,"event":event}
