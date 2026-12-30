"""Offline-first research digests. No attachments, bearer URLs or user HTML.

Only an explicit opt-in, an exact recipient allowlist and authenticated TLS
permit SMTP delivery. An acceptance receipt is not proof of inbox delivery.
"""
from __future__ import annotations

import datetime as dt
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime, make_msgid
from hashlib import sha256
from html import escape
import json
import math
import os
from pathlib import Path
import re
import smtplib
import ssl
import tempfile
from urllib.parse import urlencode, urlsplit


_DEFAULT = 'https://membrane.cvunicorn.com'
_LOCAL = '已生成{kind}通知邮件原件（待配 SMTP 外发）'
_DOMAIN = re.compile(r'(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}')
_LOCAL_PART = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_~{}|-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_~{}|-]+)*")


def validate(address):
    """A single, bare ASCII mailbox or the explicit empty string."""
    if not isinstance(address, str):
        return False
    if not address:
        return True
    if len(address) > 254 or address.count('@') != 1:
        return False
    user, domain = address.split('@')
    return bool(0 < len(user) <= 64 and _LOCAL_PART.fullmatch(user)
                and len(domain) <= 253 and _DOMAIN.fullmatch(domain))


def _safe(value, cap=180):
    text = re.sub(r'[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]', ' ', str(value or ''))
    text = ' '.join(text.split())
    return text if len(text) <= cap else text[:cap - 1] + '…'


def _origin():
    origin = os.environ.get('MOYAN_RESEARCH_ORIGIN', _DEFAULT).rstrip('/')
    try:
        parts = urlsplit(origin)
        local = parts.hostname in ('127.0.0.1','localhost')
        if (not re.fullmatch(r'https?://[a-zA-Z0-9.-]+(?::\d{1,5})?', origin)
                or (not local and (parts.scheme != 'https' or not _DOMAIN.fullmatch(parts.hostname or '')))
                or parts.port == 0):
            raise ValueError()
    except ValueError as exc:
        raise ValueError('研究通知须配置 HTTPS 站点或本机地址。') from exc
    return origin


def _settings(recipient, origin):
    # Credentials must never be requested for a local digest or an unlisted mailbox.
    if (not recipient or os.environ.get('MOYAN_ENABLE_RESEARCH_MAIL') != '1'
            or not origin.startswith('https://') or urlsplit(origin).hostname == 'localhost'):
        return None
    allowed = [x.strip() for x in os.environ.get('MOYAN_RESEARCH_MAIL_ALLOWLIST','').split(',')]
    if recipient not in allowed or not all(x and validate(x) for x in allowed):
        return None
    smtp = {key:os.environ.get('SMTP_' + key, '') for key in ('HOST','PORT','FROM','USER','PASSWORD')}
    if not (smtp['FROM'] and validate(smtp['FROM']) and _DOMAIN.fullmatch(smtp['HOST'])
            and smtp['PORT'] in ('465','587') and smtp['USER'] and smtp['PASSWORD']):
        return None
    return smtp


def _send(settings, msg, recipient):
    ctx = ssl.create_default_context()
    use_ssl = settings['PORT'] == '465'
    client = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
    args = {'context':ctx} if use_ssl else {}
    with client(settings['HOST'], int(settings['PORT']), timeout=10, **args) as conn:
        if not use_ssl:
            conn.starttls(context=ctx)
        conn.login(settings['USER'], settings['PASSWORD'])
        refused = conn.send_message(msg, from_addr=settings['FROM'], to_addrs=[recipient])
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)


def _amount(row):
    number = row.get('som')
    if type(number) not in (float, int) or not math.isfinite(number):
        return '待核'
    unit = _safe(row.get('unit'), 12)
    if unit == '元/年' and abs(number) >= 10000:
        n = f'{number / 10000:,.2f}'.rstrip('0').rstrip('.')
        return n + ' 万元/年'
    return f'{number:,.2f}' + (' ' + unit if unit else '（单位待核）')


def _elapsed(seconds):
    if type(seconds) not in (float,int) or seconds <= 0 or not math.isfinite(seconds):
        return '未记录'
    minutes, remainder = divmod(round(seconds * 100),6000)
    sec = f'{remainder/100:.2f}'.rstrip('0').rstrip('.')
    return (str(minutes) + ' 分 ' if minutes else '') + sec + ' 秒'


def _digest(project, deep, phase, duration):
    origin = _origin()
    title = _safe(project.get('title'),112) or '未命名项目'
    revision = _safe(project.get('revision'), 32)
    pid = _safe(project.get('id'), 128)
    if not pid:
        raise ValueError('缺少项目标识。')
    link = origin + '/#' + urlencode({'research':pid, 'revision':revision})
    complete = phase in ('ready','partial','completed') and isinstance(deep,dict)
    analysis = (deep.get('analysis') or {}) if complete else {}
    name = '完成' if complete else '中断'
    heading = '膜研深度尽调' + name + '通知'
    heading2 = '已完成资料对照' if complete else '采集中断，请回项目复核'
    if phase == 'partial' and complete:
        heading2 = '仅完成部分资料对照'
    if complete and len((deep.get('synthesis') or {}).get('sections') or [])==7:
        heading2 = '七项交叉质询已生成 · 需人工复核，未改变项目评分'
    elif complete:
        stage = _safe((deep.get('synthesis') or {}).get('status'), 60)
        heading2 = ('部分完成 · 长文模型未通过' if stage and '未运行' not in stage else '长文模型未运行')
        heading2 += (' / 仅本机检索和公式核算，需人工补审' if deep.get('items') or analysis
                     else ' / 仅见申报材料，需人工补审')
    links = [('打开项目驾驶舱', link)]
    if complete:
        links.append(('下载 PDF 底稿', link + '&report=1'))
    flags = list(dict.fromkeys(_safe(x, 220) for x in analysis.get('flags', []) if _safe(x)))
    scope = _safe(project.get('_mail_duration_label'), 70)
    note = _safe(project.get('_mail_note'), 140)
    metrics = [(scope if scope=='本次长文请求' else '累计耗时' if scope else '总耗时', _elapsed(duration))]
    counts = {}
    if complete:
        counts = {'captured':len(deep.get('items',[])), 'flags':len(flags)}
        metrics.extend([('落盘外证', str(counts['captured']) + ' 份'),('红旗',str(len(flags)) + ' 项')])
    lines = []
    if complete:
        markets = {m.get('key'):m for m in analysis.get('markets',[]) if isinstance(m,dict)}
        if markets:
            amounts = []
            for key in 'ABC':
                m = markets.get(key,{})
                amounts.append((_safe(m.get('label'),22) or ('口径 '+key))+' '+_amount(m))
            lines.append(('三口径市场估计', '可争取年收入（SOM）按'+'，按'.join(amounts)+'。各口径独立估算，不相加。'))
        else:
            lines.append(('三口径市场估计','依据不足，暂不能比较三种市场估计。'))
        if flags:
            lines.append(('优先核对',flags[0]))
        lines.append(('审阅边界', '外证数量表示已归档的资料份数。同行指标不能证明项目达到同等性能。'))
    else:
        lines.append(('处理建议','本次未形成完整底稿。请在项目中确认材料版本和任务状态，再决定是否重试。'))
    if scope:
        lines.append(('计时口径',scope))
    if note:
        lines.append(('样例说明',note))
    return dict(origin=origin, title=title, revision=revision, kind=name, heading=heading,
                state=heading2, metrics=metrics, lines=lines, links=links, counts=counts)


def _parts(d):
    e = escape
    label = '膜研   /   研究工作台'
    version = '项目版本 ' + (d['revision'] or '待核')
    footer = '需使用有权审阅本项目的账号登录。请勿转发。'
    body = [label, d['heading'], d['title'], d['state'] + '  ·  ' + version, '']
    body += [k+'  '+v for k,v in d['metrics']]
    body += [''] + [k+'  '+v for k,v in d['lines']]
    body += [''] + [k+'  '+v for k,v in d['links']] + ['',footer]
    cells = ''.join(
        f'<td style="padding:14px 6px 14px 0"><div style="font-size:12px;color:#49617a">{e(k)}</div>'
        f'<strong style="display:block;font-size:18px;color:{"#9e3230" if k=="红旗" and d["counts"].get("flags") else "#19447f"}">{e(v)}</strong></td>'
        for k,v in d['metrics'])
    rows = ''.join(
        f'<h2 style="margin:18px 0 4px;font-size:14px;color:#19447f">{e(k)}</h2>'
        f'<p style="font-size:15px;margin:0;color:#243952">{e(v)}</p>'
        for k,v in d['lines'])
    buttons = ''.join(
        f'<a href="{e(href,quote=True)}" style="display:inline-block;margin:0 10px 8px 0;padding:10px 14px;'
        f'background:{"#f1f6ff" if i else "#1658ce"};color:{"#19447f" if i else "#fff"};'
        f'font-size:14px;border-radius:6px;text-decoration:none;font-weight:bold">{e(caption)}</a>'
        for i,(caption,href) in enumerate(d['links']))
    markup = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(d['heading'])}</title></head>
<body style="margin:0;background:#eff4f9;color:#111d31;font:15px/1.65 'Microsoft YaHei','PingFang SC',sans-serif">
<main style="max-width:560px;margin:24px auto;padding:24px;background:white;border-top:4px solid #1658ce;overflow-wrap:anywhere">
<div style="font-size:13px;color:#19447f;font-weight:bold">{e(label)}</div>
<p style="font-size:13px;color:#49617a;margin:22px 0 5px">{e(d['heading'])}　·　{e(version)}</p>
<h1 style="font-size:23px;margin:0 0 6px;line-height:1.4">{e(d['title'])}</h1>
<p style="margin:0 0 18px;color:#1658ce">{e(d['state'])}</p>
<table role="presentation" style="width:100%;border-top:1px solid #cddce8;border-bottom:1px solid #cddce8"><tr>{cells}</tr></table>
{rows}
<div style="margin:24px 0 12px">{buttons}</div>
<div style="border-top:1px solid #cddce8;padding-top:12px;color:#49617a;font-size:12px">{e(footer)}</div>
</main></body></html>"""
    return '\n'.join(body),markup


def _directory(home, create=False):
    root = Path(home).resolve()
    target = root / 'notifications'
    if target.resolve() != target or target.is_symlink():
        raise ValueError('无法使用通知目录。')
    if create:
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
    return target


def _write(dest, blob):
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        try:
            tmp.write(blob)
            tmp.close()
            os.replace(tmp.name, dest)
        finally:
            tmp.close()
            Path(tmp.name).unlink(missing_ok=True)


def _stamp():
    return dt.datetime.now().astimezone().isoformat(timespec='seconds')


def create(home, project, deep, phase, recipient='', duration=0):
    """Create one digest for a task. Return safe metadata with no raw mailbox."""
    if not validate(recipient):
        raise ValueError('请填写单个有效邮箱，或留空仅保存本机邮件。')
    dest = _directory(home, create=True)
    d = _digest(project,deep,phase,duration)
    plain,markup = _parts(d)
    settings = _settings(recipient,d['origin'])
    sender = settings['FROM'] if settings else 'no-reply@moyan.invalid'
    msg = EmailMessage(policy=policy.SMTP)
    msg['From'] = '膜研 <' + sender + '>'
    msg['To'] = recipient or 'undisclosed-recipients:;'
    qualifier = (' · ' + d['state'].split(' / ')[0]) if '长文模型' in d['state'] else ''
    msg['Subject'] = d['heading'] + qualifier + ' · ' + d['title']
    msg['Date'] = format_datetime(dt.datetime.now().astimezone())
    msg['Message-ID'] = make_msgid(domain='moyan.invalid')
    msg.set_content(plain, charset='utf-8', cte='base64')
    msg.add_alternative(markup, subtype='html', charset='utf-8', cte='base64')
    blob = msg.as_bytes()
    # Never submit the same task twice, including after a connection timeout.
    if (dest / 'dispatch.lock').exists():
        raise ValueError('该任务已尝试外发，请核对回执。')
    if settings:
        with (dest / 'dispatch.lock').open('x',encoding='ascii') as guard:
            guard.write(str(msg['Message-ID']))
    _write(dest / 'research.eml', blob)
    _write(dest / 'preview.html', markup.encode('utf-8'))
    status = _LOCAL.format(kind=d['kind'])
    receipt = dict(status=status, phase=phase, created=_stamp(), generated=True, accepted=False,
                   sha256=sha256(blob).hexdigest(), message_id=str(msg['Message-ID']), **d['counts'])
    if settings:
        try:
            _send(settings, msg, recipient)
        except (OSError, smtplib.SMTPException, UnicodeError, ValueError):
            receipt['status'] = '已保存通知原件，未确认邮件服务器受理，请核对回执。'
        else:
            receipt.update(status='邮件服务器已受理，收件箱送达待确认。',accepted=True,accepted_at=_stamp())
    _write(dest / 'receipt.json',json.dumps(receipt,ensure_ascii=False,indent=2).encode('utf-8'))
    return receipt


def preview(home):
    """Return the text alternative only. Render in the UI with textContent."""
    dest = _directory(home)
    eml = dest / 'research.eml'
    proof = dest / 'receipt.json'
    if (not eml.is_file() or not proof.is_file() or eml.is_symlink() or proof.is_symlink()
            or eml.stat().st_size > 256000 or proof.stat().st_size > 8192):
        raise ValueError('通知原件不可用。')
    content = eml.read_bytes()
    if json.loads(proof.read_text('utf-8')).get('sha256') != sha256(content).hexdigest():
        raise ValueError('通知原件与回执不一致。')
    part = BytesParser(policy=policy.default).parsebytes(content).get_body(('plain',))
    if part is None:
        raise ValueError('通知原件缺少纯文本正文。')
    return part.get_content().strip()
