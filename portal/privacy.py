"""Private trial consent and data lifecycle, limited to the trial database.

The caller opens a transaction, runs guard BEFORE authentication, removes the
transport fields 'consent' and 'transfer' before passing the input to
identity.handle(), and calls record() on successful /api/auth/phone in the
same transaction. Call expire() at startup and periodically. Times are Unix
seconds. 'remote' describes the transport as observed by the server, never
an IP-derived location or a client-selected flag.

Deletion is an application-level transaction in the live database. It cannot
delete independent backups, exported copies, or records held by a provider.
"""
from contextlib import contextmanager
import re

import identity

VERSION = "trial-2026-12-v2"
RETENTION = 30 * 86400
_PHONE = re.compile(r"p:[a-f0-9]{64}")


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS trial_consent(
        uid TEXT NOT NULL REFERENCES auth_users(id) ON DELETE CASCADE,
        version TEXT NOT NULL,
        region TEXT NOT NULL CHECK(region IN ('local','remote')),
        transfer INTEGER NOT NULL CHECK(transfer IN (0,1)),
        first_at INTEGER NOT NULL, last_at INTEGER NOT NULL,
        PRIMARY KEY(uid,version,region)
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS trial_last_login ON trial_consent(last_at,uid)")


def _phone_login(db, uid, *, active=True):
    row = db.execute("SELECT login, enabled FROM auth_users WHERE id=? AND role='applicant'",
                     (uid,)).fetchone()
    if not row or (active and row[1] != 1) or not _PHONE.fullmatch(row[0]):
        return None
    return row[0]


def record(db, user, remote, now):
    """Record the first and latest consent per version and route, not the phone."""
    if (not user or user.get("role") != "applicant" or
            not _phone_login(db, user.get("id"))):
        raise ValueError("仅限已验证的申报人手机账号")
    stamp = int(now)
    db.execute("""INSERT INTO trial_consent(uid,version,region,transfer,first_at,last_at)
                  VALUES(?,?,?,?,?,?)
                  ON CONFLICT(uid,version,region) DO UPDATE SET
                  last_at=MAX(trial_consent.last_at,excluded.last_at)""",
               (user["id"], VERSION, "remote" if remote else "local", 0,  # Only the privacy policy was accepted. Never infer a separate consent.
                stamp, stamp))


@contextmanager
def _atomic(db):
    # Leave the outer commit to server.call. A failure cannot partly delete a project.
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    db.execute("SAVEPOINT trial_erasure")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK TO trial_erasure")
        raise
    finally:
        db.execute("RELEASE trial_erasure")


def _erase(db, uid, login):
    # Never trust submitted ids. Staff-uploaded reports and other readers' chats on
    # these projects must also disappear. Delete dependants before their parents.
    owners = "(SELECT id FROM projects WHERE ownerId=?)"
    for table, key in (("portfolio_history", "pid"), ("portfolio", "pid"),
                       ("project_events", "projectId"), ("project_revisions", "projectId"),
                       ("files", "pid"), ("permits", "pid")):
        db.execute(f"DELETE FROM {table} WHERE {key} IN {owners}", (uid,))
    for table in ("mem", "audit"):
        db.execute(f"DELETE FROM {table} WHERE uid=? OR pid IN {owners}", (uid, uid))
    db.execute("DELETE FROM projects WHERE ownerId=?", (uid,))
    db.execute("DELETE FROM auth_codes WHERE phone_id=?", (login,))
    # Leave the shared 24h anti-abuse counters intact. Withdrawal must not reset
    # the SMS quota. There is no plaintext phone or code in auth_events.
    for table in ("auth_sessions", "auth_profiles", "trial_consent"):
        db.execute(f"DELETE FROM {table} WHERE uid=?", (uid,))
    removed = db.execute("""DELETE FROM auth_users
                            WHERE id=? AND role='applicant' AND login=?""", (uid, login))
    if removed.rowcount != 1:
        raise RuntimeError("资料已变化，撤回未完成")


def expire(db, now):
    """Remove only phone accounts recorded here whose latest login is >=30 days old."""
    cutoff = int(now) - RETENTION
    deleted = 0
    with _atomic(db):
        rows = db.execute("""SELECT uid FROM trial_consent GROUP BY uid
                             HAVING MAX(last_at)<=?""", (cutoff,)).fetchall()
        for (uid,) in rows:
            login = _phone_login(db, uid, active=False)
            if login:
                _erase(db, uid, login)
                deleted += 1
    return deleted


def guard(db, path, d, token, remote, now):
    """Return a terminal (status, response, cookie) or None to continue."""
    if path in ("/api/auth/send", "/api/auth/phone"):
        if isinstance(d, dict) and d.get("consent") == "trial-2026-12-v1":
            return 403, {"error": "隐私政策已更新，请刷新页面后重新勾选"}, None
        if not isinstance(d, dict) or d.get("consent") != VERSION:
            return 403, {"error": "请先阅读并同意隐私政策"}, None
        return None
    if path != "/api/auth/withdraw":
        return None
    with _atomic(db):
        actor = identity.user(db, token)
        if not actor:
            return 401, {"error": "请先登录"}, None
        uid = actor["id"]
        login = _phone_login(db, uid)
        if not login:
            return 403, {"error": "仅本人手机申报账号可撤回"}, None
        if (not isinstance(d, dict) or d.get("confirm") is not True or
                d.get("_actor", uid) != uid or any(k in d for k in ("uid", "id", "userId", "phone"))):
            return 400, {"error": "请确认撤回并删除本人的体验资料"}, None
        _erase(db, uid, login)
    return 200, {"ok": True}, ""
