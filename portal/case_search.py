"""Read-only, offline evidence matching for the authorized centre review route.

The HTTP layer must check staff identity, purpose and project access before BOTH
calls. Use the server's saved submission and its own pages, never a request
payload. Public summaries and applicant/expert views must not include results.
References are scoped to this project, revision and evidence. Mixed source files
are never downloaded wholesale. Their selected fields are returned in UTF-8.
"""
from __future__ import annotations

import csv
import difflib
import hashlib
import io
import json
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from html import unescape
from pathlib import Path

_CODE = re.compile(r'(?<![A-Z0-9])[A-Z0-9]{18}(?![A-Z0-9])')
_NUMBER = re.compile(r'(?<![A-Z0-9])(?:CN\d{7,12}[ABCUYS]\d?|(?:CN|ZL)?\d{12}\.[\dX])(?![A-Z0-9])')
_CASE = re.compile(r'\(20\d{2}\)[\u4e00-\u9fff\d]{3,29}号')
_FILES = {'.json', '.csv', '.xlsx', '.xml', '.html', '.htm', '.log', '.pdf'}
_MAX = 12 * 1024 * 1024


def _s(v):
    return '' if v is None else str(v).strip()


def _norm(v):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', _s(v))).upper()


def _parts(s):
    return [_norm(x) for x in re.split(r'[;,、，；\n|]', _s(s)) if _norm(x)]


def _label(v):
    return re.sub(r'\s+', ' ', _s(v))[:350]


def _digest(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def _visible(html):
    return unescape(re.sub(r'<[^>]*>', ' ', re.sub(
        r'<(script|style|head)\b[^>]*>.*?</\1>', '', html, flags=re.I | re.S)))


def _xml(data):
    if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
        raise ValueError('DTD')
    return ET.fromstring(data)


def _sheet(data):
    # Read cached values only. Neither evaluate formulas nor follow external links.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(f.file_size for f in archive.infolist()) > 3*_MAX:
            raise ValueError('size')
        shared = []
        if 'xl/sharedStrings.xml' in archive.namelist():
            shared = [''.join(n.itertext()) for n in _xml(archive.read('xl/sharedStrings.xml'))]
        for name in archive.namelist():
            if not re.fullmatch(r'xl/worksheets/sheet\d+\.xml', name):
                continue
            headers = {}
            for pos, row in enumerate(_xml(archive.read(name)).findall('.//{*}row'), 1):
                values = {}
                for cell in row.findall('{*}c'):
                    col = re.sub(r'\d+', '', cell.get('r',''))
                    value = cell.findtext('{*}v','')
                    if cell.get('t') == 's':
                        value = shared[int(value)]
                    elif cell.get('t') == 'inlineStr':
                        value = ''.join(t.text or '' for t in cell.findall('.//{*}t'))
                    values[col] = value
                if not headers:
                    headers = values
                else:
                    yield int(row.get('r',pos)), {headers[c]:v for c,v in values.items() if headers.get(c)}


def _load_json(db, obj, tag):
    for i, v in enumerate(obj if isinstance(obj,list) else [obj],1):
        if not isinstance(v,dict):
            continue
        company = v.get('Result',v)
        if isinstance(company,dict) and company.get('Name') and _CODE.fullmatch(_norm(company.get('CreditCode'))):
            db['firms'].append((company, tag, i))
        if '案号' in v and '当事人' in v:
            db['cases'].append((v, tag, i))
        for j, query in enumerate(v.get('queries',[]),1):
            db['execution'].append((query, tag, j))


def _ingest(db, path, data):
    ext = path.suffix.lower()
    tag = hashlib.sha256(data).hexdigest()
    if ext == '.xlsx':
        for pos, row in _sheet(data):
            if '当前法律状态' in row and '申请号' in row:
                db['patents'].append((row,tag,pos))
            elif '项目编号' in row and '承担单位' in row:
                db['grants'].append((row,tag,pos))
        return
    if ext == '.xml':
        for pos,node in enumerate(_xml(data).iter('cn-patent-document'),1):
            number = _norm(node.get('country')) + _norm(node.get('doc-number')) + _norm(node.get('kind'))
            if _NUMBER.fullmatch(number):
                db['xml'][number] = node,tag,pos
        return
    if ext == '.pdf':
        numbers = _NUMBER.findall(_norm(path.stem))
        if (len(numbers)==1 and _norm(path.stem).startswith(numbers[0])
                and data.startswith(b'%PDF-') and not re.search(r'登记|备案|质押|合同|许可',path.stem)):
            db['pdf'].setdefault(numbers[0],[]).append((path,tag))
        return
    text = data.decode('utf-8-sig')
    if ext == '.json':
        _load_json(db, json.loads(text), tag)
    elif ext == '.csv':
        for i,row in enumerate(csv.DictReader(io.StringIO(text)),2):
            if '案号' in row and '登记状态' in row:
                db['payments'].append((row,tag,i))
            if '检查日期' in row and '企业名称' in row:
                db['inspections'].append((row,tag,i))
    elif ext == '.log':
        for i,line in enumerate(text.splitlines(),1):
            hit = re.search(r'name="([^"]+)"\s+uscc=(\w+).*?status=([\w-]+)',line)
            if hit:
                db['logs'].append((hit.groups(),tag,i))
    elif ext in ('.html','.htm'):
        if '建设单位' in text and '环评' in text:
            header = []
            for i,tr in enumerate(re.findall(r'<tr\b[^>]*>(.*?)</tr>',text,re.I|re.S),1):
                cells = [_visible(x).strip() for x in re.findall(r'<t[dh]\b[^>]*>(.*?)</t[dh]>',tr,re.I|re.S)]
                if '建设单位' in cells:
                    header = cells
                elif header and len(header)==len(cells):
                    db['environment'].append((dict(zip(header,cells)),tag,i))
        if '法院' in text:
            visible = _norm(_visible(text))
            number = _CASE.search(visible)
            if number:
                db['judgments'].append(((number.group(),visible),tag,1))


@lru_cache(maxsize=2)
def _index(base, manifest):
    db = {k:[] for k in ('firms','patents','grants','cases','execution','payments','inspections',
                         'logs','environment','judgments','skipped')}
    db.update(xml={},pdf={})
    for rel, _, _, _ in manifest:
        try:
            path = (base / rel).resolve(strict=True)
            if path.is_relative_to(base) and path.stat().st_size <= _MAX:
                _ingest(db,path,path.read_bytes())
        except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError,
                ET.ParseError, zipfile.BadZipFile, csv.Error, RuntimeError):
            db['skipped'].append(rel)
    return db


def _catalog():
    directory = os.environ.get('MOYAN_EVIDENCE_ROOT','').strip()
    if not directory:
        return None
    base = Path(directory).resolve(strict=True)
    if not base.is_dir() or base.parent == base:
        return None
    files = []
    for path in base.rglob('*'):
        if (path.suffix.lower() in _FILES and path.is_file() and not path.is_symlink()
                and path.resolve().is_relative_to(base) and not path.name.startswith(('.', '~'))):
            stat = path.stat()
            files.append((path.relative_to(base), stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns))
    return _index(base,tuple(sorted(files))) if files else None


def _amount(v, unit='万'):
    text = _norm(v).replace(',','')
    found = re.fullmatch(r'(?:人民币|CNY|￥)?(\d{1,14}(?:\.\d{1,8})?)([亿万]?)(元)?(?:人民币|CNY)?', text)
    if not found:
        return None
    scale = found[2] or ('' if found[3] else unit)
    try:
        return Decimal(found[1])*{'亿':100000000,'万':10000,'':1,'元':1}[scale]
    except (KeyError,InvalidOperation):
        return None


def _identity(db, project, pages):
    reg = project.get('registration') or {}
    if reg.get('noCompany') is True:
        return None, 'unmatched', '尚无登记主体，留待核对设立计划。'
    org = _norm(project.get('org'))
    code = _norm(reg.get('creditCode'))
    if code and not _CODE.fullmatch(code):
        return None, 'ambiguous', '登记代码格式不完整，请核对申报表。'
    claims = set()
    for p in pages:
        raw = unicodedata.normalize('NFKC', _s(p.get('text'))).upper()
        claims.update(re.findall(r'(?:统一社会)?信用代码[\s:|]*([A-Z0-9]{18})(?![A-Z0-9])',raw))
    if not code and len(claims)==1 and org:
        code = next(iter(claims))
    if code and claims and code not in claims:
        return None, 'ambiguous','登记代码与材料明确列示的代码不一致，先核原件。'
    if not org and not code:
        return None, 'unmatched','请补全申报单位全称或登记代码。仅凭人名、简称或题名不归档。'
    if not org and len(claims)>1:
        return None, 'ambiguous','材料出现多个登记代码，需确认申报主体。'
    names = [r for r in db['firms'] if org and _norm(r[0]['Name'])==org]
    codes = [r for r in db['firms'] if code and _norm(r[0]['CreditCode'])==code]
    if org and code and (names or codes) and not any(r in names for r in codes):
        return None,'ambiguous','企业全称与登记代码未指向同一主体。请复核更名或录入差异。'
    if code and len(codes)>1 or not code and len(names)>1:
        return None,'ambiguous','存在重名或重复登记记录，请核对主体和底档版本。'
    if not (codes or names):
        return None,'unmatched','未精确命中本地登记记录。近似名称和人员关系不作归属依据。'
    return (codes or names)[0], 'matched', '企业全称和代码一致' if org and code else (
        '登记代码精确命中' if code else '企业全称唯一匹配，申报代码尚待复核')

def _clean_person(name):
    name = _norm(name)
    if name in ('不适用','未提供','未披露','暂无','保密','董事长','公司','未知','待确认','未明确'):
        return ''
    if re.fullmatch(r'[\u4e00-\u9fff·]{2,6}',name) and not re.search('单位|公司|中心|大学|法人|企业|实验室',name):
        return name
    return ''


def _organisation(s):
    return bool(re.search('公司|集团|中心|研究院|研究所|大学|学校|学院|事务所|合伙企业|实验室|有限公司',s))


def _staff_roles(company):
    yield company.get('OperName'),company.get('OperId'),'法定代表人','登记法定代表人，仅表明登记身份。'
    for person in company.get('Employees') or []:
        role = _label(person.get('Job'))[:28]
        if role:
            yield person.get('Name'),person.get('KeyNo'),'登记任职',role+'。登记任职不证明实际控制或实施许可。'
    for person in company.get('Partners') or []:
        ratio = _s(person.get('StockPercent'))
        if not re.fullmatch(r'\d{1,3}(?:\.\d{1,8})?%',ratio):
            continue
        yield person.get('StockName'),person.get('KeyNo'),'登记持股',ratio+'。仅为登记比例，另核表决安排。'


def _event_data(xml):
    if not xml:
        return []
    result = []
    for event in xml[0].iter('legal-event'):
        details = {e.get('label'):_s(e.text) for e in event.iter('event-detail')}
        date = _s(event.findtext('effective-date') or event.findtext('announcement-date'))
        title = _s(event.findtext('event-title'))
        result.append((event.get('code'),title,date,details))
    return result


def _ownership_claim(texts, ids):
    # Citing a patent number, confirming inventorship or claiming a licence does
    # not constitute an assertion of registered ownership.
    for text in texts:
        for part in re.split('[。；;！？\\n]',text):
            if not any(i in part for i in ids):
                continue
            if re.search('拟受让|正在转让|正在办理|许可|使用权|非自有|尚未|不拥有|对标|参考|竞品|计划|申请中|合作方|拟转让',part):
                continue
            if re.search(r'自有专利|独有专利|独立持有|(?:我司|本公司|本单位|申报单位|公司)(?:已|独家|独立)?(?:拥有|持有|享有专利权)|(?:权利人|专利权人)(?:为|是|:)(?:我司|本公司|本单位|申报单位)',part):
                return True
    return False




class _Report:
    def __init__(self, project, pages, db, identity):
        self.project, self.pages, self.db = project, pages, db
        self.firm, self.firm_tag, self.firm_pos = identity
        self.reg = project.get('registration') or {}
        self.name = _norm(self.firm['Name'])
        self.code = _norm(self.firm['CreditCode'])
        self.scope = _digest(project.get('id'),project.get('revision'),project.get('ownerId'),
                             self.name,self.code,self.firm_tag,self.reg,project.get('team'),project.get('title'),
                             project.get('summary'),pages)
        self.entries, self.risks, self.gates, self.files = [], [], {}, {}
        self.case_numbers = set()
        self.relationships = []
        self.text = _norm('\n'.join(_s(x) for x in [project.get('title'),project.get('summary'),
            self.reg.get('patent'),self.reg.get('goal'),self.reg.get('scene'),
            *(p.get('text') for p in pages)]))

        # Ignore citations explicitly identified as comparators. Only IP linked
        # to this application can seed cross-organization relationship edges.
        self.numbers = set()
        for hit in _NUMBER.finditer(self.text):
            left = re.split(r'[。;!?\n]',self.text[max(0,hit.start()-80):hit.start()])[-1]
            if re.search(r'(?:参考|对标|竞品|对比文献|比较对象|第三方检索|现有技术)(?:(?!核心授权|本项目|我司|本单位).)*$',left):
                continue
            self.numbers.add(hit.group())
        self.people_text = [('申报登记表',_norm(self.reg.get('division')))]
        self.people_text.extend(('第'+_s(p.get('page'))+'页',_norm(p.get('text'))) for p in self.pages)

    def edge(self, start, relation, end, item, detail):
        if (len(self.relationships)>=24 or not (start and relation and end and item)
                or any((i['from'],i['relation'],i['to'])==(start,relation,end) for i in self.relationships)):
            return
        self.relationships.append({'from':start,'relation':relation,'to':end,
                                   'ref':item['ref'],'detail':detail})

    def people(self):
        # Show per-case labels. Never expose person IDs, contact data or a full
        # directory. Namesake matches alone cannot bridge two organizations.
        self.org = _label(self.firm['Name'])
        self.roles = list(_staff_roles(self.firm))
        self.person_keys = {}
        self.labels = {}
        self.key_labels = {}
        self._profiles_seen = set()
        submitted = {}
        persons = set()
        for name,key,role,detail in self.roles:
            name = _clean_person(name)
            if name:
                persons.add(name)
                if key:
                    self.person_keys.setdefault(name,set()).add(key)
        for member in self.project.get('team') or []:
            if not isinstance(member,dict):
                continue
            name = _clean_person(member.get('name'))
            if name:
                persons.add(name)
                submitted[name] = _norm(member.get('role'))
        # A labelled person on the application may have no role in the registry.
        for _,text in self.people_text:
            for match in re.finditer(r'(?:^|[。;，,、|】])(?:本公司|本单位|本项目)?(?:实际控制人|实控人|技术负责人|技术专家|技术总监|研发负责人)[:为]([\u4e00-\u9fff]{2,4})(?=$|[。;，,、|])',text):
                name = _clean_person(match[1])
                if name and not re.search('公司|老师|人员|待核|保密|不详|未确定|不明确|暂无|未填|不清楚|不确定|另行',name):
                    persons.add(name)
        for p,_,_ in self.db['patents']:
            if any(_norm(p.get(k)) in self.numbers for k in ('公开（公告）号','申请号','申请公布号','授权公告号')):
                persons.update(n for n in map(_clean_person,_parts(p.get('发明人'))) if n and n in self.text)
        for name in sorted(persons):
            if len(self.person_keys.get(name,()))>1:
                continue
            self.labels[name] = f'{name[0]}＊ · P{len(self.labels)+1}'
            for k in self.person_keys.get(name,()):
                self.key_labels[k]=self.labels[name]
        values,edges=[],[]
        for name,key,role,detail in self.roles:
            name=_clean_person(name)
            label=self.labels.get(name)
            if not label or (role=='登记任职' and name not in self.text and name not in submitted
                             and name!=_norm(self.firm.get('OperName'))):
                continue
            values.append((role,label+' · '+detail))
            edges.append((label,role,self.org,detail))
        if edges:
            entry=self.add('工商登记','roles','check','与申报主体直接相关的登记身份',
                           f'已核对 {len(edges)} 条登记身份与持股关系。','法定代表人、持股人和实际控制人可为不同人员。',
                           self.firm_tag,self.firm_pos,[('登记主体',self.org),*values])
            for left,rel,right,detail in edges:
                self.edge(left,rel,right,entry,detail)
        for name,label in self.labels.items():
            for relation,role in [('申报实控人','实际控制人|实控人'),('申报技术岗位','技术负责人|技术总监|技术带头人|技术专家|技术顾问|首席科学家|研发负责人|研发总监|研发主管|总工程师|技术骨干')]:
                if re.search('非|并非|待确认|拟任|原任',submitted.get(name,'')):
                    continue
                hit = re.search(role,submitted.get(name,''))
                fields = [('申报位置','团队分工')]
                if not hit:
                    for locator,text in self.people_text:
                        hit=re.search(r'(?<![非不原拟])('+role+r')[:、为是]?'+re.escape(name),text)
                        if hit:
                            fields=[('申报位置',locator)]
                            break
                if not hit:
                    continue
                token = re.search(role,hit.group()).group()
                detail = ('申报所列实控关系待核，需表决权、协议或其他控制证据。' if relation=='申报实控人' else
                          '申报所列'+token+'，不直接证明专利权属。')
                entry = self.add('申报分工','roles','check',relation,label+' · '+token,detail,
                                 self.scope,len(self.entries)+1,[*fields,('对应人员',label),('所列分工',token)])
                self.edge(label,relation,self.org,entry,detail)

    def patent_links(self,p,no,own,owner,owner_codes,filed,events,cited):
        values,links=[],[]
        def link(start,rel,end,detail):
            links.append((start,rel,end,detail))
            values.append((rel,start+' → '+end+' · '+detail))
        if filed:
            link(self.org,'登记申请人',no,'只反映申请阶段。')
        if own:
            link(self.org,'共同权利人' if len(owner)>1 else '登记权利人',no,
                 '核对共有约定及处置权限。' if len(owner)>1 else '当前登记归属，不直接证明实施范围。')
        if cited:
            for name in _parts(p.get('发明人')):
                if name in self.labels:
                    link(self.labels[name],'同名发明人',no,'姓名与登记或申报人员相同，待核身份。发明署名不证明授权。')
        for holder,code in zip(owner,owner_codes):
            if not cited or not _organisation(holder) or holder==self.name:
                continue
            link(holder,'共同权利人' if len(owner)>1 else '登记权利人',no,'仅展示本案所引专利的登记权利主体。')
            # A bridge is only allowed through both matching company keys and
            # matching person keys. Do not traverse other portfolio holdings.
            found=[row for row in self.db['firms'] if _norm(row[0].get('Name'))==holder
                   and _norm(row[0].get('CreditCode'))==code and _CODE.fullmatch(code)]
            if len(found)!=1 or holder in self._profiles_seen:
                continue
            other,tag,pos=found[0]
            self._profiles_seen.add(holder)
            for name,key,role,detail in _staff_roles(other):
                label=self.key_labels.get(key)
                if not label or self.labels.get(_clean_person(name))!=label:
                    continue
                key_detail='两份工商登记的人员标识一致。'+detail+' 不据此推定两家企业互相授权。'
                ref=self.add('登记交叉核对','roles','check','本案权利人与申报方的共同登记人员',
                    label+' · '+role,key_detail,tag+self.firm_tag,pos,
                    [('本案所引专利',no),('申报方',self.org),('权利主体',holder),(role,label),('核对说明',key_detail)])
                self.edge(label,role,holder,ref,key_detail)
        disclosure=[]
        for code,title,date,parts in events:
            if (code in ('TA01','TR01') and self.name in _parts(parts.get('变更后权利人'))
                    and not re.search('申请中|待登记|未生效|尚未|撤回',title)):
                name='申请权转移登记' if code=='TA01' else '专利权转移登记'
                detail = '受让的是申请权，需另看授权结果。' if code=='TA01' else '授权后的转移登记，现时权属以最新记录为准。'
                link(self.org,name,no,(date+' · ' if date else '')+detail)
                disclosure.append(name)
            if (code=='EE01' and self.name in _parts(parts.get('受让人'))
                    and not re.search('申请中|待登记|未生效|尚未|撤回',title)):
                mode=next((t for t in ('独占','排他','普通') if t in parts.get('许可种类','')),'实施')
                label=mode+'许可备案'
                link(self.org,label,no,(date+' · ' if date else '')+'核查合同范围、期限及后续变更。许可不改变登记权利人。')
                disclosure.append(label)
        return values,links,disclosure

    def add(self, kind, field, signal, title, detail, reason, tag, pos, values, pdf=None):
        # Values are a small allowlist of original fields. Do not pass raw rows,
        # shared documents, registration contacts or unfiltered HTML to callers.
        lines = [f'{k}  {_label(v)}' for k,v in values if _s(v)]
        excerpt = '\n'.join([title, f'底档摘录 · {kind} · 记录位置 {pos}', '', *lines])
        ref = _digest(self.scope,field,tag,pos,excerpt,pdf[1] if pdf else None)[:36]
        if ref in self.files:
            return next(i for i in self.entries if i['ref']==ref)
        item = dict(kind=kind,field=field,signal=signal,title=title,detail=detail,reason=reason,
                    ref=ref,page=1,locator=f'记录 {pos}',format='pdf' if pdf else 'txt')
        self.entries.append(item)
        self.files[ref] = (excerpt, pdf)
        return item

    def gate(self, key, value, reason, evidence):
        self.gates[key] = {'value':value,'reason':reason,'evidence':[
            {'id':'case:'+e['ref'],'page':1,'name':e['title'],'quote':e['detail']} for e in evidence[:4]]}

    def exact(self, name, code):
        return _norm(name)==self.name and _norm(code)==self.code

    def registry(self, basis):
        c = self.firm
        values = [('登记名称',c['Name']),('统一社会信用代码',self.code),
                  ('登记状态',c.get('Status')),('成立日期',c.get('StartDate')),
                  ('核准日期',c.get('CheckDate')),('登记信息更新时间',c.get('UpdatedDate'))]
        status = _s(c.get('Status'))
        active = bool(re.search('存续|在业|正常|开业',status)) and not re.search('注销|吊销|撤销',status)
        item = self.add('工商登记','entity','support' if active else 'check','申报主体登记核对',
                        f'{self.firm["Name"]} · {status or "状态待核"}',basis,
                        self.firm_tag,self.firm_pos,values)
        self.gate('entity',True if active else None,basis,[item])
        differences, texts = [], []
        for key,label,attr in [('registered','注册资本','RegisteredCapital'),('paid','实缴资本','PaidUpCapital'),
                               ('insured','参保人数','InsuredCount'),('founded','成立日期','StartDate'),
                               ('legal','法定代表人','OperName')]:
            val = _s(c.get(attr))
            if not val:
                continue
            submitted = _s(self.reg.get(key))
            if key in ('registered','paid'):
                unit = _s(c.get(attr+'Unit')) or '万'
                amount = _amount(val,unit)
                if amount is None:
                    continue
                shown = f'{val}{unit}' + ('' if unit.endswith('元') else '元')
                a,b = amount,_amount(submitted)
            elif key=='insured':
                a,b = _norm(val).rstrip('人'),_norm(submitted).rstrip('人')
                shown = a+'人'
            elif key=='founded':
                a,b = re.sub(r'\D','',val[:10]),re.sub(r'\D','',submitted)
                shown = val[:10]
            else:
                a,b,shown = _norm(val),_norm(submitted),val
                if not submitted:
                    continue
            if key=='legal' and submitted and a!=b:
                self.risks.append('申报与登记中的法定代表人不同，请核对变更时间。')
            elif submitted and b is not None and a!=b:
                differences.append(label)
            if key!='legal':
                texts.append(label+shown)
                values.append((label, shown))
        if texts:
            reason = ('与登记表不一致：'+'、'.join(differences)+'，请核实期次和单位。' if differences else
                      '核对采集期次。注册与实缴金额均不能直接折算为建设期可用资金。')
            self.add('工商登记','registration','conflict' if differences else 'check','资本与登记信息',
                     '，'.join(texts),reason,self.firm_tag,self.firm_pos,values)
            if differences:
                self.risks.append(reason)
        shares = [_s(r.get('StockPercent')) for r in c.get('Partners') or [] if r.get('StockPercent')]
        if shares:
            shares.sort(key=lambda x:float(x.rstrip('%')) if re.fullmatch(r'\d{1,3}(\.\d+)?%',x) else 0,reverse=True)
            self.add('工商登记','equity','check','登记股东与持股结构',
                     f'列示 {len(shares)} 项持股比例，最高一项为 {shares[0]}。',
                     '登记持股不等于实际控制，另核表决安排与代持情况。',self.firm_tag,self.firm_pos,
                     [('登记主体',c['Name']),*[(f'持股比例 {i}',v) for i,v in enumerate(shares,1)]])
        for key,label in [('ExceptionList','经营异常'),('PenaltyList','行政处罚')]:
            for i,row in enumerate(c.get(key) or [],1):
                resolved = bool(row.get('RemoveDate'))
                detail = '有历史记录，已列明移出日期。' if resolved else '查见登记记录，处理状态需复核。'
                self.add('工商登记','compliance','check',label,detail,'区分当前状态和历史事项。',
                         self.firm_tag,f'{self.firm_pos}-{i}',[('登记主体',c['Name']),
                         ('列入原因',row.get('IncludeReason')),('列入日期',row.get('IncludeDate')),
                         ('移出日期',row.get('RemoveDate')),('移出原因',row.get('RemoveReason'))])

    def patents(self):
        numbers = self.numbers
        core = set(_NUMBER.findall(_norm(self.reg.get('patent'))))
        for group in re.finditer(r'(?:核心授权专利|核心专利号|自有专利号)[:：]?(.{1,160})', self.text):
            core.update(_NUMBER.findall(re.split('验证目标|对标|参考|竞品|对比文献', group[1])[0]))
        matched, blockers = set(), []
        rows = sorted(self.db['patents'],key=lambda e:not any(_norm(e[0].get(k)) in numbers
            for k in ('公开（公告）号','申请号','申请公布号','授权公告号')))
        for p,tag,pos in rows:
            aliases = {_norm(p.get(k)) for k in ('公开（公告）号','申请号','申请公布号','授权公告号')} - {''}
            aliases |= {'ZL'+a for a in aliases if re.fullmatch(r'\d{12}\.[\dX]',a)}
            cited = aliases & numbers
            owner = _parts(p.get('当前权利人'))
            owner_codes = _parts(p.get('当前权利人统一社会信用代码'))
            applicant = _parts(p.get('申请人'))
            own = (self.name,self.code) in zip(owner,owner_codes)
            filed = (self.name,self.code) in zip(applicant,_parts(p.get('申请人统一社会信用代码')))
            if not (own or filed or cited):
                continue
            matched |= cited
            no = _norm(p.get('授权公告号') or p.get('公开（公告）号') or p.get('申请公布号'))
            if not no:
                continue
            status, record = _s(p.get('当前法律状态')), _s(p.get('登记事项'))
            details = [status or '状态待核']
            reason = '材料明确引用此编号。' if cited else '按企业全称和登记代码关联。'
            if own:
                details.append('申报单位为共同权利人' if len(owner)>1 else '当前权利人与申报单位一致')
                if not filed:
                    details.append('原申请人与现权利人不同')
            elif owner and self.name not in owner:
                details.append('当前权利人不含申报单位')
            elif filed and not owner:
                details.append('仅查见申请人，未确认授权')
            else:
                details.append('权利人身份待复核')
            xml = self.db['xml'].get(no)
            events = _event_data(xml)
            link_fields,links,notes = self.patent_links(p,no,own,owner,owner_codes,filed,events,cited)
            details.extend(notes)
            licenced = any('许可备案' in x for x in notes)
            direct_claim = _ownership_claim([self.text],cited) if cited else False
            # A missing link, an inventor name, or another holder does not prove
            # that an applicant lacks a licence. Require a contradictory claim.
            conflict = bool(direct_claim and owner and self.name not in owner
                            and all(_organisation(x) for x in owner)
                            and '有效' in status and not licenced)
            flags = [s for s in ('质押','独占','许可','保全','无效','终止') if s in record+status]
            if record and record not in ('无','-','—'):
                details.append('登记事项：' + ('、'.join(flags) if flags else '另有登记事项待查'))
            issue = not own or len(owner)>1 or bool(flags) or licenced or '有效' not in status
            if conflict:
                reason += '材料明示自有，但当前登记为其他主体。核对后续变更，实施权另查许可。'
            elif licenced:
                reason += '已有许可备案，核对许可期限、使用范围及共有约定。'
            elif cited and not own:
                reason += '未确认申报方与权利人的授权关系，补核合同或转让登记。'
            elif issue:
                reason += '复核共有、授权阶段和实施范围，不能仅凭发明人或申请人认定权属。'
            else:
                reason += '尚需核职务成果、许可范围和权属争议。'
            values = [(k,p.get(k)) for k in ('名称','申请号','申请日','申请公布号','授权公告号','授权公告日','申请人',
                       '当前权利人','当前申请人','当前法律状态','登记事项','最新法律状态公告日','最新事务代码')]
            values = [(k,'、'.join(x if _organisation(x) else self.labels.get(x, '个人（已隐去）')
                       for x in _parts(v)) if k in ('申请人','当前申请人','当前权利人') else v)
                      for k,v in values if k!='登记事项']
            if flags:
                values.append(('事项类型','、'.join(flags)))
            values.extend(link_fields)
            if xml:
                root,x_tag,_ = xml
                tag += x_tag
                for event in root.iter('legal-event'):
                    values.append(('法律事件',_s(event.findtext('announcement-date'))+' '+_s(event.findtext('event-title'))))
                    for part in event.iter('event-detail'):
                        if part.get('label') in ('变更事项','许可种类','状态'):
                            values.append((part.get('label'),part.text))
            entry = self.add('专利登记','ip','conflict' if conflict else ('check' if issue else 'support'),
                             no+' · '+_s(p.get('名称'))[:85],'，'.join(details),reason,tag,pos,values)
            for start,relation,end,detail in links:
                self.edge(start,relation,end,entry,detail)
            if cited and issue:
                blockers.append(entry)
                if conflict or '质押' in flags or '保全' in flags:
                    self.risks.append(no+' · '+'，'.join(details))
            pdfs = self.db['pdf'].get(no,[])
            if xml and len(pdfs)==1 and cited and _NUMBER.fullmatch(no):
                self.add('专利原件','patent_text','check',no+' · 公开文本',
                         '材料引用编号与专利登记表、公开文本一致。','查技术方案与权利要求，现时权属另查登记事件。',
                         tag,pos,[],pdfs[0])
        missing = (core & self.numbers) - matched
        if missing:
            self.risks.append(f'{len(missing)} 个申报核心专利编号未在当前底档命中，需复查编号或更新资料。')
        if blockers or missing:
            self.gate('ip',None,'核心权属、登记限制或所引编号尚待查明。',blockers)

    def grants(self):
        title = _norm(self.project.get('title'))
        principals = {_norm(x.get('name')) for x in self.project.get('team',[]) if isinstance(x,dict)}
        for g,tag,pos in self.db['grants']:
            ident,code = _norm(g.get('承担单位')),_norm(g.get('统一社会信用代码'))
            name,pi = _norm(g.get('项目名称')),_norm(g.get('项目负责人'))
            num = _norm(g.get('项目编号'))
            exact = self.exact(ident,code)
            same_title = bool(name and len(name)>=8 and (name==title or name in self.text))
            same_person = len(pi)>=2 and (pi in principals or pi in self.text)
            near = False
            if same_person and 12<=len(name)<=160:
                near = difflib.SequenceMatcher(None,name,self.text[:100000],autojunk=False).find_longest_match().size>=12
            if not exact and not (same_person and (near or same_title or (num and num in self.text))):
                continue
            kind,state = _s(g.get('财政资金类别')),_s(g.get('拨付状态'))
            municipal = kind.startswith('市级')
            funded = bool(re.search(r'已拨付|已拨\d|已到账|拨付完毕|一次拨清',_norm(state))) and '未拨' not in state
            conflict = exact and same_title and municipal and funded
            reason = ('承担单位、项目题名及市级拨付记录一致，核对是否为同一内容。' if conflict else
                      '单位相同，其他项目或其他财政层级不按重复资助认定。' if exact else
                      '负责人同名且技术题名重合，承担单位不同。请核对任务书、技术指标与资金使用范围。')
            values = [(k,g.get(k)) for k in ('项目编号','项目名称','财政资金类别','拨付状态','执行期','公示日期')]
            entry = self.add('专项公示','subsidy','check','同单位专项记录' if exact else '相似项目待核',
                ' · '.join([kind,_s(g.get('项目名称')),state]),reason,tag,pos,values)
            if municipal and (same_title or near):
                self.risks.append(reason)
                self.gate('subsidy',None,reason,[entry])

    def judicial(self):
        for (number, text),tag,pos in self.db['judgments']:
            party = re.search(r'(被执行人|申请执行人|原告|被告|被申请人|申请人):?'+re.escape(self.name)+r'(?=[,。;、(])',text)
            if not party or self.code not in text[party.start():party.end()+200]:
                continue
            doc = next((t for t in ('民事判决书','执行裁定书','民事调解书','民事裁定书') if t in text),'司法文书')
            state = '撤诉裁定' if '裁定如下' in text and '撤诉' in text else doc
            self.case_numbers.add(number)
            self.add('司法文书','legal','check',number,party[1]+' · '+state,
                     '案号、当事人身份及登记代码对应。调解、撤诉和判决应分开，另核履行记录。',
                     tag,pos,[('案号',number),('文书类别',doc),('诉讼地位',party[1]),('主体',self.name)])
        for record,tag,pos in self.db['cases']:
            party = next((p for p in record.get('当事人',[]) if self.exact(p.get('名称'),p.get('证照号'))),None)
            if not party:
                continue
            number = _norm(record['案号'])
            self.case_numbers.add(number)
            item = self.add('诉讼进度','legal','check',number,' · '.join([_s(party.get('地位')),
                     _s(record.get('案由')),_s(record.get('诉讼状态'))]),'受理或争议金额不等于生效裁判结果。',
                     tag,pos,[(k,record.get(k)) for k in ('案号','受理法院','案由','查询日期','诉讼状态','开庭日期','结案日期')])
            if not record.get('结案日期'):
                self.risks.append('诉讼进度待核 · '+item['detail'])
        for row,tag,pos in self.db['payments']:
            number=_norm(row['案号'])
            recipient = self.exact(row.get('收款人'),row.get('收款方证照号'))
            payer = _norm(row.get('义务人'))==self.name and number in self.case_numbers
            if recipient or payer:
                self.add('履行记录','legal','check',number+' · 款项登记',
                         ('收款方' if recipient else '义务人')+' · '+_s(row.get('登记状态')),
                         '仅反映该案本次登记，不能扩大到其他案件。',tag,pos,
                         [(k,row.get(k)) for k in ('案号','文书','入账日','合计元','履行方式','登记状态')])
        for query,tag,pos in self.db['execution']:
            q,result = query.get('condition') or {},query.get('result') or {}
            if not self.exact(q.get('pname'),q.get('idCard')):
                continue
            if result.get('total')==0:
                self.add('执行查询','legal','check','执行查询快照','该次指定条件返回零条。',
                         '限该次条件与时点，不能推断无其他司法记录。',tag,pos,
                         [('查询主体',self.name),('查询范围',q.get('searchRole')),('记录数',0)])
            for j,row in enumerate(result.get('list') or [],1):
                if self.exact(row.get('pname'),row.get('cardNum')):
                    self.add('执行查询','legal','check',_s(row.get('caseNo')),_s(row.get('status')),
                             '执行、失信和限制措施需分别核对。',tag,f'{pos}-{j}',
                             [(k,row.get(k)) for k in ('caseNo','courtName','status','closeType','closeDate')])

    def compliance(self):
        for row,tag,pos in self.db['inspections']:
            if self.exact(row.get('企业名称'),row.get('统一社会信用代码')):
                self.add('行政检查','environment','check',_s(row.get('类别'))+' · '+_s(row.get('检查日期')),
                         _s(row.get('状态')),'检查、处理及复查应结合阅读，不能将一般检查视为处罚。',
                         tag,pos,[(k,row.get(k)) for k in ('检查日期','类别','处理措施或文书','罚款金额元','复查记录','状态')])
        for row,tag,pos in self.db['environment']:
            if self.exact(row.get('建设单位'),row.get('统一社会信用代码')):
                detail = ' · '.join(_s(row.get(k)) for k in ('办理进度','验收结果及其他说明'))
                self.add('环境审批','environment','check','环评与验收进度',detail,
                         '受理、公示和批复不能替代竣工验收材料。',tag,pos,
                         [(k,row.get(k)) for k in ('项目名称','环评批复文号','批复日期','办理进度','验收结果及其他说明')])
                if re.search('尚无|未见|未验收',detail):
                    self.risks.append('竣工验收材料待核，不能仅凭环评批复认定已验收。')
        logs = [(r,t,p) for r,t,p in self.db['logs'] if self.exact(r[0],r[1])]
        if logs and 'TIMEOUT' in logs[-1][0][2]:
            row,tag,pos = logs[-1]
            self.add('采集记录','environment','check','外部采集超时','当前记录未能取回结果。',
                     '超时不能作为未发现问题的依据。',tag,pos,[('查询主体',self.name),('采集结果',row[2])])
            self.risks.append('外部资料采集超时，需重查。')


def _run(project,pages):
    db = _catalog()
    if not db or not db['firms']:
        return {'matches':[],'relationships':[],'status':'unavailable','summary':'本机登记底档不可用，无法执行主体核对。',
                'gates':{},'risks':[],'counts':dict(support=0,check=0,conflict=0)},{}
    identity,status,summary = _identity(db,project,pages)
    result = dict(matches=[],relationships=[],status=status,summary=summary,gates={},risks=[],counts=dict(support=0,check=0,conflict=0))
    if not identity:
        if status=='ambiguous':
            result['risks'].append(summary)
        return result,{}
    report = _Report(project,pages,db,identity)
    report.registry(summary)
    report.people()
    report.patents()
    report.grants()
    report.judicial()
    report.compliance()
    if db['skipped']:
        report.risks.append('部分底档未能解析，不能将无命中视为不存在。')
    for item in report.entries:
        result['counts'][item['signal']] += 1
    report.entries.sort(key=lambda item: 0 if item['signal']=='conflict' else 1)
    result.update(matches=report.entries,relationships=report.relationships,risks=list(dict.fromkeys(report.risks)),gates=report.gates,
                  summary=f'{summary}。本机命中 {len(report.entries)} 条，需留意 {len(report.risks)} 项。')
    return result,report.files


def search(project,pages):
    """Call only in a purpose-approved staff review, never on public user input."""
    try:
        return _run(project,pages)[0]
    except (OSError,ValueError,TypeError,AttributeError,KeyError,IndexError):
        return dict(matches=[],relationships=[],risks=[],status='unavailable',summary='本机底档暂不可读取，请检查格式。',
                    gates={},counts=dict(support=0,check=0,conflict=0))


def source(project,pages,ref):
    """Re-resolve the current submission and evidence before releasing this one record."""
    if not project.get('id') or not isinstance(ref,str) or not re.fullmatch(r'(?:case:)?[a-f0-9]{36}',ref):
        return None
    try:
        row = _run(project,pages)[1].get(ref.removeprefix('case:'))
        if row:
            excerpt,pdf = row
            if not pdf:
                return excerpt.encode('utf-8-sig'),'evidence.txt'
            path,digest = pdf
            root = Path(os.environ['MOYAN_EVIDENCE_ROOT']).resolve(strict=True)
            if not path.is_symlink() and path.resolve(strict=True).is_relative_to(root) and path.stat().st_size<=_MAX:
                data = path.read_bytes()
                if digest==hashlib.sha256(data).hexdigest():
                    return data,'publication.pdf'
    except (OSError,ValueError,TypeError,AttributeError,KeyError,IndexError):
        pass
    return None
