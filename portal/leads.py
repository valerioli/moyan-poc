"""Review follow-up independent of grades and application workflow.

Mount behind an authenticated POST /api/projects/leads. The caller supplies
sqlite3.Row, foreign_keys=ON and BEGIN IMMEDIATE, then commits or rolls back.
All references are plain text. This module neither sends messages nor runs searches.
"""
import datetime as dt
import re
import json
import secrets
import time
import unicodedata

import projects


TEAM_SOURCES = ('linkedin', 'university', 'institute', 'orcid')
PUBLIC_SOURCES = (*TEAM_SOURCES, 'openalex', 'nsfc', 'cn_lit', 'wanfang', 'world_lit', 'cn_pat', 'world_pat')
CHANNELS = ('team', 'internal', 'expert', *PUBLIC_SOURCES)
CUES = ('org', 'period', 'subject', 'work', 'identifier')
FINDINGS = ('pending', 'support', 'conflict')
ZONE = dt.timezone(dt.timedelta(hours=8))
# Store short, non-sensitive summaries only. Never ingest files, URLs or personal reports.
BLOCKED = re.compile(
    r'(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)\d{17}[\dx](?!\d)|(?<!\d)\d{16,19}(?!\d)'
    r'|[\w.+-]+@[\w.-]+\.\w{2,}|(?:[a-z]+://|www\.|data:|javascript:|base64,)'
    r'|身份证(?:号|号码|件号)|征信报告|个人信用报告|信用报告编号|短信验证码|账户密码|登录密码|银行卡号'
    r'|creditreport|socialsecuritynumber|nationalidnumber|verificationcode|password',
    re.I,
)


def init(db):
    # Append-only snapshots also disappear if the applicant withdraws the project.
    db.execute("""CREATE TABLE IF NOT EXISTS project_leads(
        pid TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        lead TEXT NOT NULL, version INTEGER NOT NULL, revision INTEGER NOT NULL,
        topic TEXT NOT NULL CHECK(topic IN ('team','technology')),
        channel TEXT NOT NULL, question TEXT NOT NULL, source TEXT NOT NULL,
        finding TEXT NOT NULL, verdict TEXT NOT NULL, followup TEXT NOT NULL,
        due TEXT NOT NULL, closed INTEGER NOT NULL, reason TEXT NOT NULL,
        author TEXT NOT NULL, actorId TEXT NOT NULL, at TEXT NOT NULL,
        attribution TEXT NOT NULL DEFAULT 'na', checks TEXT NOT NULL DEFAULT '[]',
        PRIMARY KEY(pid,lead,version)
    )""")
    columns = {row[1] for row in db.execute('PRAGMA table_info(project_leads)')}
    if 'attribution' not in columns:
        db.execute("ALTER TABLE project_leads ADD COLUMN attribution TEXT NOT NULL DEFAULT 'na'")
    if 'checks' not in columns:
        db.execute("ALTER TABLE project_leads ADD COLUMN checks TEXT NOT NULL DEFAULT '[]'")


def _deny_if(condition):
    if condition:
        raise PermissionError('没有此项目的核对权限')


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _text(value, limit, required=False):
    _require(isinstance(value, str), '请只填写简短文字')
    value = value.strip()
    _require((value or not required) and len(value) <= limit, '请检查必填项及字数')
    _require(not any(c not in '\t\n\r' and unicodedata.category(c) in ('Cc', 'Cs', 'Cf')
                     for c in value), '请移除隐藏字符')
    normalized = re.sub(r'\s+', '', unicodedata.normalize('NFKC', value))
    _require(not BLOCKED.search(normalized), '请移除敏感信息、网址或原件内容，只保留资料编号和核对摘要')
    return value


def _check_date(value, closed):
    if not value and closed:
        return ''
    try:
        date = dt.date.fromisoformat(value)
    except ValueError:
        raise ValueError('请填写有效的跟进日期') from None
    _require(value == date.isoformat(), '请填写有效的跟进日期')
    return value


def _credit_available(db, pid, project):
    # Do not return the applicant's identity, ticket, report, or even the reason for
    # a refusal. Authorization must be current both here and in the permit endpoint.
    if project['status'] not in ('submitted', 'active'):
        return False
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='permits'").fetchone():
        return False
    return bool(db.execute("""SELECT 1 FROM permits
        WHERE pid=? AND uid=? AND rev=? AND category='credit'
          AND state='granted' AND responded IS NOT NULL AND until>? LIMIT 1""",
        (pid, project['ownerId'], project['revision'], int(time.time()))).fetchone())


def _public(row):
    item = {k: row[k] for k in ('lead', 'version', 'revision', 'topic', 'channel', 'question',
                                'source', 'finding', 'verdict', 'followup', 'due', 'reason', 'author', 'at')}
    item['closed'] = bool(row['closed'])
    item['attribution'] = row['attribution']
    item['checks'] = json.loads(row['checks'])
    return item


def _list(db, pid, project, staff):
    rows = db.execute("""SELECT * FROM project_leads AS x WHERE x.pid=? AND x.version=(
        SELECT MAX(version) FROM project_leads WHERE pid=x.pid AND lead=x.lead)
        ORDER BY x.closed, x.due, x.at DESC, x.lead""", (pid,))
    result = {'items': [_public(row) for row in rows],
              'revision': project['revision'], 'status': project['status'],
              'write': staff and project['status'] not in projects.CLOSED,
              'today': dt.datetime.now(ZONE).date().isoformat()}
    if staff:
        result['credit'] = _credit_available(db, pid, project)
    return result


def handle(db, d, u):
    """Read permission is re-evaluated for every list, history and action request."""
    _deny_if(not isinstance(u, dict) or not u.get('id') or u.get('role') not in ('staff', 'expert'))
    _require(isinstance(d, dict), '请核对请求格式')
    pid = d.get('id')
    project = projects.info(db, pid, u)
    _deny_if(not project or not project['revision'])
    staff = u['role'] == 'staff'
    op = d.get('op', 'list')
    if op == 'list':
        return _list(db, pid, project, staff)
    if op == 'credit':
        _deny_if(not staff or not _credit_available(db, pid, project))
        return {'credit': True}
    if op == 'history':
        key = d.get('lead')
        _deny_if(not isinstance(key, str) or not re.fullmatch('[a-f0-9]{32}', key))
        rows = db.execute('SELECT * FROM project_leads WHERE pid=? AND lead=? ORDER BY version DESC',
                          (pid, key))
        history = [_public(x) for x in rows]
        _deny_if(not history)
        return {'items': history}

    _deny_if(not staff or project['status'] in projects.CLOSED)
    _require(op in ('create', 'update'), '未知核对操作')
    _require(type(d.get('revision')) is int and d['revision'] == project['revision'],
             '申报材料已换版，请重新打开项目后核对')
    allowed = {'op', 'id', '_actor', 'revision', 'topic', 'question', 'channel', 'source', 'finding',
               'verdict', 'followup', 'due', 'closed', 'reason', 'attribution', 'checks'}
    if op == 'update':
        allowed.update(('lead', 'version'))
    _require(not set(d).difference(allowed), '请只填写核对摘要，不接收附件')
    topic, channel, verdict = d.get('topic'), d.get('channel'), d.get('verdict', 'pending')
    _require(topic in ('team', 'technology') and channel in CHANNELS and verdict in FINDINGS,
             '请检查核对方向、方式和判断')
    # A social link cannot establish collaboration, results, or legitimacy.
    # A namesake is neither support nor adverse evidence about the applicant.
    _require(channel not in TEAM_SOURCES or topic == 'team', '请将履历或机构信息归到团队核对')
    _require(channel != 'linkedin' or verdict == 'pending', '公开关系只作弱线索，不能单独支持或否定申请')
    checking_identity = channel in PUBLIC_SOURCES and topic == 'team'
    attribution = d.get('attribution', 'unresolved' if checking_identity else 'na')
    cues = d.get('checks', [])
    _require(isinstance(cues, list) and len(cues) <= len(CUES) and all(s in CUES for s in cues),
             '请核对归属依据')
    cues = sorted(set(cues))
    if checking_identity:
        _require(attribution in ('unresolved', 'same', 'other'), '请核对成果归属')
        if attribution == 'same':
            _require(len(cues) >= 2 and bool({'org', 'work', 'identifier'}.intersection(cues)),
                     '请用至少两项依据交叉核对，包含机构、成果或研究者标识')
        _require(attribution == 'same' or verdict == 'pending', '同名或归属未明的线索只能暂存待核')
    else:
        _require(attribution == 'na' and not cues, '核对类型与归属依据不一致')
    closed = d.get('closed', False)
    _require(type(closed) is bool, '请检查跟进状态')
    question = _text(d.get('question', ''), 220, True)
    source = _text(d.get('source', ''), 240, verdict != 'pending' or attribution in ('same', 'other'))
    finding = _text(d.get('finding', ''), 720, verdict != 'pending')
    followup = _text(d.get('followup', ''), 280, not closed)
    due = _check_date(_text(d.get('due', ''), 10), closed)
    reason = _text(d.get('reason', ''), 300, closed or op == 'update')

    if op == 'create':
        _require(db.execute('SELECT COUNT(*) FROM project_leads WHERE pid=? AND version=1',
                            (pid,)).fetchone()[0] < 100, '跟进事项已达上限，请先复核已有记录')
        lead, version = secrets.token_hex(16), 1
    else:
        lead = d.get('lead')
        _deny_if(not isinstance(lead, str) or not re.fullmatch('[a-f0-9]{32}', lead))
        previous = db.execute('SELECT * FROM project_leads WHERE pid=? AND lead=? ORDER BY version DESC LIMIT 1',
                              (pid, lead)).fetchone()
        _deny_if(not previous)
        _require(type(d.get('version')) is int and previous['version'] == d['version'],
                 '记录已变更，请刷新后重新核对')
        version = previous['version'] + 1

    # Record an evidence snapshot only. No write to projects, grade, stage, or public timeline.
    db.execute("""INSERT INTO project_leads(pid,lead,version,revision,topic,channel,question,
        source,finding,verdict,followup,due,closed,reason,author,actorId,at,attribution,checks)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
        pid, lead, version, project['revision'], topic, channel, question, source, finding,
        verdict, followup, due, int(closed), reason, u['name'], u['id'],
        dt.datetime.now(ZONE).isoformat(timespec='milliseconds'), attribution, json.dumps(cues)))
    return {**_list(db, pid, project, staff), 'saved': lead}
