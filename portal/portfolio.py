"""Independent, opt-in portfolio snapshots. No projection of an application or its files.

All actions are POST to /api/portfolio/<action>. The private input id always refers to a
project. The response item.id is a separate, unguessable publication identifier.
The caller owns the transaction, authentication, CSRF guard and sqlite3.Row factory.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import time
import unicodedata

import projects


BASE = "/api/portfolio/"
FIELDS = {"title": 160, "field": 120, "summary": 1200,
          "titleEn": 240, "fieldEn": 180, "summaryEn": 2400}
PERSON = {"name": 80, "role": 100, "nameEn": 120, "roleEn": 160}
# Reduce accidental disclosure in free text. A reviewer still approves the complete snapshot.
SENSITIVE = re.compile(
    r"[a-f0-9]{32}|(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)\d{17}[\dx](?!\d)"
    r"|[\w.+-]+@[\w.-]+\.\w{2,}|(?:https?://|data:|javascript:)|<[/!]?[a-z][^>]*>",
    re.I,
)


def init(db: sqlite3.Connection):
    db.execute("""CREATE TABLE IF NOT EXISTS portfolio (
        pid TEXT PRIMARY KEY REFERENCES projects(id), publicId TEXT NOT NULL UNIQUE,
        proposer TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>=1),
        state TEXT NOT NULL CHECK(state IN ('pending','live','withdrawn')),
        snapshot TEXT NOT NULL, changedNs INTEGER NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS portfolio_state ON portfolio(state,changedNs DESC)")
    # Keep actor, consent and content fingerprint for each transition, not copies of private files.
    db.execute("""CREATE TABLE IF NOT EXISTS portfolio_history (
        pid TEXT NOT NULL REFERENCES projects(id), version INTEGER NOT NULL,
        actor TEXT NOT NULL, action TEXT NOT NULL, consent INTEGER NOT NULL,
        sha256 TEXT NOT NULL, atNs INTEGER NOT NULL, PRIMARY KEY(pid,version))""")


def _field(raw, limit, required=False):
    if not isinstance(raw, str):
        raise projects.Rejected("请使用纯文本。")
    text = raw.strip()
    if required and not text:
        raise projects.Rejected("请补全公开标题、简介和已列成员的姓名与分工。")
    if len(text) > limit:
        raise projects.Rejected(f"请将公开字段控制在 {limit} 个字以内。")
    if any(ch not in "\n\t\r" and unicodedata.category(ch) in ("Cc", "Cs", "Cf") for ch in text):
        raise projects.Rejected("请移除不可见控制符。")
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    if SENSITIVE.search(compact):
        raise projects.Rejected("请移除联系方式、证件号、内部标识、链接或网页代码。")
    return text


def _snapshot(d):
    out = {k: _field(d.get(k, ""), n, k in ("summary", "title")) for k, n in FIELDS.items()}
    team = d.get("team", [])
    if not isinstance(team, list) or len(team) > 50:
        raise projects.Rejected("请核对公开团队名单，最多 50 人。")
    out["team"] = []
    for person in team:
        if not isinstance(person, dict):
            raise projects.Rejected("请核对公开团队成员。")
        out["team"].append({k: _field(person.get(k, ""), n, k in ("name", "role"))
                            for k, n in PERSON.items()})
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def _item(row, private=False):
    # Enforce the whitelist again on output, including archived/reloaded database rows.
    data = json.loads(row["snapshot"])
    item = {"id": row["publicId"], **{k: data.get(k, "") for k in FIELDS}}
    item["team"] = [{k: m.get(k, "") for k in PERSON} for m in data.get("team", [])]
    if private:
        item.update(state=row["state"], version=row["version"])
    return item


def _dispatch(db, op, d, u):
    if not isinstance(d, dict):
        raise projects.Rejected("请核对请求格式。")
    if op == "list":
        rows = db.execute("""SELECT b.publicId,b.snapshot FROM portfolio b
            INNER JOIN projects p ON p.id=b.pid AND p.ownerId=b.proposer
            WHERE b.state='live' AND p.revision>0 AND p.stage=5 AND p.status='completed' ORDER BY b.changedNs DESC,b.publicId""")
        return {"items": [_item(x) for x in rows]}
    if op not in ("get", "propose", "publish", "withdraw"):
        raise projects.Rejected("未找到操作。", 404)
    if not u or not u.get("id"):
        raise projects.Rejected("请先登录。", 401)
    if u.get("role") not in ("staff", "applicant"):
        raise projects.Rejected("没有此项权限。", 403)
    pid = d.get("id")
    info = projects.info(db, pid, u)
    if not info:
        raise projects.Rejected("未找到项目。", 404)
    owner = u["role"] == "applicant" and info["ownerId"] == u["id"]
    staff = u["role"] == "staff"
    if not owner and not staff:
        raise projects.Rejected("未找到项目。", 404)
    old = db.execute("SELECT * FROM portfolio WHERE pid=?", (pid,)).fetchone()
    if op == "get":
        return {"item": _item(old, private=True) if old else None}
    now = time.time_ns()
    version = old["version"] + 1 if old else 1
    if op in ('propose','publish') and (info['stage']!=5 or info['status']!='completed'):
        raise projects.Rejected('仅限已完成第五阶段验收的项目申请公开。',409)
    if op == "propose":
        if not owner:
            raise projects.Rejected("仅申报人可提交公开内容。", 403)
        if info["revision"] < 1:
            raise projects.Rejected("请先提交项目申报。", 409)
        if d.get("consent") is not True:
            raise projects.Rejected("请先确认有权公开所填信息，并同意发布。")
        if "version" in d and (type(d["version"]) is not int or d["version"] != version - 1):
            raise projects.Rejected("公开稿已更新，请刷新后再提交。", 409)
        snapshot = _snapshot(d)
        # A revised proposal is a new consent. The old copy cannot remain visible or
        # inherit an earlier approval. Its public identifier is retired on replacement.
        db.execute("""INSERT INTO portfolio(pid,publicId,proposer,version,state,snapshot,changedNs)
            VALUES(?,?,?,?,'pending',?,?)
            ON CONFLICT(pid) DO UPDATE SET publicId=excluded.publicId,proposer=excluded.proposer,
            version=excluded.version,state='pending',snapshot=excluded.snapshot,changedNs=excluded.changedNs""",
                   (pid, secrets.token_urlsafe(18), u["id"], version, snapshot, now))
    else:
        if op == "publish" and not staff:
            raise projects.Rejected("仅中心经办人可批准发布。", 403)
        if not old:
            raise projects.Rejected("尚未提交公开稿。", 404)
        if op == "publish":
            if (old["proposer"] != info["ownerId"] or old["state"] != "pending" or
                    type(d.get("version")) is not int or d["version"] != old["version"]):
                raise projects.Rejected("稿件已变更或撤回，请刷新后重新核对。", 409)
            state = "live"
        else:
            if old["state"] == "withdrawn":
                return {"item": _item(old, private=True)}
            # Withdrawal deliberately ignores a stale UI version. Revocation must always work.
            state = "withdrawn"
        snapshot = old["snapshot"]
        changed = db.execute("""UPDATE portfolio SET version=?,state=?,changedNs=?
            WHERE pid=? AND version=? AND state=?""", (version, state, now, pid, old["version"], old["state"]))
        if changed.rowcount != 1:
            raise projects.Rejected("稿件已变更，请刷新后重试。", 409)
    db.execute("""INSERT INTO portfolio_history(pid,version,actor,action,consent,sha256,atNs)
        VALUES(?,?,?,?,?,?,?)""", (pid, version, u["id"], op, int(op == "propose"),
                                 hashlib.sha256(snapshot.encode("utf-8")).hexdigest(), now))
    current = db.execute("SELECT * FROM portfolio WHERE pid=?", (pid,)).fetchone()
    return {"item": _item(current, private=True)}


def handle(db, path, d, u):
    if not path.startswith(BASE):
        return 404, {"error": "未找到操作。"}
    try:
        return 200, _dispatch(db, path[len(BASE):], d, u)
    except projects.Rejected as exc:
        return exc.status, {"error": str(exc)}
