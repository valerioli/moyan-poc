"""Single-use enterprise checks. Only a local operator can release a company."""
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import time

import research_sources as sources

SOURCE = '企查查 · 企业工商详情 735'
DOCUMENTATION = 'https://openapi.qcc.com/dataApi/735'
KEYFILE = '735-config.dpapi'
CLAIM = '735-attempt.json'
RECEIPT = '735-outcome.json'
SUMMARY = '735-result.dpapi'
MESSAGES = {
    'team':'仅填报团队名称。未提供登记公司，请确认签约或承接转化的主体。',
    'absent':'申报人已勾选暂未设立公司，本阶段不查企业登记。',
    'missing':'未提供登记企业全称。请在入港登记表确认公司信息。',
    'invalid':'统一社会信用代码格式不完整。请核对登记表。',
    'simulated':'模拟主体不发起真实工商查询。',
    'setup':'尚未在中心后台机配置企查查 735。可以先导入登记原件。',
    'unreleased':'该企业暂未获本机查询授权。可先导入登记原件。',
    'armed':'已获本机单次查询授权。仅使用登记公司全称查询。',
    'locked':'已登记一次请求。暂未确认结果，请核对服务商记录，系统不会重发。',
    'failed':'服务商未返回可核验的登记结果。请在本机检查接口权限及调用记录，未重试。',
    'mismatch':'回执中的企业全称或信用代码与登记信息不符，已停止关联。',
    'code':'已取得同名企业回执，尚缺申报信用代码。补齐后再关联。',
    'unreadable':'本机登记回执不可用，请由后台操作员核对。',
    'ok':'公司全称、统一社会信用代码与登记回执一致。仅列登记字段及企业股东。'
}


def directory():
    base=os.getenv('MOYAN_PRIVATE_DIR')
    return Path(base)/'registry-735' if base else None


def _time():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')


def _encode(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True).encode('utf8')


def _write(path, data, private=False):
    blob=_encode(data)
    if private:
        from sms_local import protect
        blob=protect(blob)
    tmp=path.with_suffix('.'+secrets.token_hex(8)+'.part')
    tmp.write_bytes(blob)
    os.replace(tmp,path)


def _read(path):
    from sms_local import protect
    return json.loads(protect(path.read_bytes(),True))


def real(name):
    return sources._corporate(name) and not re.search(r'模拟|示例|虚构|样例|占位|某某',name)


def classify(project):
    reg=project.get('registration') or {}
    name=(project.get('org') or '').strip()
    code=(reg.get('creditCode') or '').strip().upper()
    if reg.get('noCompany') is True or project.get('noCompany') is True:return 'absent'
    if not name:return 'missing'
    if not sources._corporate(name):
        return 'team' if re.search(r'课题组|小组|工作室|团队|实验室|实验组|研发组|团队|联合体',name) else 'missing'
    if not real(name):return 'simulated'
    if code and not re.fullmatch('[0-9A-Z]{18}',code):return 'invalid'
    return ''


def configure(name,app,secret):
    root=directory()
    if root is None or not real(name):raise ValueError('请填写已授权企业的完整法定名称')
    if not all(re.fullmatch(r'[\x21-\x7e]{8,256}',x) for x in (app,secret)):
        raise ValueError('请核对 AppKey 和 SecretKey')
    root.mkdir(parents=True,exist_ok=True)
    if (root/CLAIM).exists():raise ValueError('本轮授权已使用，不会重复查询')
    _write(root/KEYFILE,dict(name=name,app=app,secret=secret,approvedAt=_time(),
                             expires=int(time.time())+86400),True)


def _for(name):
    root=directory()
    if not root or not (root/KEYFILE).is_file():return 'setup',None
    try:
        config=_read(root/KEYFILE)
        if config['name']!=name:return 'unreleased',None
        if (root/SUMMARY).is_file():
            result=_read(root/SUMMARY)
            if result['details']['registration']['Name']!=name:return 'mismatch',None
            return 'ok',result
        if (root/CLAIM).exists():
            if (root/RECEIPT).is_file():
                status=json.loads((root/RECEIPT).read_text('utf8')).get('state')
                if status in ('failed','mismatch'):return status,None
            return 'locked',None
        if config['expires']<time.time():return 'unreleased',None
        return 'armed',None
    except Exception:
        return 'unreadable',None


def state(project):
    reason=classify(project)
    if reason:return reason,None
    name=project['org'].strip()
    status,result=_for(name)
    if status!='ok':return status,None
    code=(project.get('registration') or {}).get('creditCode','').strip().upper()
    if not code:return 'code',None
    if result['details']['registration'].get('CreditCode')!=code:return 'mismatch',None
    return 'ok',result


def request_once(name):
    """No retry after reservation, including ambiguous transport failures."""
    if not real(name):return 'missing'
    root=directory()
    status,_=_for(name)
    if status!='armed':return status
    config=_read(root/KEYFILE)
    if config['name']!=name or config['expires']<time.time():return 'unreleased'
    try:
        with (root/CLAIM).open('xb') as f:
            f.write(_encode(dict(at=_time(),provider='735',attempts=1)))
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        return 'locked'
    outcome='failed'
    try:
        _,details,_=sources._optional_fetch(dict(key='qcc735',kind='registry',query=name,source=SOURCE),
             time.monotonic()+14, credentials={'QCC_APP_KEY':config['app'],'QCC_SECRET_KEY':config['secret']})
        reg=details['registration']
        if reg.get('Name')!=name or not re.fullmatch('[0-9A-Z]{18}',reg.get('CreditCode','')):
            outcome='mismatch'
        else:
            _write(root/SUMMARY,dict(details=details,at=_time()),True)
            outcome='ok'
    except ValueError as exc:
        if str(exc)=='主体未精确匹配':outcome='mismatch'
    except Exception:
        pass
    _write(root/RECEIPT,dict(state=outcome,at=_time(),attempts=1))
    return outcome


def item(result):
    if not result:return None,None
    details=result['details']
    blob=_encode(dict(source=SOURCE,at=result['at'],projection=True,**details))
    digest=hashlib.sha256(blob).hexdigest()
    record=dict(details,id='qcc-'+digest[:16],kind='registry',source=SOURCE,projection=True,
        provenance='local_registry',url=DOCUMENTATION,mime='application/json',size=len(blob),
        at=datetime.fromisoformat(result['at']).astimezone(timezone.utc).isoformat(),sha256=digest)
    return record,blob

def peer(items):
    """Public peer metadata is bound to one archived filing by exact digest."""
    root=directory()
    if not root:return None
    try:
        ref=json.loads((root/'public-peer.json').read_text('utf8'))
        if not real(ref['name']) or not re.fullmatch('[0-9A-Z]{18}',ref['code']):return None
        for x in items:
            if (x.get('kind')=='filing' and x.get('provenance')=='verified_catalog'
                    and x.get('sha256')==ref['sha256'] and x.get('url')==ref['url']):
                return dict(name=ref['name'],code=ref['code'],source=x['id'],page=ref['page'])
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return None
