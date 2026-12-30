"""Portal identity. Requires Python 3.13, sqlite3.Row and BEGIN IMMEDIATE.

The caller owns the transaction. Commit normal responses including denials to
retain throttles and code attempts. Roll back exceptions. Only accept JSON
POST from the portal's own origin (GET is allowed for /me). Use the trusted
client address, not an unchecked forwarding header. Deliver tokens in a
host-only, HttpOnly, SameSite cookie, Secure over HTTPS, max-age 43200.

MEMBRANE_ACCOUNT_REGISTRATION=0 closes independent account signup. It neither
silently registers unverified phones nor turns off existing account login.
For real SMS, set MEMBRANE_SMS_ENABLED=1 and supply these variables separately:
MEMBRANE_SMS_ACCESS_KEY_ID and MEMBRANE_SMS_ACCESS_KEY_SECRET (RAM SendSms),
MEMBRANE_SMS_SIGN_NAME and MEMBRANE_SMS_TEMPLATE_CODE (approved, variable
'code', 5 minutes). Back up the unique MEMBRANE_PHONE_KEY (>=32 random
characters, never rotate in place). It indexes verified phones without storing
the number and must remain available even if SMS dispatch is paused.
MEMBRANE_SMS_DAILY_LIMIT may lower the rolling 24h limit. For the
provider selected via MEMBRANE_SMS_PROVIDER=pnvs the default and hard cap
are 20 attempts per database. Legacy SendSms uses 50. See pnvs.py. A value
outside 1 to 50 disables dispatch. Every network attempt consumes one slot.

Official endpoint and request format:
https://help.aliyun.com/zh/sms/developer-reference/api-dysmsapi-2017-05-25-sendsms
https://help.aliyun.com/zh/sdk/product-overview/v3-request-structure-and-signature
"""
import argparse
import getpass
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import sqlite3
import sys
import time
import unicodedata
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

import pnvs

SESSION_SECONDS = 12 * 60 * 60
OTP_SECONDS = 300
ACCOUNT = re.compile(r"[a-zA-Z][a-zA-Z0-9._-]{3,31}")
PHONE = re.compile(r"1[3-9][0-9]{9}")
CODE = re.compile(r"[0-9]{6}")
HOST = "dysmsapi.aliyuncs.com"
SMS_SETTINGS = ("ACCESS_KEY_ID", "ACCESS_KEY_SECRET", "SIGN_NAME", "TEMPLATE_CODE")


def init(db):
    statements = (
        """CREATE TABLE IF NOT EXISTS auth_users(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, login TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL CHECK(role IN ('applicant','staff','expert')),
            enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
            salt BLOB NOT NULL, verifier BLOB NOT NULL, created INTEGER NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS auth_profiles(
            uid TEXT PRIMARY KEY REFERENCES auth_users(id) ON DELETE CASCADE,
            name TEXT NOT NULL, org TEXT NOT NULL, job TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS auth_sessions(
            token_hash BLOB PRIMARY KEY, uid TEXT NOT NULL REFERENCES auth_users(id) ON DELETE CASCADE,
            role TEXT NOT NULL, expires INTEGER NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS auth_sessions_user ON auth_sessions(uid,expires)",
        """CREATE TRIGGER IF NOT EXISTS auth_invalidate
          AFTER UPDATE OF role,enabled,verifier,login ON auth_users
          BEGIN DELETE FROM auth_sessions WHERE uid=OLD.id; END""",
        """CREATE TABLE IF NOT EXISTS auth_codes(
            phone_id TEXT PRIMARY KEY, purpose TEXT NOT NULL, nonce BLOB NOT NULL,
            verifier BLOB NOT NULL, expires INTEGER NOT NULL, attempts INTEGER NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS auth_events(bucket BLOB NOT NULL, ts INTEGER NOT NULL)""",
        "CREATE INDEX IF NOT EXISTS auth_events_by_time ON auth_events(ts)",
        "CREATE INDEX IF NOT EXISTS auth_events_by_bucket ON auth_events(bucket,ts)",
        "CREATE TABLE IF NOT EXISTS auth_key_check(id INTEGER PRIMARY KEY, tag BLOB NOT NULL)",
    )
    for statement in statements:
        db.execute(statement)


def _digest(s):
    return hashlib.sha256(s.encode("utf-8")).digest()


def _password(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=3,
                          dklen=32, maxmem=64 * 1024 * 1024)


def _field(data, key, limit=128):
    value = data.get(key)
    if not isinstance(value, str) or len(value) > limit:
        return ""
    if any(unicodedata.category(c) in ("Cc", "Cs", "Cf") for c in value):
        return ""
    return value if key == "password" else value.strip()


def _valid_name_password(name, password, *, experience=False):
    if not (1 <= len(name) <= 40):
        return "请填 1 至 40 字的姓名"
    minimum = 6 if experience else 10
    if not (minimum <= len(password) <= 128 and password.strip()):
        return f"请设置 {minimum} 至 128 个字符的密码"
    return None


def _phone_key(db):
    key = os.getenv("MEMBRANE_PHONE_KEY", "").strip().encode()
    if len(key) < 32:
        return None
    known = db.execute("SELECT tag FROM auth_key_check WHERE id=1").fetchone()
    if known and not hmac.compare_digest(known[0], hmac.digest(key, b"key check v1", "sha256")):
        return None
    return key


def _phone_login(key, phone):
    return "p:" + hmac.new(key, b"phone:" + phone.encode(), "sha256").hexdigest()


def _using_pnvs():
    return os.getenv("MEMBRANE_SMS_PROVIDER") == "pnvs"


def _number(value):
    # Preserve the legacy provider's strict 11-digit input contract.
    if _using_pnvs() and re.fullmatch(r"\+86 ?1[3-9][0-9]{9}", value):
        return value[-11:]
    return value


def _daily_limit():
    cap = 20 if _using_pnvs() else 50
    raw = os.getenv("MEMBRANE_SMS_DAILY_LIMIT", str(cap))
    if re.fullmatch(r"[1-9][0-9]?", raw) and int(raw) <= 50:
        return min(cap, int(raw))
    return 0


def _can_send(key):
    if not key or not _daily_limit() or os.getenv("MEMBRANE_SMS_ENABLED") != "1":
        return False
    if _using_pnvs():
        return pnvs.configured()
    return (os.getenv("MEMBRANE_SMS_PROVIDER", "dysms") == "dysms" and
            all(os.getenv("MEMBRANE_SMS_" + k, "").strip() for k in SMS_SETTINGS))


def _send_aliyun(phone, code):
    """Submit exactly once. No redirects, no retries, no phone numbers in logs."""
    access_id, secret, sign, template = [
        os.environ["MEMBRANE_SMS_" + k].strip() for k in SMS_SETTINGS]
    params = {"PhoneNumbers": phone, "SignName": sign, "TemplateCode": template,
              "TemplateParam": json.dumps({"code": code}, separators=(",", ":"))}
    result = _rpc(HOST, "SendSms", params, access_id, secret)
    return result.get("Code") == "OK"


def _rpc(host, action, params, access_id, secret):
    """Both Alibaba RPC endpoints require query parameters, even for POST."""
    query = urlencode(sorted(params.items()), quote_via=quote, safe="~")
    payload_hash = hashlib.sha256(b"").hexdigest()
    headers = {"host": host, "x-acs-action": action, "x-acs-version": "2017-05-25",
               "x-acs-date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "x-acs-signature-nonce": secrets.token_hex(16),
               "x-acs-content-sha256": payload_hash}
    signed = ";".join(sorted(headers))
    canonical = "".join(f"{key}:{headers[key]}\n" for key in sorted(headers))
    request = "\n".join(["POST", "/", query, canonical, signed, payload_hash])
    algorithm = "ACS3-HMAC-SHA256"
    to_sign = algorithm + "\n" + _digest(request).hex()
    signature = hmac.new(secret.encode(), to_sign.encode(), "sha256").hexdigest()
    headers["Authorization"] = (f"{algorithm} Credential={access_id},"
                                f"SignedHeaders={signed},Signature={signature}")
    headers["Accept"] = "application/json"
    conn = http.client.HTTPSConnection(host, timeout=4)
    try:
        conn.request("POST", "/?" + query, body=b"", headers=headers)
        response = conn.getresponse()
        if response.status == 403 and host == pnvs.HOST:
            rejected = json.loads(response.read(16384))
            if isinstance(rejected, dict) and rejected.get("Code") == "Forbidden.NoPermission":
                raise pnvs.PermissionDenied()
            return {}
        if response.status != 200:
            return {}
        result = json.loads(response.read(16384))
        return result if isinstance(result, dict) else {}
    finally:
        conn.close()


def _failure(status, reason, **extra):
    return status, {"error": reason, **extra}, None


def _throttle(db, now, *limits):
    """Sliding windows. No IP, username, phone or code in event rows."""
    blocked = 0
    for bucket, count, seconds in limits:
        rows = db.execute("SELECT count(*),min(ts) FROM auth_events WHERE bucket=? AND ts>?",
                          (_digest(bucket), now - seconds)).fetchone()
        if rows[0] >= count:
            blocked = max(blocked, rows[1] + seconds - now)
    if blocked > 0:
        return _failure(429, f"操作太频繁，请 {blocked} 秒后再试", retryAfter=blocked)
    return None


def _record(db, now, *buckets):
    db.executemany("INSERT INTO auth_events VALUES(?,?)",
                   [(_digest(bucket), now) for bucket in buckets])


def _proof(key, phone_id, purpose, nonce, code):
    msg = f"code:{phone_id}:{purpose}:{code}:".encode() + nonce
    return hmac.digest(key, msg, "sha256")


def _request_code(db, phone, purpose, ip, key, now):
    if not _can_send(key):
        return _failure(503, "短信服务暂未开通，请使用账号和密码")
    if not PHONE.fullmatch(phone) or purpose not in ("login", "register"):
        return _failure(400, "请填写正确的 11 位手机号并选择登录或注册")
    phone_id = _phone_login(key, phone)
    bucket = "sms:" + phone_id
    blocked = _throttle(db, now, (bucket, 1, 60), (bucket, 5, 3600), (bucket, 8, 86400),
                        ("sms-ip:" + ip, 10, 600), ("sms-total", _daily_limit(), 86400))
    if blocked:
        return blocked
    _record(db, now, bucket, "sms-ip:" + ip, "sms-total")
    nonce = secrets.token_bytes(16)
    try:
        if _using_pnvs():
            # A timeout leaves provider state uncertain. Never allow the old intent
            # to use a replacement provider code that might have reached the user.
            db.execute("DELETE FROM auth_codes WHERE phone_id=?", (phone_id,))
            ok = pnvs.send(_rpc, phone, purpose, nonce)
            binding = pnvs.context(purpose)
        else:
            binding = f"{secrets.randbelow(1_000_000):06d}"
            ok = _send_aliyun(phone, binding)
    except pnvs.PermissionDenied:
        return _failure(503, "短信服务授权异常，请联系项目组")
    except (OSError, http.client.HTTPException, ValueError, KeyError, pnvs.Unavailable):
        ok = False
    if not ok:
        return _failure(503, "短信服务未确认受理，请稍后再试", retryAfter=60)
    db.execute("INSERT OR IGNORE INTO auth_key_check VALUES(1,?)",
               (hmac.digest(key, b"key check v1", "sha256"),))
    db.execute("INSERT OR REPLACE INTO auth_codes VALUES(?,?,?,?,?,?)",
               (phone_id, purpose, nonce, _proof(key, phone_id, purpose, nonce, binding),
                now + OTP_SECONDS, 5))
    return 200, {"ok": True, "retryAfter": 60}, None


def _consume(db, key, phone_id, purpose, code, now, phone):
    entry = db.execute("SELECT * FROM auth_codes WHERE phone_id=? AND purpose=? AND expires>?",
                       (phone_id, purpose, now)).fetchone()
    if not entry:
        return False
    remote = _using_pnvs()
    binding = pnvs.context(purpose) if remote else code
    valid = CODE.fullmatch(code) and hmac.compare_digest(
        _proof(key, phone_id, purpose, entry["nonce"], binding), entry["verifier"])
    if valid and remote:
        try:
            valid = pnvs.verify(_rpc, phone, purpose, entry["nonce"], code)
        except pnvs.PermissionDenied:
            db.execute("DELETE FROM auth_codes WHERE phone_id=?", (phone_id,))
            raise
        except (OSError, http.client.HTTPException, ValueError, KeyError, pnvs.Unavailable):
            db.execute("DELETE FROM auth_codes WHERE phone_id=?", (phone_id,))
            raise pnvs.Unavailable() from None
        if int(time.time()) >= entry["expires"]:
            valid = False
    if valid or entry["attempts"] <= 1:
        db.execute("DELETE FROM auth_codes WHERE phone_id=?", (phone_id,))
    else:
        db.execute("UPDATE auth_codes SET attempts=attempts-1 WHERE phone_id=?", (phone_id,))
    return bool(valid)


def user(db, token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    row = db.execute("""SELECT u.id,u.name,u.role FROM auth_sessions s
        JOIN auth_users u ON s.uid=u.id AND s.role=u.role
        WHERE s.token_hash=? AND s.expires>? AND u.enabled=1""",
                     (_digest(token), int(time.time()))).fetchone()
    return dict(row) if row else None


def _revoke(db, token):
    if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        db.execute("DELETE FROM auth_sessions WHERE token_hash=?", (_digest(token),))


def _issue(db, identity, old, now):
    _revoke(db, old)
    token = secrets.token_urlsafe(32)
    uid = identity["id"]
    db.execute("""DELETE FROM auth_sessions WHERE uid=? AND rowid NOT IN (
        SELECT rowid FROM auth_sessions WHERE uid=? ORDER BY expires DESC,rowid DESC LIMIT 4)""",
               (uid, uid))
    db.execute("INSERT INTO auth_sessions VALUES(?,?,?,?)",
               (_digest(token), uid, identity["role"], now + SESSION_SECONDS))
    return 200, {"user": {k: identity[k] for k in ("id", "name", "role")}}, token


def _create(db, login, name, role, password, now):
    uid = secrets.token_hex(16)
    salt = secrets.token_bytes(16)
    db.execute("""INSERT INTO auth_users(id,name,login,role,salt,verifier,created)
                   VALUES(?,?,?,?,?,?,?)""",
               (uid, name, login, role, salt, _password(password, salt), now))
    return {"id": uid, "name": name, "role": role}


def _allow_independent():
    return os.getenv("MEMBRANE_ACCOUNT_REGISTRATION", "1") == "1"

def _register(db, data, token, ip, now):
    name = _field(data, "name")
    password = _field(data, "password")
    invalid = _valid_name_password(name, password)
    if invalid:
        return _failure(400, invalid)
    account = _field(data, "account", 32)
    phone = _number(_field(data, "phone", 16))
    by_phone = bool(phone or data.get("code") or data.get("phone"))
    if by_phone:
        if not PHONE.fullmatch(phone) or account:
            return _failure(400, "手机注册请只填 11 位手机号和验证码")
        key = _phone_key(db)
        if not _can_send(key):
            return _failure(503, "短信服务暂未开通")
    else:
        if not _allow_independent():
            return _failure(403, "独立账号注册已关闭")
        if not ACCOUNT.fullmatch(account):
            return _failure(400, "账号以英文字母开头，限 4 至 32 位字母、数字、点、下划线或短横线")
    bucket = "register:" + ip
    blocked = _throttle(db, now, (bucket, 20, 3600))
    if blocked:
        return blocked
    _record(db, now, bucket)
    if by_phone:
        login = _phone_login(key, phone)
        if not _consume(db, key, login, "register", _field(data, "code", 6), now, phone):
            return _failure(401, "验证码错误或已失效")
    else:
        login = "a:" + account.lower()
    if db.execute("SELECT 1 FROM auth_users WHERE login=?", (login,)).fetchone():
        return _failure(409, "该手机号已注册，请登录" if by_phone else "账号已被使用，请换一个或登录")
    identity = _create(db, login, name, "applicant", password, now)
    return _issue(db, identity, token, now)


DEFAULT_CONTACT = "项目联系人"
PROFILE_LIMITS = {"name": 40, "org": 200, "job": 100}


def _with_profile(db, person):
    # Deliberately not part of user(), which supplies the minimal actor to project handlers.
    if not person or person["role"] != "applicant":
        return person
    profile = db.execute("SELECT name,org,job FROM auth_profiles WHERE uid=?", (person["id"],)).fetchone()
    return {**person, "profile": dict(profile)} if profile else person


def _profile(db, token, data):
    person = _with_profile(db, user(db, token))
    if not person:
        return _failure(401, "请先登录")
    if person["role"] != "applicant":
        return _failure(403, "仅申报人可以修改本人的资料")
    if data.keys() - PROFILE_LIMITS.keys():
        return _failure(400, "只可填写姓名、单位和职务")
    values = person.get("profile", {"name": person["name"], "org": "", "job": ""})
    for field, raw in data.items():
        if (not isinstance(raw, str) or len(raw) > PROFILE_LIMITS[field] or
                any(unicodedata.category(c) in ("Cc", "Cs", "Cf", "Zl", "Zp") for c in raw)):
            return _failure(400, "请检查姓名（40 字以内）、单位（200 字以内）和职务（100 字以内）")
        values[field] = raw.strip()
    person["name"] = values["name"] or DEFAULT_CONTACT
    db.execute("UPDATE auth_users SET name=? WHERE id=?", (person["name"], person["id"]))
    db.execute("""INSERT INTO auth_profiles(uid,name,org,job) VALUES(?,?,?,?)
                  ON CONFLICT(uid) DO UPDATE SET name=excluded.name,org=excluded.org,job=excluded.job""",
               (person["id"], values["name"], values["org"], values["job"]))
    return 200, {"user": {**person, "profile": values}}, None


def _login(db, data, token, ip, now, *, auto=False, experience=False):
    intent = data.get("intent", "login") if auto else "login"
    new_password = ""
    if auto:
        allowed = {"phone", "code", "intent", "newPassword"}
        if (intent not in ("login", "register") or set(data) - allowed
                or not CODE.fullmatch(_field(data, "code", 6))):
            return _failure(400, "请填写手机号与 6 位短信验证码")
        if "newPassword" in data:
            new_password = _field({"password": data["newPassword"]}, "password")
            invalid = _valid_name_password(DEFAULT_CONTACT, new_password, experience=experience)
            if invalid:
                return _failure(400, invalid)
    phone = _number(_field(data, "phone", 16))
    account = _number(_field(data, "account", 32)) or phone
    password = _field(data, "password")
    by_code = bool(data.get("code")) or (phone and not password)
    if by_code and (not PHONE.fullmatch(phone) or account != phone):
        return _failure(400, "请输入正确的手机号")
    if PHONE.fullmatch(account):
        key = _phone_key(db)
        if not key or (by_code and not _can_send(key)):
            return _failure(503, "手机号验证服务暂不可用")
        login = _phone_login(key, account)
    elif ACCOUNT.fullmatch(account):
        login = "a:" + account.lower()
    else:
        return _failure(400, "请输入登录账号或已验证的手机号")
    personal, network = "login:" + login, "login-ip:" + ip
    blocked = _throttle(db, now, (personal, 8, 300), (network, 30, 300))
    if blocked:
        return blocked
    record = db.execute("SELECT * FROM auth_users WHERE login=? AND enabled=1", (login,)).fetchone()
    if by_code:
        valid = _consume(db, key, login, intent, _field(data, "code", 6), now, phone)
    else:
        salt = record["salt"] if record else secrets.token_bytes(16)
        verifier = record["verifier"] if record else bytes(32)
        valid = hmac.compare_digest(_password(password, salt), verifier)
    # Only applicants can use a phone identifier. No role comes from the request.
    if valid and record and PHONE.fullmatch(account) and record["role"] != "applicant":
        return _failure(403, "工作人员请使用账号密码登录")
    if auto and by_code and valid:
        if intent == "register":
            if record:
                return _failure(409, "手机号已注册，请直接登录")
            if db.execute("SELECT 1 FROM auth_users WHERE login=?", (login,)).fetchone():
                return _failure(403, "账号暂不可用，请联系中心")
            record = _create(db, login, DEFAULT_CONTACT, "applicant",
                             new_password or secrets.token_urlsafe(48), now)
        elif not record:
            return _failure(401, "手机号尚未注册，请先注册")
        elif new_password:
            # Changing a password after a fresh OTP revokes old sessions before issuing this one.
            salt = secrets.token_bytes(16)
            db.execute("UPDATE auth_users SET salt=?,verifier=? WHERE id=? AND role='applicant'",
                       (salt, _password(new_password, salt), record["id"]))
        name = "" if record["name"] == DEFAULT_CONTACT else record["name"]
        db.execute("INSERT OR IGNORE INTO auth_profiles(uid,name,org,job) VALUES(?,?,'','')",
                   (record["id"], name))
    if not valid or not record:
        _record(db, now, personal, network)
        if by_code and valid:  # The caller has just demonstrated control of this phone.
            return _failure(401, "手机号尚未开通，请先注册或联系中心")
        return _failure(401, "验证码错误或已失效" if by_code else "账号或密码不正确")
    db.execute("DELETE FROM auth_events WHERE bucket=?", (_digest(personal),))
    status, result, cookie = _issue(db, record, token, now)
    result["user"] = _with_profile(db, result["user"])
    return status, result, cookie


def handle(db, path, data, token, ip, *, experience=False):
    """Return (status, JSON, cookie). None leaves the cookie, '' clears it."""
    if path == "/api/auth/me":
        return 200, {"user": _with_profile(db, user(db, token)), "smsEnabled": _can_send(_phone_key(db)),
                     "registrationEnabled": _allow_independent()}, None
    if path == "/api/auth/logout":
        _revoke(db, token)
        return 200, {"ok": True}, ""
    if not isinstance(data, dict):
        return _failure(400, "请求格式不正确")
    now = int(time.time())
    db.execute("DELETE FROM auth_sessions WHERE expires<=?", (now,))
    db.execute("DELETE FROM auth_codes WHERE expires<=?", (now,))
    db.execute("DELETE FROM auth_events WHERE ts<=?", (now - 86400,))
    ip = str(ip or "unknown")[:80]
    if path == "/api/auth/profile":
        return _profile(db, token, data)
    if path == "/api/auth/send":
        return _request_code(db, _number(_field(data, "phone", 16)), _field(data, "purpose"),
                             ip, _phone_key(db), now)
    try:
        if path == "/api/auth/register":
            return _register(db, data, token, ip, now)
        if path == "/api/auth/phone":
            return _login(db, data, token, ip, now, auto=True, experience=experience)
        if path == "/api/auth/login":
            return _login(db, data, token, ip, now)
    except pnvs.PermissionDenied:
        return _failure(503, "短信服务授权异常，请联系项目组")
    except pnvs.Unavailable:
        return _failure(503, "短信核验暂不可用，请稍后重新获取验证码")
    return _failure(404, "没有这个账号操作")


def main():
    parser = argparse.ArgumentParser(description="在中心本机创建工作人员或专家账号")
    parser.add_argument("--db", required=True, help="门户实际使用的 SQLite 文件")
    parser.add_argument("--role", choices=("staff", "expert"), required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        parser.error("请在交互终端中运行，不接受密码参数或管道")
    if not ACCOUNT.fullmatch(args.account):
        parser.error("账号以英文字母开头，限 4 至 32 位字母、数字、点、下划线或短横线")
    name = _field(vars(args), "name")
    password = getpass.getpass("设置密码（输入不回显） ")
    invalid = _valid_name_password(name, _field({"password": password}, "password"))
    if invalid:
        parser.error(invalid)
    if password != getpass.getpass("再输一次密码 "):
        parser.error("两次密码不一致")
    db = sqlite3.connect(args.db)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            init(db)
            _create(db, "a:" + args.account.lower(), name, args.role, password, int(time.time()))
    except sqlite3.IntegrityError:
        parser.error("账号已存在，未修改原账号")
    finally:
        db.close()
    print("中心账号已创建")


if __name__ == "__main__":
    main()
