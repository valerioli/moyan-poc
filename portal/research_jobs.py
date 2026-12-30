"""Project-bound source snapshots, evidence review and background collection."""
import concurrent.futures
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from urllib.parse import urlparse
import research_sources
import enterprise_check as enterprise

POOL=concurrent.futures.ThreadPoolExecutor(2, thread_name_prefix='moyan-evidence')
LOCK=threading.Lock()
PENDING=set()
DEADLINE=1200

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS research_tasks(
     job TEXT PRIMARY KEY,pid TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
     rev INT, actor TEXT, signature TEXT, created INT, updated INT, phase TEXT,
     notice TEXT, result BLOB, UNIQUE(pid,signature))""")

    db.execute('''CREATE TABLE IF NOT EXISTS research_delivery(
     job TEXT PRIMARY KEY REFERENCES research_tasks(job) ON DELETE CASCADE,
     enabled INTEGER, seen INTEGER DEFAULT 0, mail TEXT DEFAULT '', summary TEXT DEFAULT '')''')

def version(project,files):
    inputs=sorted((x['id'],x['digest']) for x in files if x['kind'] in ('bp','internal','tech','market'))
    return hashlib.sha256(json.dumps([project['id'],project['revision'],inputs]).encode()).hexdigest()

def approve(project,pages):
    # Candidate identifiers only. Never accept a search string supplied by a browser.
    body='\n'.join(row['text'][:12000] for row in pages)[:350000]
    patents=list(dict.fromkeys(re.findall(r'(?<![A-Za-z0-9])(?:CN|US|EP|WO|KR|JP)\d{6,12}[A-Z]\d?(?![A-Za-z0-9])',body)))[:6]
    org=(project.get('org') or '').strip()
    company=[org] if re.fullmatch(r'[\u4e00-\u9fffA-Za-z（）() ]{2,48}(?:有限公司|研究院|大学|股份公司)',org) else []
    if enterprise.classify(project) in ('simulated','absent','team','invalid'):
        company=[]
    people=[]
    for row in project.get('team') or []:
        name=(row.get('name') or '').strip()
        if not re.fullmatch('[一-鿿]{2,4}',name):continue
        # Require an explicit public academic affiliation with a recognized title.
        match=re.search(r'([一-鿿]{2,15}(?:大学|研究院|科学院))[^，。\n]{0,10}?(?:'+re.escape(name)+r'(?:教授|研究员)|(?:教授|研究员)[： ]?'+re.escape(name)+')',body)
        if match:people.append({'name':name,'org':match[1]})
    return dict(patents=patents,companies=company,people=people[:3])

def _uniq(rows):
    return list(dict.fromkeys(rows))

def registry(project,pages,items):
    org=(project.get('org') or '').strip()
    rows=[];owners=[];matched=False
    origin=enterprise.classify(project)
    if origin in ('absent','simulated','team'):
        return dict(status=enterprise.MESSAGES[origin],state=origin,rows=[],owners=[])
    for page in pages:
        if page.get('kind')!='internal':continue
        t=page['text']
        if not (org and org in t and re.search(r'工商|公示系统|企查查|天眼查|企业信用|工商登记',page['name']+t)):continue
        ctx=dict(source=page['id'],page=page['page'],detail='内部导入，需核对公示日期与主体')
        for label in ('注册资本','实缴资本','参保人数','法定代表人','统一社会信用代码','成立日期','历史融资','行政处罚','司法案件'):
            m=re.search(label+r'[\t ：:]*([^\n|；，\t]{1,40})',t)
            if m:rows.append(dict(label=label,value=m[1].strip(),**ctx))
        for m in re.finditer(r'(?:股东|投资人)[ ：:\t]+([一-鿿()（）A-Za-z]{2,50})[ 。：:\t，、|]*(?:持股比例|持股)?[ ：:\t]*(\d+(?:\.\d+)?[%％])',t):
            owners.append(dict(name=m[1],share=m[2],**ctx))
    for x in items:
        if not org or len(org)<4:break
        if x.get('kind')=='registry' and x.get('registration',{}).get('Name')==org:
            code=(project.get('registration') or {}).get('creditCode')
            if code and x['registration'].get('CreditCode')!=code:
                origin='mismatch'
                continue
            matched=True
            ctx=dict(source=x['id'],page=0,detail=('企查查 735 · '+x.get('at','')[:10] if x.get('provenance')=='local_registry' else '企业公示登记摘录'))
            for k,label in [('Status','登记状态'),('StartDate','设立日期'),('RegistCapi','注册资本'),('Province','登记省份'),('UpdatedDate','更新日期'),('CreditCode','统一社会信用代码')]:
                if x['registration'].get(k):rows.append(dict(label=label,value=x['registration'][k],**ctx))
            for partner in x.get('corporateShareholders',[]):
                owners.append(dict(name=partner['name'],share=partner.get('percent') or '未披露',**ctx))
        elif x.get('owner')==org or x.get('applicant')==org:
            rows.append(dict(label='专利署名',value=x.get('patent',''),source=x['id'],page=0,detail='仅核对公开专利署名'))
        elif x.get('kind')=='filing' and org in x.get('excerpt',''):
            rows.append(dict(label='公告提及',value=x['title'],source=x['id'],page=x.get('page',0),detail='公告提及不代表股东关系'))
    state='ok' if matched else origin or 'setup'
    status=enterprise.MESSAGES[state]
    if matched and not (project.get('registration') or {}).get('creditCode'):
        status='名称一致，尚缺申报信用代码核对。'
    if not matched and rows and state!='mismatch':
        status='已定位材料中的登记线索，尚待独立回执。'
    return dict(status=status,state=state,rows=rows,owners=owners)


def company_view(project,pages,items):
    """Only overlay the local receipt for the submitted company or a cited public peer."""
    state,receipt=enterprise.state(project)
    entry,blob=enterprise.item(receipt)
    company=registry(project,pages,items+([entry] if entry else []))
    if company['state'] not in ('ok','mismatch') and not company['rows']:
        company.update(state=state,status=enterprise.MESSAGES[state])
    peer=enterprise.peer(items)
    if peer and peer['name']!=project.get('org'):
        ref=dict(org=peer['name'],registration={'creditCode':peer['code']})
        other,proof=enterprise.state(ref)
        if proof and not entry:
            entry,blob=enterprise.item(proof)
            related=registry(ref,[],[entry])
            peer.update(rows=related['rows'],owners=related['owners'],verified=True)
        company['peer']=peer
    return company,entry,blob

def claims(paper,items):
    # A paper, product sheet or a patent found by keyword alone does not
    # independently verify a project's performance, rights or market share.
    keys=[]
    for x in paper.get('external',{}).get('matches',[]):
        if not x.get('ref') or not x.get('title'):continue
        if x.get('signal') not in ('support','conflict'):continue
        keys.append(dict(claim=x['title'],label='底档核对',state='有外证' if x['signal']=='support' else '发现反证',
                         source=x['ref'],page=x.get('page',0),detail=x.get('reason','')))
    for x in paper['rubric']['items']:
        refs=x.get('evidence') or []
        ref=refs[0] if refs else {}
        keys.append(dict(claim=ref.get('quote') or x['reason'],label=x['label'],state='自述待验' if refs else '待补证',
                         source=ref.get('id',''),page=ref.get('page',0),detail=x['reason']))
    v=sum(r['state']=='有外证' for r in keys);c=sum(r['state']=='发现反证' for r in keys)
    total=len(keys)
    return dict(verified=v,contradicted=c,pending=total-v-c,total=total,rate=round(100*(v+c)/total,1) if total else None,rows=keys)

def safe_file(root,item):
    path=(root/item['file']).resolve()
    if not path.is_relative_to((root/'originals').resolve()) or not path.is_relative_to(root.resolve()):
        raise ValueError('Invalid archive path')
    if not path.is_file() or path.stat().st_size>64*1024**2:raise ValueError('Missing archive')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:raise ValueError('Archive changed')
    return path

def finish(project,pages,paper,folder,data,update=lambda e:None):
    import research_analysis
    update(dict(message='第三轮 · 对齐工况、核对市场假设与权属',captured=len(data['items'])))
    import evidence_checks
    primary=[p for p in pages if p.get('kind') not in ('tech','market')]
    analysis=research_analysis.analyze(project,primary,data,folder)
    sector=research_analysis._sector(project,primary)
    analysis['calculations']=evidence_checks.calculate(sector,[p for p in pages if p.get('kind')!='internal'])
    if sector in evidence_checks.NEXT:
        analysis['nextCheck'],analysis['marketGap']=evidence_checks.NEXT[sector]
    good=[];seen=set()
    for item in data['items']:
        if item.get('excerpt'):
            item['excerpt']=re.sub(r'<[/!A-Za-z][^>]*(?:>|$)',' ',str(item['excerpt']))
        try:
            safe_file(folder,item)
            if item['id'] not in seen:
                seen.add(item['id']);good.append(item)
        except (OSError,KeyError,ValueError):
            data['errors'].append({'source':item.get('title','归档'),'reason':'快照校验失败'})
    analysis['marketEvidence']=[dict(label=x.get('source') or '同行资料',value=x['title'],detail=x['excerpt'][:370],
                                     source=x['id'],page=x.get('page',1)) for x in good
                                     if x.get('provenance')=='verified_catalog' and x.get('excerpt') and
                                     (x.get('kind') in ('filing','market') or x.get('industryContext'))]
    synthesis=dict(status='未运行 · 仅作本机证据对照',sections=[])
    deep=dict(status='partial',items=good,analysis=analysis,
              company=registry(project,pages,good),verification=claims(paper,good),synthesis=synthesis,
              errors=data['errors'],plan=data.get('plan',{}),events=data.get('events',[]))
    return deep

def summary(deep):
    fields=('id','kind','provenance','title','url','at','sha256','mime','source','size','page','patent','owner','status','applicant',
            'publication','claim','holderCheck','institution','direct','citedPatent','doi','authors','journal','authorOrgMatch','citedBy','retractionNotice')
    rows=[]
    for x in deep['items']:
        q={k:v[:360] if isinstance(v,str) else v for k,v in x.items() if k in fields}
        q['excerpt']=str(x.get('excerpt',''))[:600]
        rows.append(q)
    return dict(items=rows,analysis={k:v for k,v in deep['analysis'].items() if k!='evidence'},
                company=deep['company'],verification=deep['verification'],synthesis=deep['synthesis'],
                errors=_uniq(x.get('source','未响应')[:120] if isinstance(x,dict) else '来源未响应' for x in deep['errors'])[:18])


def _valid(service,db,u,row):
    if not row or row['actor']!=u['id'] or u['role']!='staff':return None
    pid=row['pid']
    live=service.projects.info(db,pid,u)
    if not live or row['rev']!=live['revision'] or live['status'] in ('returned','draft'):return None
    files=[dict(x) for x in db.execute('SELECT fid AS id,kind,digest FROM files WHERE pid=? AND rev<=?',(pid,row['rev']))]
    if version(dict(live,id=pid),files)!=row['signature']:return None
    return live

def messages(service,db,u,d,op):
    service.check(u['role']=='staff')
    lookup="""SELECT t.*,a.seen,a.mail,a.enabled,a.summary FROM research_tasks t
    JOIN research_delivery a ON t.job=a.job WHERE t.actor=? AND t.phase!='stale'"""
    if op!='deepinbox':
        row=db.execute(lookup+' AND t.job=?',(u['id'],service.text(d.get('job'),64))).fetchone()
        service.check(_valid(service,db,u,row))
        if op=='deepread':
            if row['phase'] in ('ready','partial','failed'):
                db.execute("UPDATE research_delivery SET seen=1 WHERE job=?",(row['job'],))
            return {'ok':True}
        service.check(row['mail'] and op=='deepmail')
        from research_mail import preview
        root=service.DB.parent/'research'/row['pid']/row['job']
        return {'text':preview(root)}
    items=[]
    for row in db.execute(lookup+' ORDER BY t.updated DESC',(u['id'],)):
        live=_valid(service,db,u,row)
        if not live:continue
        pid=row['pid'];job=row['job']
        submitted=db.execute("SELECT submitted FROM projects WHERE id=?",(pid,)).fetchone()[0]
        title=json.loads(submitted).get('title') or '未命名项目'
        phase=row['phase']
        alert=row['summary']
        if phase in ('queued','running') and time.time()-row['created']>DEADLINE+10:
            phase='failed';alert='任务已中断，请在原项目重试'
            db.execute("UPDATE research_tasks SET phase='failed',updated=? WHERE job=?",(int(time.time()),job))
            db.execute("UPDATE research_delivery SET summary=? WHERE job=?",(alert,job))
        if not row['enabled'] and phase not in ('queued','running'):continue
        items.append(dict(job=job,id=pid,title=title,version=live['version'],phase=phase,notice=json.loads(row['notice']),
                          updated=row['updated'],read=bool(row['seen']),summary=alert,mail=row['mail'],notify=bool(row['enabled'])))
    return {'items':items}

def _scan_facts(deep):
    # Derived only after local documents and catalog entries have been checked.
    patents=[x for x in deep['items'] if x.get('kind')=='patent']
    return dict(patentChecks=sum(bool(x.get('patent')) for x in patents),
                patentGaps=sum(not x.get('owner') or not x.get('claim') for x in patents),
                catalog=sum(x.get('provenance')=='verified_catalog' for x in deep['items']),
                registryMatches=len(deep.get('company',{}).get('rows',[])),
                organizations=deep.get('company',{}).get('status',''),
                auditSteps=3,bygroup=next((e['bygroup'] for e in reversed(deep.get('events',[])) if e.get('bygroup')),{}))

def completed_notice(deep,pages,elapsed):
    a=deep['analysis'];v=deep['verification']
    counts={}
    for x in deep['items']:counts[x['kind']]=counts.get(x['kind'],0)+1
    return dict(pct=100,round=3,message='已完成来源校验' if deep['items'] else '未检索到可用原件',
        captured=len(deep['items']),elapsed=round(elapsed,1),counts=counts,pages=len(pages),**_scan_facts(deep),
        claims=v['total'],verified=v['verified'],pending=v['pending'],flags=len(set(a.get('flags',[]))),
        competitors=len(a.get('competitors',[])),formulas=sum(len(x['steps']) for x in a.get('markets',[])),
        recent=[{k:x.get(k,'') for k in ('at','source','title','sha256','kind')} for x in sorted(deep['items'],key=lambda i:i.get('at',''),reverse=True)[:6]])

def send_record(service,u,job,project,home,phase,output,recipient,duration):
    from research_mail import create
    with closing(service.connect()) as db,db:
        row=db.execute('SELECT * FROM research_tasks WHERE job=?',(job,)).fetchone()
        if not _valid(service,db,u,row):return
    try:
        mail=create(home,project,output,phase,recipient=recipient,duration=duration)
        status=mail['status'] if (home/'notifications'/'research.eml').is_file() else ''
    except Exception:
        status=''
    with closing(service.connect()) as db,db:
        db.execute('UPDATE research_delivery SET mail=? WHERE job=?',(status,job))

def review_allowed(files,plan):
    # Release of an individual sample and consent in the staff UI are both required.
    docs=[d for d in files if d.get('kind') in ('bp','internal')]
    if len(docs)!=1 or docs[0]['kind']!='bp' or plan.get('people') or plan.get('companies'):return False
    if os.getenv('MOYAN_SERVER_PARSE')!='1' or os.getenv('MOYAN_RESEARCH_SYNTHESIS')!='1':return False
    hashes={s.strip().lower() for s in os.getenv('MOYAN_SYNTHESIS_BP_SHA256','').split(',') if re.fullmatch('[a-fA-F0-9]{64}',s.strip())}
    return bool(docs[0].get('digest') in hashes and os.getenv('GONKA_API_KEY') and os.getenv('GONKA_MODEL'))

def crosscheck(output,pages,home,save,t):
    import research_synthesis
    left=DEADLINE-(time.monotonic()-t)-8
    if left<10 or not output['items']:return
    save(dict(message='第三轮 · 根据原页和公开摘要生成质询',round=3,pct=93,auditSteps=1,captured=len(output['items'])))
    try:
        answer=research_synthesis.analyze(pages,output,home,timeout=min(540,left))
    except Exception:
        answer=dict(status='未取得可核验正文，保留原始资料',sections=[])
    output['synthesis']=answer
    if len(answer.get('sections') or [])==7:
        output['status']='ready'

def enqueue(service,db,u,project,files,pages,paper,approved,notify=True,recipient='',synthesis=False,automatic=False,extend=False):
    pid=project['id'];rev=project['revision'];sig=version(project,files)
    job=secrets.token_hex(16);now=int(time.time())
    row=db.execute('SELECT * FROM research_tasks WHERE pid=? AND signature=?',(pid,sig)).fetchone()
    previous_output=None
    if row and extend and not automatic and row['phase']=='partial' and row['result']:
        prior=json.loads(service.unseal(row['result'],row['job']))
        if prior.get('auto'):
            previous_output=(row['job'],prior)
            db.execute('UPDATE research_tasks SET signature=? WHERE job=?',('prior:'+row['job'],row['job']))
            row=None
    if row and row['phase'] not in ('failed','stale'):return row['job']
    if row:db.execute('DELETE FROM research_tasks WHERE job=?',(row['job'],))
    service.check(db.execute("SELECT count(*) FROM research_tasks WHERE phase IN ('queued','running')").fetchone()[0]<8,'当前有多项深研任务，请稍后再试',429)
    db.execute('INSERT INTO research_tasks VALUES(?,?,?,?,?,?,?,?,?,?)',
               (job,pid,rev,u['id'],sig,now,now,'queued','{}',None))
    db.execute('INSERT INTO research_delivery(job,enabled) VALUES (?,?)',(job,int(notify)))
    if automatic:
        db.execute('INSERT INTO automatic_jobs(job) VALUES(?)',(job,))
    service.log(db,u,pid,'research',job)
    home=service.DB.parent/'research'/pid/job
    db.commit()
    previous={}
    def save(event,phase='running',result=None):
        with closing(service.connect()) as cx,cx:
            event={**previous,'pages':len(pages),'claims':len(paper['rubric']['items']),**event}
            if phase=='running':
                event['elapsed']=round(time.monotonic()-t,1)
            previous.update(event)
            active=cx.execute("SELECT 1 FROM research_tasks WHERE job=? AND phase IN ('queued','running')",(job,)).fetchone()
            if not active:raise ValueError('Cancelled')
            current=service.projects.info(cx,pid,u)
            if not current or current['revision']!=rev or version(dict(current,id=pid),service.fileop(cx,u,'list',{'id':pid})['files'])!=sig:
                cx.execute("UPDATE research_tasks SET phase='stale' WHERE job=?",(job,));cx.commit()
                raise ValueError('Revision changed')
            cx.execute('UPDATE research_tasks SET updated=?,phase=?,notice=?,result=? WHERE job=?',
                       (int(time.time()),phase,json.dumps(event,ensure_ascii=False),
                        service.seal(service.enc(result),job) if result is not None else None,job))
            if phase in ('ready','partial','failed'):
                label='七项质询待复核' if phase=='ready' else '部分完成'
                summary=('%s · 归档 %s 份 · 待验 %s 项 · 提醒 %s 项' % (label,event['captured'],event['pending'],event['flags'])) if result else '任务中断，返回项目检查'
                cx.execute('UPDATE research_delivery SET summary=? WHERE job=?',(summary,job))
    t=time.monotonic()
    def run():
        try:
            save(dict(message='第一轮 · 识别细分技术与公开主体',round=1,pct=0))
            bp=[x for x in pages if x['kind']=='bp']
            if automatic:
                import research_auto
                import case_review
                plan,_=research_auto._key(project,bp)
                data=case_review.reuse(files,bp,project,plan,home,save)
                if data is None:
                    data=research_auto.collect(service,project,bp,home,save,t+DEADLINE-60)
            else:
                data=research_sources.collect(project,bp,home,save,deadline=t+DEADLINE-60,approved=approved)
            if previous_output:
                prior_job,prior=previous_output
                existing={it.get('id') for it in data['items']}
                (home/'originals').mkdir(exist_ok=True,parents=True)
                for it in prior['items']:
                    if it['id'] in existing:continue
                    old=safe_file(home.parent/prior_job,it)
                    target=home/'originals'/old.name
                    if not target.exists():shutil.copyfile(old,target)
                    safe_file(home,it)
                    data['items'].append(it)
            def calc(event):
                last=data.get('events',[])[-1] if data.get('events') else {}
                save(dict({**last,**event},round=3,pct=88,auditSteps=0))
            output=finish(project,pages,paper,home,data,calc)
            output['auto']=automatic
            if automatic and data.get('archiveAt'):
                import reference_economy
                output['analysis']['archiveAt']=data['archiveAt']
                # References are projected on read, not copied into another case.
                extended=dict(output,items=list(output['items']))
                reference_economy.enrich(extended['analysis'],pages,extended['items'])
                case_review.saved_review(files,bp,extended)
                output.update(status=extended['status'],synthesis=extended['synthesis'])
            snapshot=completed_notice(output,pages,time.monotonic()-t)
            save(dict(snapshot,pct=91,auditSteps=1,message='已核对原件、竞品与市场公式'))
            if synthesis and review_allowed(files,approved):
                # Rebuild text from the allowlisted original instead of trusting a user-supplied index.
                with closing(service.connect()) as cx,cx:
                    row=cx.execute('SELECT * FROM research_tasks WHERE job=?',(job,)).fetchone()
                    if not _valid(service,cx,u,row):raise ValueError('Scope changed')
                    f=next(z for z in files if z['kind']=='bp')
                    doc=cx.execute('SELECT content FROM files WHERE pid=? AND fid=?',(pid,f['id'])).fetchone()
                    blob=service.unseal(doc['content'],f['id'])
                    if hashlib.sha256(blob).hexdigest()!=f['digest']:raise ValueError('Digest changed')
                import document_engine
                try:
                    clean=document_engine.extract(f['name'],blob)
                except Exception:
                    clean=[]
                if clean and [(z['page'],z['text']) for z in clean]==[(z['page'],z['text']) for z in pages]:
                    crosscheck(output,clean,home,save,t)
            save(dict(message='核对质询来源并汇编底稿',round=3,pct=97,auditSteps=2))
            if time.monotonic()-t>DEADLINE:raise TimeoutError()
            event=completed_notice(output,pages,time.monotonic()-t)
            save(event,output['status'],output)
            if notify:
                try:send_record(service,u,job,project,home,output['status'],output,recipient,event['elapsed'])
                except Exception:pass
        except Exception as ex:
            try:
                save(dict(message='采集未完成，可重试',reason=type(ex).__name__,elapsed=round(time.monotonic()-t,1)),'failed')
                if previous_output:
                    with closing(service.connect()) as cx,cx:
                        cx.execute("UPDATE research_tasks SET signature=? WHERE job=? AND phase='failed'",('retry:'+job,job))
                        cx.execute("UPDATE research_tasks SET signature=? WHERE job=? AND signature=?",(sig,previous_output[0],'prior:'+previous_output[0]))
                if notify:send_record(service,u,job,project,home,'failed',None,recipient,time.monotonic()-t)
            except Exception:pass
        finally:
            with LOCK:PENDING.discard(job)
    with LOCK:PENDING.add(job)
    POOL.submit(run)
    return job

def _part(service,d,body,name):
    part=d.get('part',0);size=2000000
    service.check(type(part) is int and 0<=part and part*size<=len(body),'无此分片',400)
    return (body[part*size:(part+1)*size],name)

def handle(service,db,u,token,d,op):
    if op in ('deepinbox','deepread','deepmail'):return messages(service,db,u,d,op)
    pid=service.text(d.get('id'))
    service.check(u['role']=='staff' and service.projects.access(db,pid,u))
    project,files,pages=service._bundle(db,u,pid)
    service.check(project['revision'] and project['version']==d.get('version'),'资料已更新，请重新打开',409)
    kinds={x['id']:x['kind'] for x in files}
    pages=[dict(x,kind=kinds[x['id']]) for x in pages if kinds[x['id']] in ('bp','internal','tech','market')]
    bp=[x for x in pages if x['kind']=='bp']
    sig=version(project,files)
    row=db.execute('SELECT * FROM research_tasks WHERE pid=? AND signature=?',(pid,sig)).fetchone()
    scoped=approve(project,bp)
    plan=research_sources.plan(project,bp,scoped)
    online=os.getenv('MOYAN_RESEARCH_PUBLIC')=='1'
    if op=='deepstart':
        service.check(online and d.get('consent') is True and project['status'] in ('submitted','active'),
                      '需确认本版公开检索范围，且本机已开启公开检索',403)
        service.check(plan['main'] or plan['companies'] or plan['patents'],'未找到可公开检索的明确对象',400)
        paper=service._workpaper(db,u,token,d,'report')
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        live=service.projects.info(db,pid,u)
        service.check(live and live['version']==project['version'] and version(dict(live,id=pid),service.fileop(db,u,'list',{'id':pid})['files'])==sig,'项目已更新',409)
        from research_mail import validate
        if d.get('retryAutomatic') is True:
            import research_auto
            service.check(row and row['phase']=='failed' and research_auto.enabled(),'只能重试中断的自动检索',409)
            return {'job':enqueue(service,db,u,project,files,pages,paper,research_auto.PUBLIC,automatic=True)}
        recipient=d.get('recipient','')
        service.check(isinstance(recipient,str) and len(recipient)<255 and validate(recipient),'请核对通知邮箱',400)
        synthesis=d.get('synthesis') is True
        if synthesis:service.check(review_allowed(files,plan),'当前材料未获长文质询授权',403)
        return {'job':enqueue(service,db,u,project,files,pages,paper,scoped,d.get('notify',True) is True,recipient,synthesis,extend=d.get('extend') is True)}
    deep=json.loads(service.unseal(row['result'],row['job'])) if row and row['result'] else None
    items=deep['items'] if deep else []
    company,receipt,receipt_bytes=company_view(project,pages,items)
    if deep:
        if op in ('deepstatus','deepreport','deepfile'):
            import reference_economy
            reference_economy.enrich(deep['analysis'],pages,deep['items'])
            if op!='deepfile':
                import case_review, public_review
                deep['analysis']['publicReview']=public_review.check(project,bp,deep['items'],service.DB.parent/'research'/pid/row['job'])
                checked=case_review.compare(bp,deep['items'])
                if checked:deep['analysis']['publicCase']=checked
        deep['company']=company
        if receipt:deep['items'].append(receipt)
    if op=='deepstatus':
        result=dict(company=company,online=online,plan=plan,phase='idle',reviewAvailable=review_allowed(files,plan))
        if not row and db.execute("SELECT 1 FROM discovery_queue WHERE pid=? AND stage='submit' AND attempts=0",(pid,)).fetchone():
            result.update(phase='queued',notice=dict(pct=0,round=1,message='已提交，正在接续上传时的公开检索'))
        if row:
            expired=row['phase'] in ('queued','running') and time.time()-row['created']>DEADLINE+10
            if expired:
                db.execute("UPDATE research_tasks SET phase='failed' WHERE job=?",(row['job'],))
            result.update(phase='failed' if expired else row['phase'],job=row['job'],created=row['created'],
                          notice=json.loads(row['notice']),updated=row['updated'])
        if row and result['phase'] in ('running','queued'):
            result['notice']['elapsed']=max(0,int(time.time())-row['created'])
        if deep:
            result.update(summary(deep))
            if deep.get('auto'):
                result['automatic']=True
                result['extensionPlan']=plan
                result['plan']=deep.get('plan',{})
            if 'pct' not in result['notice']:
                result['notice']=completed_notice(deep,pages,result['notice'].get('elapsed',0))
        if not deep and receipt:
            result['items']=[{k:v for k,v in receipt.items() if k not in ('registration','corporateShareholders')}]
        if 'notice' in result:
            result['notice']['organizations']=company['status']
        if row and row['actor']==u['id']:
            mail=db.execute('SELECT mail FROM research_delivery WHERE job=?',(row['job'],)).fetchone()
            if mail:result['mail']=mail[0]
        return result
    if op=='deepfile':
        if receipt and d.get('ref')==receipt['id']:
            service.check((row['job'] if row else None)==d.get('job'))
            _recheck(service,db,u,pid,token,project)
            return _part(service,d,receipt_bytes,'registry-735.json')
        service.check(deep and row['job']==d.get('job'))
        item=next((x for x in deep['items'] if x['id']==d.get('ref')),None)
        service.check(item)
        root=service.DB.parent/'research'/pid/row['job']
        db.commit()
        if item.get('referenceFile'):
            try:content,name=reference_economy.reference_bytes(item)
            except (OSError,ValueError,KeyError) as exc:raise service.Denied(409,'行业原件未通过复验') from exc
            _recheck(service,db,u,pid,token,project)
            return _part(service,d,content,name)
        try:path=safe_file(root,item)
        except (ValueError,OSError) as e:raise service.Denied(409,'档案不可读或指纹不符') from e
        _recheck(service,db,u,pid,token,project)
        return _part(service,d,path.read_bytes(),path.name)
    if op=='deepreport':
        import audit_pdf
        paper=service._workpaper(db,u,token,d,'report')
        if not deep:
            deep=dict(analysis={},items=[receipt] if receipt else [],company=company,verification=claims(paper,[]),
                      status='未完成',errors=[],synthesis={'status':'未运行','sections':[]})
        db.commit()
        blob=audit_pdf.generate(project,paper,deep,pages)
        _recheck(service,db,u,pid,token,project)
        return _part(service,d,blob,'Review.pdf')
    service.check(False)

def _recheck(service,db,u,pid,token,project):
    actor=service.identity.user(db,token)
    service.check(actor and actor['id']==u['id'] and actor['role']=='staff')
    now=service.projects.info(db,pid,actor)
    service.check(now and now['version']==project['version'],'版本已更新',409)
