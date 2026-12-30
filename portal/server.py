"""Local concept-validation service. Same origin only, no public file paths."""
import sys, os, re, json, sqlite3, base64, secrets, hashlib, time, argparse, threading, mimetypes, traceback
from pathlib import Path
from http.cookies import SimpleCookie
from urllib.parse import quote, urlparse
from contextlib import closing
from http import HTTPStatus
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'runtime'))
import autoreview, rubric, case_search, document_engine, research_jobs, research_auto
import zlib, gzip, zipfile, io
from xml.etree import ElementTree
import chat_queue
import identity, projects, portfolio, packet, privacy, assistant, milestones, leads, screening, questions
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from waitress import serve
DB=None
CIPHER=None
SETUP=None
ORIGINS=set()
MAX_IN=38*1024**2
CSP="default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'"
EXPERIENCE=False
ASSETS={n:HERE/n for n in ('index.html','portal.js','portal.css','i18n.js','showcase.js','showcase.css','library.js','mark.svg','materials.webp','milestones.js','leads.js','screen.js','materialfield.js','screenpdf.js','milestones.css','leads.css','screen.css','desk.js','desk.css','capital.css','benchmark.js','benchmark.css','channels.js','calibration.js','capital.js','guide.js','registration.js','guide.css','transfer.js','reviewdesk.css','reviewdesk.js','research_inbox.js','research_inbox.css','exhibits.js','workpaper.js','workpaper.css')}
for book in questions.BOOKS:
    name='knowledge/'+book+'.json'
    ASSETS[name]=HERE/name
for name in ('jszip.min.js','tesseract.min.js','pdf.min.mjs','pdf.worker.min.mjs','worker.min.js','tesseract-core-lstm.wasm.js','chi_sim.traineddata.gz','eng.traineddata.gz','PDFJS-LICENSE.txt','JSZIP-LICENSE.txt','OCR-CORE-LICENSE.txt','OCR-LICENSE.txt','worker.min.js.LICENSE.txt','tesseract.min.js.LICENSE.txt'):
    ASSETS[name]=HERE.parent/'web'/name
def init(home,origins):
    global DB,CIPHER,SETUP,ORIGINS
    SETUP=None
    ORIGINS=set(origins)
    home=Path(home)
    home.mkdir(parents=True,exist_ok=True,mode=0o700)
    DB=home/'center.db'
    key=home/'vault.key'
    if not key.exists():
        if DB.exists(): raise RuntimeError('缺少资料密钥，请恢复原备份')
        with key.open('xb') as f: f.write(AESGCM.generate_key(256))
    CIPHER=AESGCM(key.read_bytes())
    with closing(connect()) as db,db:
        db.execute('pragma journal_mode=WAL')
        identity.init(db)
        projects.init(db)
        db.execute('''CREATE TABLE IF NOT EXISTS review_votes(seq INTEGER PRIMARY KEY,pid TEXT REFERENCES projects(id) ON DELETE CASCADE,
            rev INT,actor TEXT,role TEXT,at INT,body BLOB)''')
        portfolio.init(db)
        db.execute("CREATE TABLE IF NOT EXISTS demonstration(pid TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,rev INTEGER NOT NULL,owner TEXT NOT NULL,created INTEGER NOT NULL)")
        privacy.init(db)
        research_jobs.init(db)
        research_auto.init(db)
        milestones.init(db)
        leads.init(db)
        db.execute('CREATE TABLE IF NOT EXISTS requests_private(uid TEXT PRIMARY KEY REFERENCES auth_users(id) ON DELETE CASCADE, sent INT, response TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS invites(digest TEXT PRIMARY KEY,name TEXT,role TEXT,untilAt INT,issued TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS mem(uid TEXT,pid TEXT,context TEXT,raw BLOB,PRIMARY KEY(uid,pid))')
        db.executescript("""
        CREATE TABLE IF NOT EXISTS files(fid TEXT PRIMARY KEY,pid TEXT,uid TEXT,rev INT,kind TEXT,name TEXT,digest TEXT,size INT,at INT,content BLOB,idx BLOB,UNIQUE(pid,kind,digest));
        CREATE TABLE IF NOT EXISTS file_parts(
            uid TEXT NOT NULL REFERENCES auth_users(id) ON DELETE CASCADE,
            transfer TEXT NOT NULL,pid TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            seq INTEGER NOT NULL,meta TEXT NOT NULL,expires INTEGER NOT NULL,content BLOB NOT NULL,idx BLOB,
            PRIMARY KEY(uid,transfer,seq));
        CREATE INDEX IF NOT EXISTS file_parts_expiry ON file_parts(expires);
        CREATE TABLE IF NOT EXISTS permits(ticket TEXT PRIMARY KEY,pid TEXT,rev INT,uid TEXT,category TEXT,person TEXT,why TEXT,created INT,until INT,state TEXT,responded INT,checked INT,by TEXT);
        CREATE TABLE IF NOT EXISTS audit(at INT, uid TEXT, pid TEXT, action TEXT, target TEXT);
        CREATE INDEX IF NOT EXISTS permits_by_project ON permits(pid);
        """)
        if 'method' not in {row[1] for row in db.execute('PRAGMA table_info(permits)')}:
            db.execute("ALTER TABLE permits ADD COLUMN method TEXT NOT NULL DEFAULT 'manual'")
        db.execute("DELETE FROM file_parts WHERE expires<=?",(int(time.time()),))
        if EXPERIENCE:privacy.expire(db,int(time.time()))
        if not db.execute("SELECT 1 FROM auth_users WHERE role='staff'").fetchone():
            SETUP=secrets.token_urlsafe(32)
    research_auto.start(sys.modules[__name__])
    return SETUP
def connect():
    db=sqlite3.connect(DB,timeout=12)
    db.row_factory=sqlite3.Row
    db.execute('pragma foreign_keys=on')
    return db
def check(ok,msg='没有访问权限',status=403):
    if not ok: raise Denied(status,msg)
class Denied(Exception): pass
def text(s,limit=100):
    check(isinstance(s,str) and 0<len(s.strip())<=limit and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]',s),'请检查必填项与长度',400)
    return s.strip()
def seal(b,key):
    n=secrets.token_bytes(12)
    return n+CIPHER.encrypt(n,b,key.encode())
def unseal(b,key):return CIPHER.decrypt(b[:12],b[12:],key.encode())
def enc(o):return json.dumps(o,ensure_ascii=False,separators=(',',':')).encode()
def log(db,u,pid,op,x):
    db.execute('insert into audit values(?,?,?,?,?)',(int(time.time()),u['id'],pid,op,x))
def demo_rev(project,user):
    return project['revision']+int(user['role']=='applicant' and project['status'] in ('draft','returned'))

def demo_flag(db,pid,project,user):
    return bool(EXPERIENCE and user['role'] in ('staff','applicant') and db.execute(
        "SELECT 1 FROM demonstration WHERE pid=? AND owner=? AND rev=?",
        (pid,project['ownerId'],demo_rev(project,user))).fetchone())

def file_visible(u,kind):
    if kind=='internal':return u['role']=='staff'
    if u['role']!='expert' or kind=='bp':return True
    assignment=u['name'].rsplit(' · ',1)[-1]
    return kind=={'技术专家':'tech','投资复核':'market','产业专家':'market'}.get(assignment)

PART_SIZE = 2 * 1024**2
PART_LIMIT = 20 * 1024**2
PART_TTL = 30 * 60
PART_ACTIVE = 2

def _file_pages(pages):
    check(isinstance(pages,list) and 0<len(pages)<=160,'请检查页数',400)
    out=[]
    for a in pages:
        check(isinstance(a,dict) and type(a.get('page'))==int and 1<=a['page']<=10000 and isinstance(a.get('text'),str) and len(a['text'])<=24000,'页码或文本异常',400)
        out.append({'page':a['page'],'text':a['text'],'status':str(a.get('status',''))[:100]})
    check(sum(len(a['text']) for a in out)<=240000,'文本过长，请拆分后提交',400)
    return out

def _transfer(d):
    key=d.get('transfer')
    check(isinstance(key,str) and re.fullmatch('[0-9a-f]{32}',key),'上传标识无效',400)
    return key

def _filepart(db,uid,pid,kind,name,d,now):
    # All operations run inside the caller's BEGIN IMMEDIATE transaction.
    transfer=_transfer(d)
    part,total,size,digest=(d.get(k) for k in ('part','total','size','digest'))
    check(all(type(n) is int for n in (part,total,size)),'分片参数无效',400)
    check(0<size<=PART_LIMIT,'分片上传单件限 20 MiB',413)
    check(total==(size+PART_SIZE-1)//PART_SIZE and 0<=part<total,'分片编号或数量无效',400)
    check(isinstance(digest,str) and re.fullmatch('[0-9a-f]{64}',digest),'原件摘要无效',400)
    check((part==0)==('pages' in d),'请只在第一片附上页码和文本',400)
    length=min(PART_SIZE,size-part*PART_SIZE)
    encoded=d.get('bytes')
    packed=d.get('gzip',False)
    check(type(packed) is bool and isinstance(encoded,str) and 0<len(encoded)<=4*((length+2)//3),'分片长度异常',400)
    try: raw=base64.b64decode(encoded,validate=True)
    except ValueError:raise Denied(400,'分片编码无效')
    if packed:
        reader=zlib.decompressobj(16+zlib.MAX_WBITS)
        try:raw=reader.decompress(raw,length+1)
        except zlib.error:raise Denied(400,'分片解压失败')
        check(reader.eof and not reader.unused_data and not reader.unconsumed_tail,'分片数据无效',400)
    check(len(raw)==length,'分片长度异常',400)
    pages=_file_pages(d['pages']) if part==0 else None
    meta=hashlib.sha256(enc([uid,pid,transfer,d['version'],kind,name,digest,size,total])).hexdigest()
    def tag(seq):return 'filepart:'+meta+':'+str(seq)
    ident=(uid,transfer)
    first=db.execute('SELECT meta,count(*) AS n FROM file_parts WHERE uid=? AND transfer=? GROUP BY meta',ident).fetchone()
    count=first['n'] if first else 0
    check(not first or first['meta']==meta,'上传信息已变化，请重新选择原件',409)
    if not count and 0<part==total-1:
        # A committed final request may have lost its response. Do not trust
        # the supplied digest alone or disclose another user's draft.
        old=db.execute('SELECT fid,content FROM files WHERE uid=? AND pid=? AND kind=? AND digest=? AND size=?',
                       (uid,pid,kind,digest,size)).fetchone()
        if old:
            original=unseal(old['content'],old['fid'])
            check(original[part*PART_SIZE:]==raw and hashlib.sha256(original).hexdigest()==digest,'末片与原件不符',409)
            return {'id':old['fid'],'duplicate':True}
    check(part<=count,'缺少前序分片或上传已过期，请从第一片开始',409)
    if part<count:
        old=db.execute('SELECT content,idx FROM file_parts WHERE uid=? AND transfer=? AND seq=?',(*ident,part)).fetchone()
        check(old and unseal(old['content'],tag(part))==raw and (part or unseal(old['idx'],tag(0)+'i')==enc(pages)),
              '重复分片内容不一致',409)
        return {'received':True,'part':part}
    if part<total-1:
        if part==0:
            # Two active transfers per account, each bounded by size and page limits.
            active=db.execute('SELECT count(*) FROM file_parts WHERE uid=? AND seq=0',(uid,)).fetchone()[0]
            check(active<PART_ACTIVE,'暂存已满，请先完成或取消其他上传',413)
        db.execute('UPDATE file_parts SET expires=? WHERE uid=? AND transfer=?',(now+PART_TTL,*ident))
        db.execute('INSERT INTO file_parts(uid,transfer,pid,seq,meta,expires,content,idx) VALUES(?,?,?,?,?,?,?,?)',
                   (uid,transfer,pid,part,meta,now+PART_TTL,seal(raw,tag(part)),seal(enc(pages),tag(0)+'i') if not part else None))
        return {'received':True,'part':part}
    if count:
        data=bytearray()
        for i,row in enumerate(db.execute('SELECT seq,content,idx FROM file_parts WHERE uid=? AND transfer=? ORDER BY seq',ident)):
            check(row['seq']==i,'分片缺失',409)
            if i==0:pages=json.loads(unseal(row['idx'],tag(0)+'i'))
            data.extend(unseal(row['content'],tag(i)))
        data.extend(raw)
        raw=bytes(data)
    check(len(raw)==size and hashlib.sha256(raw).hexdigest()==digest,'合并后原件校验失败，请重新上传',409)
    db.execute('DELETE FROM file_parts WHERE uid=? AND transfer=?',ident)
    return raw,pages

def fileop(db,u,op,d):
    pid=text(d.get('id'))
    p=projects.info(db,pid,u)
    check(p)
    owner=u['role']=='applicant'
    rev=p['revision']
    now=int(time.time())
    db.execute('DELETE FROM file_parts WHERE expires<=?',(now,))
    if op=='list':
        rows=db.execute('SELECT fid as id,name,digest,size,rev,kind,at FROM files WHERE pid=? AND (rev<=? OR uid=?) ORDER BY at DESC,rowid DESC',(pid,rev,u['id']))
        return {'files':[dict(x) for x in rows if file_visible(u,x['kind'])]}
    if op=='add':
        check(projects.access(db,pid,u,True))
        if d.get('cancel') is True:
            db.execute('DELETE FROM file_parts WHERE uid=? AND transfer=? AND pid=?',(u['id'],_transfer(d),pid))
            return {'cancelled':True}
        check(type(d.get('version')) is int and d['version']==p['version'],'项目已更新，重新打开再上传',409)
        kind='bp' if owner else d.get('kind')
        check(kind in ('bp','tech','market','internal') and (owner or kind!='bp'))
        name=text(d.get('name'),200)
        check(not re.search(r'[\\/:*?"<>|\u202a-\u202e\u2066-\u2069]',name) and re.search(r'\.(pdf|docx|pptx|xlsx|png|jpe?g|webp|bmp|txt|csv|zip|html?|md|eml|tsv|json|xml|log)$',name,re.I),'文件名或格式不支持',400)
        chunked=any(k in d for k in ('transfer','part','total','cancel'))
        if chunked:
            check('cancel' not in d and d.get('kind')==kind,'分片文件类别无效',400)
            result=_filepart(db,u['id'],pid,kind,name,d,now)
            if isinstance(result,dict):return result
            raw,pages=result
        else:
            raw=base64.b64decode(text(d.get('bytes'),35000000),validate=True)
            check(0<len(raw)<=25*1024**2,'单件限 25 MB',413)
            pages=d.get('pages')
        digest=hashlib.sha256(raw).hexdigest()
        match=db.execute('select fid from files where pid=? and digest=? and kind=?',(pid,digest,kind)).fetchone()
        if match:return {'id':match[0],'duplicate':True}
        used=db.execute("SELECT coalesce(sum(size),0),count(*) FROM files WHERE uid=?",(u['id'],)).fetchone()
        check(used[0]+len(raw)<=1024**3 and used[1]<500,'个人存储已满，请联系中心',413)
        check(db.execute('SELECT count(*) FROM files WHERE pid=?',(pid,)).fetchone()[0]<50,'每个项目最多 50 份文件',413)
        check(digest!=packet.KEY,'这是中心比赛整包。请从本机中心账号进入比赛资料。',400)
        reader=name.rsplit('.',1)[-1].lower() in document_engine.capabilities()['formats']
        if reader and (d.get('extract') is True or os.getenv('MOYAN_SERVER_PARSE')=='1'):
            # Do not hold the SQLite writer lock during OCR.
            db.commit()
            try:
                pages=document_engine.extract(name,raw)
            except ValueError as error:
                raise Denied(400,str(error)) from error
            db.execute('BEGIN IMMEDIATE')
            live=projects.info(db,pid,u)
            check(live and live['version']==p['version'] and projects.access(db,pid,u,True),
                  '识别期间项目已更新，请重新打开后再试',409)
            check(db.execute('SELECT count(*) FROM auth_users WHERE id=?',(u['id'],)).fetchone()[0])
            same=db.execute('select fid from files where pid=? and digest=? and kind=?',(pid,digest,kind)).fetchone()
            if same:return {'id':same[0],'duplicate':True}
            used=db.execute('SELECT coalesce(sum(size),0),count(*) FROM files WHERE uid=?',(u['id'],)).fetchone()
            check(used[0]+len(raw)<=1024**3 and used[1]<500,'个人存储已满',413)
            check(db.execute('SELECT count(*) FROM files WHERE pid=?',(pid,)).fetchone()[0]<50,'项目已达 50 份上限',413)
        out=_file_pages(pages)
        fid=secrets.token_hex(16)
        db.execute('INSERT INTO files VALUES(?,?,?,?,?,?,?,?,?,?,?)',(fid,pid,u['id'],rev+int(owner),kind,name,digest,len(raw),now,seal(raw,fid),seal(enc(out),fid+'i')))
        if kind=='internal':db.execute("UPDATE projects SET centerVersion=centerVersion+1 WHERE id=?",(pid,))
        if owner:db.execute("DELETE FROM demonstration WHERE pid=? AND rev=?",(pid,rev+1))
        log(db,u,pid,op,fid)
        scheduled=research_auto.schedule(db,pid,owner)
        return {'id':fid,**(fileop(db,u,'list',{'id':pid}) if owner else {}),**({'discovery':True} if scheduled else {}),'version':projects.info(db,pid,u)['version'],**({'parsed':out} if d.get('extract') is True else {})}
    fid=text(d.get('fid'))
    row=db.execute('SELECT * FROM files WHERE pid=? AND fid=? AND (rev<=? OR uid=?)',(pid,fid,rev,u['id'])).fetchone()
    check(row and file_visible(u,row['kind']))
    if op=='remove':
        check(owner and row['uid']==u['id'] and row['rev']>rev and projects.access(db,pid,u,True))
        db.execute('DELETE FROM files WHERE fid=?',(fid,))
        db.execute('DELETE FROM demonstration WHERE pid=? AND rev=?',(pid,rev+1))
        log(db,u,pid,op,fid)
        return {'ok':True}
    if op=='pages':
        log(db,u,pid,op,fid)
        return {'pages':json.loads(unseal(row['idx'],fid+'i'))}
    check(op=='open')
    offset=0
    if 'part' in d:
        part=d['part']
        check(type(part) is int and 0<=part and part*PART_SIZE<row['size'],'下载分片编号无效',400)
        offset=part*PART_SIZE
    data=unseal(row['content'],fid)
    check(hashlib.sha256(data).hexdigest()==row['digest'],'原件校验失败',409)
    log(db,u,pid,op,fid)
    chunk=data[offset:offset+PART_SIZE] if 'part' in d else data
    if 'part' in d and d.get('gzip') is True:
        packed=gzip.compress(chunk,compresslevel=1)
        if len(packed)<len(chunk):chunk=packed
    return (chunk,row['name'])
def permits(db,u,op,d):
    pid=text(d.get('id'))
    p=projects.info(db,pid,u)
    check(p and p['revision'] and u['role'] in ('staff','applicant'))
    staff=u['role']=='staff'
    now=int(time.time())
    db.execute("update permits set state='expired' where pid=? and until<=? and state in ('requested','granted','unverified','seen','mismatch')",(pid,now))
    if op=='list':
        return {'items':[dict(x) for x in db.execute('select ticket,rev,category,person,why,created,until,state,responded,checked,method from permits where pid=? order by created desc,rowid desc',(pid,))]}
    if op=='request':
        check(staff and p['status'] in ('submitted','active'))
        category=d.get('category')
        check(category in ('education','credit','criminal'),'未知核验类别',400)
        if category=='credit':check(d.get('investment') is True,'征信仅可在已启动投前尽调时单独申请',400)
        if category=='criminal':check(d.get('basis') is True,'请先确认核验依据与必要性',400)
        why=text(d.get('why'),200)
        check(len(why)>=6,'具体说明用途和核验范围',400)
        person=db.execute('select name from auth_users where id=?',(p['ownerId'],)).fetchone()[0]
        check(not db.execute("select 1 from permits where pid=? and category=? and state in ('requested','granted','unverified') and rev=?",(pid,category,p['revision'])).fetchone(),'已有同类申请',409)
        key=secrets.token_hex(16)
        method='chsi' if category=='education' and d.get('method')=='chsi' else 'manual'
        db.execute("INSERT INTO permits VALUES(?,?,?,?,?,?,?,?,?,'requested',NULL,NULL,NULL,?)",(key,pid,p['revision'],p['ownerId'],category,person,why,now,now+7*86400,method))
    else:
        key=text(d.get('ticket'))
        row=db.execute('select * from permits where pid=? and ticket=?',(pid,key)).fetchone()
        check(row)
        chsi=row['method']=='chsi' and row['category']=='education'
        if op in ('grant','decline','withdraw'):
            check(not staff and row['uid']==u['id'])
            if op=='withdraw':check(row['state'] in ('granted','unverified','seen','mismatch'))
            else:
                check(row['state']=='requested' and row['rev']==p['revision'] and p['status'] not in ('completed','stopped'))
                if op=='grant' and chsi:check(d.get('method')=='chsi','请单独确认学历零散查询',400)
                if op=='grant': check(d.get('own') is True and d.get('person')==row['person'],'仅限本人逐项确认',400)
            state={'grant':'granted','decline':'declined','withdraw':'withdrawn'}[op]
            db.execute("update permits set state=?,responded=? where ticket=?",(state,now,key))
        elif op in ('lookup','confirm'):
            check(staff and row['state'] in ('granted','unverified') and row['responded'] and
                  row['uid']==p['ownerId'] and row['rev']==p['revision'] and p['status'] in ('submitted','active'))
            if op=='lookup':
                check(chsi)
                log(db,u,pid,op,key)
                return {'url':'https://www.chsi.com.cn/xlcx/lscx/query.do'}
            if chsi:
                check(d.get('method')=='chsi' and d.get('result') in ('seen','mismatch','unverified'),'请选择本次查询结果',400)
                if d['result']!='unverified':
                    check(db.execute("select 1 from audit where pid=? and uid=? and action='lookup' and target=?",
                                     (pid,u['id'],key)).fetchone(),'请先打开学信网核对',400)
            else:
                check(d.get('result') in ('seen','mismatch'),'请选择核对结果',400)
            check(d.get('manual') is True,'请确认本次核对情况',400)
            db.execute('update permits set state=?,checked=?,by=? where ticket=?',(d['result'],now,u['id'],key))
        else:check(False)
    log(db,u,pid,op,key)
    return {'ok':True}

def ai_ready():
    try:
        import inference
        return bool(inference.available())
    except (ImportError,OSError,AttributeError):return False
def chat(db,u,token,d,ip):
    pid=text(d.get('id') or 'general',80)
    if not u:
        check(EXPERIENCE and assistant.visitors_enabled() and pid=='general','请先登录',401)
        actor='visitor/'+hashlib.sha256(ip.encode()).hexdigest()
    else:
        check(pid=='general' or projects.access(db,pid,u))
        actor=u['id']
    check(assistant.enabled(),'在线回答暂不可用',503)
    rid=d.get('chatId')
    if 'chatId' in d:
        check(isinstance(rid,str) and re.fullmatch('[a-f0-9]{32}',rid),'请检查问答编号',400)
    poll=d.get('poll') is True
    base={'engine','id','_actor','chatId'}
    check(set(d)<=base|({'poll'} if poll else {'question','history'}),'仅接受对话文字',400)
    if poll:
        check(rid is not None,'缺少问答编号',400)
        q=messages=None
    else:
        q=text(d.get('question'),600)
        hist=d.get('history',[])
        check(isinstance(hist,list) and len(hist) in (0,2,4),'请检查对话长度',400)
        messages=[]
        for i,row in enumerate(hist):
            role='user' if i%2==0 else 'assistant'
            check(isinstance(row,dict) and row.get('role')==role,'请检查对话内容',400)
            messages.append(dict(role=role,content=text(row.get('content'),600)))
    db.commit()
    if rid:
        key=chat_queue.owner(actor,token if u else '',pid,rid)
        response=chat_queue.request(key,q,messages)
    else:
        # Older clients still expect a single synchronous answer.
        check(assistant.reserve_chat(actor),'在线回答已达用量上限',429)
        response=chat_queue.respond(q,messages,14)
        check(response[0]==200,response[1].get('error','在线模型暂未返回答案'),response[0])
    if u:
        current=identity.user(db,token)
        check(current and current['id']==u['id'] and (pid=='general' or projects.access(db,pid,current)))
    return response

def ballot_role(u):
    return {'技术专家':'技术','投资复核':'投资','产业专家':'产业'}.get(u['name'].rsplit(' · ',1)[-1],'') if u['role']=='expert' else ''

def _bundle(db,u,pid):
    code,res=projects.handle(db,'/api/projects/get',dict(id=pid),u)
    check(code==200)
    project=res['project']
    project['milestones']=milestones.summary(db,pid)
    docs=fileop(db,u,'list',dict(id=pid))['files']
    if u['role']=='expert':
        saved=json.loads(db.execute('SELECT submitted FROM projects WHERE id=?',(pid,)).fetchone()[0])
        # Only the track may be read from the private registration.
        project['track']=(saved.get('registration') or {}).get('track')
    pages=[]
    for f in docs:
        row=db.execute('SELECT idx FROM files WHERE pid=? AND fid=?',(pid,f['id'])).fetchone()
        pages.extend(dict(page,id=f['id'],name=f['name']) for page in json.loads(unseal(row['idx'],f['id']+'i')))
    return project,docs,pages

def _internal_search(project,docs,u):
    if u['role']!='staff' or not (project.get('registration') or {}).get('confirmed'):return False
    # The demonstration case archive must never become a name lookup service.
    # Bind a submission to a real digest from the approved competition inbox.
    source=os.environ.get('MOYAN_EVIDENCE_ROOT')
    if not source:return False
    inbox=Path(source).parent/'01_中心收件箱与项目申报来件'
    sizes={doc['size']:True for doc in docs if doc['kind']=='bp'}
    digests={doc['digest'] for doc in docs if doc['kind']=='bp'}
    # Match the legal applicant to the original intake, not the submitted OCR.
    org=case_search._norm(project.get('org'))
    if not org or len(org)<4:return False
    for file in inbox.glob('*/*.docx'):
        if file.is_symlink() or not file.is_file() or file.stat().st_size not in sizes:continue
        if hashlib.sha256(file.read_bytes()).hexdigest() not in digests:continue
        with zipfile.ZipFile(file) as doc:
            xml=ElementTree.fromstring(doc.read('word/document.xml'))
            if org in case_search._norm(''.join(xml.itertext())):return True
    return False

def _workpaper(db,u,token,d,op):
    pid=text(d.get('id'),80)
    check(u['role'] in ('staff','expert') and projects.access(db,pid,u))
    project,docs,pages=_bundle(db,u,pid)
    check(project['revision'] and project['version']==d.get('version'),'项目已更新，请重新打开',409)
    role=ballot_role(u)
    if op=='ballot':
        check(role and project['status'] in ('submitted','active') and d.get('independent') is True)
        track=project.get('track')
        check(track in rubric.TRACKS,'申报轨道未确认',409)
        scores=d.get('scores')
        check(isinstance(scores,dict) and set(scores)=={r[0] for r in rubric.TRACKS[track]},'请逐项核对分值',400)
        result=rubric.aggregate(track,[dict(role=role,scores=scores)])
        check(result['count']==1,'请以 0.5 为单位，在 0–10 之间评分',400)
        record=dict(role=role,scores=scores,reviewerId=u['id'],note=text(d.get('note'),4000))
        db.execute('INSERT INTO review_votes(pid,rev,actor,role,at,body) VALUES(?,?,?,?,?,?)',
                   (pid,project['revision'],u['id'],role,int(time.time()),seal(enc(record),pid+u['id'])))
        log(db,u,pid,'ballot',role)
        db.execute("UPDATE projects SET centerVersion=centerVersion+1,expertVersion=expertVersion+1 WHERE id=?",(pid,))
        return {'ok':True}
    staff=u['role']=='staff'
    votes={}
    for row in db.execute('SELECT * FROM review_votes WHERE pid=? AND rev=? ORDER BY seq DESC',(pid,project['revision'])):
        if not staff and row['actor']!=u['id']:continue
        votes.setdefault(row['role'],json.loads(unseal(row['body'],pid+row['actor'])))
    db.commit()
    purpose=_internal_search(project,docs,u)
    if op=='evidence':
        check(purpose)
        value=case_search.source(project,pages,d.get('ref'))
        check(value)
    else:
        external=case_search.search(project,pages) if purpose else None
        value=autoreview.build(project,docs,pages,role,external,votes.values() if staff else ())
        value['role']=role
        if role:value['mine']=votes.get(role)
        if staff:
            value['simulated']=demo_flag(db,pid,project,u)
            value['verification']=research_jobs.claims(value,[])
    current=identity.user(db,token)
    check(current and current['id']==u['id'])
    info=projects.info(db,pid,current)
    check(info and info['version']==project['version'],'项目已变化，请重新打开',409)
    check([f['id'] for f in docs]==[f['id'] for f in fileop(db,current,'list',dict(id=pid))['files']],'附件已变化，请重新打开',409)
    if op=='evidence':log(db,u,pid,op,text(d.get('ref'),64))
    return value

def call(db,path,d,token,ip,local):
    global SETUP
    device_loopback=local
    if '_actor' in d or path in ('/api/accept','/api/auth/register'):
        actor=identity.user(db,token)
        if '_actor' in d:
            check(d['_actor']==(actor['id'] if actor else ''),'登录账号已变化，请重新登录',401)
        if path in ('/api/accept','/api/auth/register'):
            check(not actor,'请先退出当前账号',409)
    if EXPERIENCE:
        if path.startswith('/api/auth/') and os.name=='nt':
            import sms_local
            sms_local.apply()
        check(path not in ('/api/brief','/api/packet','/api/setup') and d.get('id') not in ('internal','packet'))
        local=False
    if path in ('/api/auth/send','/api/auth/phone','/api/auth/withdraw'):
        decision=privacy.guard(db,path,d,token,not device_loopback,int(time.time()))
        if decision is not None:return decision
    if path=='/api/auth/support':
        me=identity.user(db,token)
        check(me and me['role'] in ('applicant','staff'))
        if me['role']=='staff':
            if d.get('reply'):
                db.execute('UPDATE requests_private SET response=? WHERE uid=?',(text(d['reply'],500),d.get('uid')))
            rows=db.execute('SELECT r.uid,u.name,r.sent,r.response FROM requests_private r JOIN auth_users u ON r.uid=u.id ORDER BY r.sent DESC').fetchall()
            return 200,{'items':[dict(x) for x in rows]},None
        if d.get('request') is True:
            db.execute("INSERT INTO requests_private VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET sent=excluded.sent,response='' WHERE requests_private.response<>''",(me['id'],int(time.time()),''))
        row=db.execute("SELECT sent,response FROM requests_private WHERE uid=?",(me['id'],)).fetchone()
        return 200,{'item':dict(row) if row else None},None
    if path=='/api/setup':
        check(local and SETUP and secrets.compare_digest(SETUP,text(d.get('key'))))
        check(not db.execute("select 1 from auth_users where role='staff'").fetchone())
        account=text(d.get('account'),32).lower()
        name=text(d.get('name'),40)
        password=text(d.get('password'),128)
        check(identity.ACCOUNT.fullmatch(account) and not identity._valid_name_password(name,password),'账号需以字母开头，密码至少 10 位',400)
        check(not db.execute("select 1 from auth_users where login=?",('a:'+account,)).fetchone(),'账号已被占用',409)
        u=identity._create(db,'a:'+account,name,'staff',password,int(time.time()))
        SETUP=None
        return identity._issue(db,u,token,int(time.time()))
    if path.startswith('/api/auth/'):
        legacy=not EXPERIENCE and os.environ.get('MEMBRANE_ACCOUNT_REGISTRATION')=='1'
        if path=='/api/auth/register':check(legacy,'请使用手机验证码登录',403)
        if path in ('/api/auth/phone','/api/auth/login'):check(not identity.user(db,token),'请先退出当前账号',409)
        if path=='/api/auth/send' and not legacy:check(d.get('purpose')=='login','请使用手机验证码登录',400)
        if path=='/api/auth/login' and not legacy:
            check(not d.get('phone') and not d.get('code') and not str(d.get('account','')).startswith(('+','1')),'请使用手机验证码登录',403)
        args={k:v for k,v in d.items() if k not in ('_actor','experienceAccess','consent','transfer')}
        status,res,cookie=identity.handle(db,path,args,token,ip)
        if path=='/api/auth/login' and status==200 and res['user']['role']=='applicant':
            check((EXPERIENCE and d.get('experienceAccess') is True) or legacy,'请使用手机验证码登录',403)
        if device_loopback and path=='/api/auth/login' and status==200 and EXPERIENCE and d.get('rememberDemo') is True and d.get('experienceAccess') is True and cookie:
            db.execute('update auth_sessions set expires=? where token_hash=?',(int(time.time())+7*86400,identity._digest(cookie)))
        if path=='/api/auth/phone' and status==200 and EXPERIENCE:
            privacy.record(db,res['user'],not device_loopback,int(time.time()))
        if path=='/api/auth/me':res.update(chatJobs=True,readers=document_engine.capabilities()['formats'],cloud=assistant.enabled(),guestCloud=EXPERIENCE and assistant.visitors_enabled(),ai=ai_ready() or assistant.enabled(),local=local,experience=EXPERIENCE,registrationEnabled=False)
        return status,res,cookie
    u=identity.user(db,token)
    if path.startswith('/api/portfolio/'):
        status,res=portfolio.handle(db,path,d,u)
        return status,res,None
    if path=='/api/accept':
        tag=hashlib.sha256(text(d['invite']).encode()).hexdigest()
        row=db.execute('select * from invites where digest=? and untilAt>?',(tag,time.time())).fetchone()
        check(row,'邀请码不正确或已过期',403)
        account=text(d['account'],32).lower()
        password=text(d['password'],128)
        check(identity.ACCOUNT.fullmatch(account),'请检查账号及密码长度',400)
        invalid=identity._valid_name_password('成员',password,experience=EXPERIENCE)
        check(not invalid,invalid,400)
        check(not db.execute("select 1 from auth_users where login=?",('a:'+account,)).fetchone(),'账号已使用',409)
        x=identity._create(db,'a:'+account,row['name']+' · '+row['role'],'expert',password,int(time.time()))
        db.execute('delete from invites where digest=?',(tag,))
        log(db,x,'','accept',row['issued'])
        return identity._issue(db,x,token,int(time.time()))
    if path=='/api/ask' and d.get('engine')=='cloud':
        return chat(db,u,token,d,ip)
    check(u,'请重新登录',401)
    if path=='/api/invite':
        check(u['role']=='staff' and d.get('specialty') in ('技术专家','产业专家','投资复核'))
        code=secrets.token_urlsafe(24)
        db.execute('insert into invites values(?,?,?,?,?)',(hashlib.sha256(code.encode()).hexdigest(),text(d['name'],30),d['specialty'],int(time.time())+86400,u['id']))
        log(db,u,'','invite',d['specialty'])
        return 200,{'code':code},None
    if path in ('/api/remember','/api/recall'):
        pid=text(d['id'])
        info=projects.info(db,pid,u)
        check(info or ((pid=='internal' or pid=='packet' and local) and u['role']=='staff'))
        scope=str((info or {}).get('revision',0))+'-'+u['role']
        k=u['id']+':'+pid+':'+scope
        if path=='/api/remember':
            content=enc(d['turns'])
            check(len(content)<120000,'对话太长，请清空后重试',413)
            db.execute('insert or replace into mem values(?,?,?,?)',(u['id'],pid,scope,seal(content,k)))
            return 200,{'ok':True},None
        else:
            r=db.execute('select raw from mem where uid=? and pid=? and context=?',(u['id'],pid,scope)).fetchone()
            return 200,{'turns':json.loads(unseal(r[0],k)) if r else []},None
    if path in ('/api/projects/nodes','/api/projects/leads'):
        module=milestones if path.endswith('/nodes') else leads
        try:return 200,module.handle(db,d,u),None
        except PermissionError:raise Denied(403,'没有访问权限')
        except ValueError as err:raise Denied(409 if module==milestones else 400,str(err)[:180])
    if path in ('/api/projects/deepinbox','/api/projects/deepread','/api/projects/deepmail','/api/projects/deepstart','/api/projects/deepstatus','/api/projects/deepfile','/api/projects/deepreport'):
        return 200,research_jobs.handle(sys.modules[__name__],db,u,token,d,path.split('/')[-1]),None
    if path=='/api/projects/simulate':
        check(EXPERIENCE and u['role']=='applicant','仅限项目方本人在演示环境操作')
        pid=text(d.get('id'),80)
        current=projects.info(db,pid,u)
        check(current and current['ownerId']==u['id'])
        check(d.get('version')==current['version'],'项目已更新，重新打开后再操作。',409)
        grant=d.get('grant')
        check(type(grant) is bool,'请确认模拟操作',400)
        if grant:
            check(current['status'] not in ('stopped','completed'))
            check(any(f['kind']=='bp' and autoreview.classify(f) not in autoreview.REFERENCE for f in fileop(db,u,'list',d)['files']),'请先上传 BP。',400)
            db.execute("INSERT OR REPLACE INTO demonstration(pid,rev,owner,created) VALUES(?,?,?,?)",
                       (pid,demo_rev(current,u),u['id'],int(time.time())))
        else:
            db.execute('DELETE FROM demonstration WHERE pid=? AND owner=?',(pid,u['id']))
        if current['status'] not in ('draft','returned') or not grant:
            db.execute('UPDATE projects SET centerVersion=centerVersion+1 WHERE id=?',(pid,))
        log(db,u,pid,'demo_on' if grant else 'demo_off','simulation')
        return 200,{'simulated':demo_flag(db,pid,current,u)},None
    if path in ('/api/projects/report','/api/projects/evidence','/api/projects/ballot'):
        return 200,_workpaper(db,u,token,d,path.rsplit('/',1)[1]),None
    if path=='/api/projects/screen':
        pid=text(d['id'],80)
        def visible():
            current=identity.user(db,token)
            check(current and current['id']==u['id'])
            return [f for f in fileop(db,current,'list',dict(id=pid))['files'] if f['kind']=='bp']
        docs=visible()
        ids=[x['id'] for x in docs]
        check(ids,'请先上传项目材料',400)
        pages=[]
        for f in docs:
            if autoreview.classify(f) in autoreview.REFERENCE:continue
            row=db.execute('SELECT idx FROM files WHERE pid=? AND fid=?',(pid,f['id'])).fetchone()
            pages.extend(dict(page,id=f['id'],name=f['name']) for page in json.loads(unseal(row['idx'],f['id']+'i')))
        db.commit()
        check(pages,'仅找到参考资料，请添加项目材料。',400)
        data=screening.screening(pages,u['id'],d.get('first') is True and u['role']=='applicant',
                os.getenv('MOYAN_LITERATURE','1')=='1',u['role']!='applicant')
        check(ids==[x['id'] for x in visible()],'申请材料已变化，请重新检查',409)
        if u['role']=='staff':
            current=projects.info(db,pid,u)
            data['simulated']=demo_flag(db,pid,current,u)
            data['projectVersion']=current['version']
        if 'diligence' in data:
            for cue in data['diligence']['dimensions']:
                for key in ('level','points','weight','bands'):
                    cue.pop(key,None)
        data['omittedFiles']=0
        return 200,data,None
    op=path.split('/')[-1]
    if path.startswith('/api/projects/'):
        if op=='submit':
            check(u['role']=='applicant' and projects.access(db,d.get('id'),u,True))
            check(any(f['kind']=='bp' and autoreview.classify(f) not in autoreview.REFERENCE for f in fileop(db,u,'list',d)['files']),'请上传登记表所列的申报材料。',400)
        if op in ('advance','update'):
            for kind in ('tech','market'):
                if d.get(kind)=='done':
                    check(u['role']=='staff' and projects.access(db,d['id'],u,True))
                    check(db.execute("select 1 from files where pid=? and kind=?",(d['id'],kind)).fetchone(),'请先在项目资料库上传对应报告，再标记已交付',400)
        status,res=projects.handle(db,path,d,u)
        if status==200:
            for proj in (res.get('projects',[]) or ([res['project']] if res.get('project') else [])):
                proj['milestones']=milestones.summary(db,proj['id'])
                if op!='list' and u['role']=='applicant':
                    proj['simulated']=demo_flag(db,proj['id'],proj,u)
        if status==200 and op=='get' and d.get('workspace') is True:
            # Resolve all nested resources with the same session and access rules.
            proj=res['project']
            res['files']=fileop(db,u,'list',d)['files']
            res.update(permits=[],publication=None)
            if proj['revision'] and u['role']!='expert':
                res['permits']=permits(db,u,'list',d)['items']
                code,item=portfolio.handle(db,'/api/portfolio/get',d,u)
                if code==200:res['publication']=item.get('item')
            if proj['revision']:
                res['nodes']=milestones.handle(db,dict(id=proj['id']),u)
            # Small documents share the current authenticated response. Large
            # bundles load independently so opening the project stays fast.
            size=db.execute('SELECT coalesce(sum(length(idx)),0) FROM files WHERE pid=? AND rev<=?',
                            (proj['id'],proj['revision'])).fetchone()[0]
            if (d.get('analysis') is True and proj['revision'] and u['role'] in ('staff','expert')
                    and size<=90000 and len(enc(res))<600000):
                paper=_workpaper(db,u,token,dict(id=proj['id'],version=proj['version']),'report')
                if len(enc(paper))<450000:res['paper']=paper
        if status==200 and op=='submit':
            research_auto.schedule(db,res['project']['id'],False)
        if status==200 and op in ('submit','stop','advance'):
            p=res['project']
            if op!='advance' or p['status']=='completed':
                db.execute("UPDATE permits SET state='closed' WHERE pid=? AND state in ('granted','requested','unverified','seen','mismatch')",(p['id'],))
        return status,res,None
    if path.startswith('/api/files/'):return 200,fileop(db,u,op,d),None
    if path.startswith('/api/permits/'):return 200,permits(db,u,op,d),None
    if path=='/api/packet':
        check(local and u['role']=='staff')
        db.commit()
        try: archive,names,_=packet.dataset()
        except ValueError as exc:raise Denied(409,str(exc))
        return 200,{'docs':[{**entry,'path':names[i]} for i,entry in enumerate(archive['docs'])],
            'cases':[{k:c.get(k) for k in ('id','title','subject','team','track','trl','docs','facts')} for c in archive['cases']],
            'board':archive['board'],'resources':len(archive['resources']),'trials':len(archive['trials'])},None
    if path=='/api/brief':
        check(u['role']=='staff')
        return 200,{'sources':[]},None
    if path=='/api/ask':
        pid=d.get('id')
        check(((pid=='internal' or pid=='packet' and local) and u['role']=='staff') or projects.access(db,pid,u))
        check(ai_ready(),'目前使用原文检索',503)
        import inference
        q=text(d['question'],500)
        items=d.get('snippets')
        check(isinstance(items,list) and 1<=len(items)<=6,'请先选取依据',400)
        items=[text(x,600) for x in items]
        history=d.get('history',[])
        check(isinstance(history,list))
        hist=[{'role':h['role'],'content':text(h['content'],600)} for h in history[-4:] if isinstance(h,dict) and h.get('role') in ('assistant','user')]
        db.commit()
        check(ai_lock.acquire(blocking=False),'本机模型正在回答其他问题，稍后再问',429)
        try:
            ans=inference.generate(q,items,hist)
        except Exception: raise Denied(503,'推理暂不可用，已保留依据')
        finally:ai_lock.release()
        now=identity.user(db,token)
        check(now and (((pid=='internal' or pid=='packet' and local) and now['role']=='staff') or projects.access(db,pid,now)))
        return 200,{'answer':ans},None
    raise Denied(404,'未找到资源')
ai_lock=threading.Lock()
def app(e,start):
    headers=[('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),('X-Frame-Options','DENY'),('Referrer-Policy','no-referrer'),('Permissions-Policy','camera=(), microphone=(), geolocation=()'),('Content-Security-Policy',CSP),('Cross-Origin-Resource-Policy','same-origin'),('X-Robots-Tag','noindex,noarchive')]
    def send(code,body,mime='application/json; charset=utf-8'):
        raw=body if isinstance(body,bytes) else enc(body)
        start(str(code)+' '+HTTPStatus(code).phrase,headers+[('Content-Type',mime),('Content-Length',str(len(raw)))])
        return [raw]
    try:
        host=e.get('HTTP_HOST','').lower()
        origin=next((x for x in ORIGINS if urlparse(x).netloc==host),None)
        check(origin)
        local=origin.startswith('http://127.0.0.1:')
        if not local:headers.append(('Strict-Transport-Security','max-age=31536000'))
        path=e['PATH_INFO']
        if e['REQUEST_METHOD'] in ('GET','HEAD') and path.startswith('/contest/'):
            check(not EXPERIENCE and local and e.get('HTTP_SEC_FETCH_SITE','none') in ('same-origin','none'))
            cookies=SimpleCookie(e.get('HTTP_COOKIE',''))
            with closing(connect()) as db:
                actor=identity.user(db,cookies['mem_sid'].value if 'mem_sid' in cookies else '')
                check(actor and actor['role']=='staff','请在本机登录中心账号',403)
            raw,mime,download=packet.route(path[len('/contest/'):])
            if download:headers.append(('Content-Disposition',"attachment; filename*=UTF-8''"+quote(download,safe='')))
            return send(200,raw,mime)
        if e['REQUEST_METHOD'] in ('GET','HEAD'):
            name='index.html' if path=='/' else path[1:]
            asset=ASSETS.get(name)
            check(asset and asset.is_file(),'未找到资源',404)
            mime={'.html':'text/html; charset=utf-8','.js':'application/javascript','.json':'application/json','.mjs':'application/javascript','.gz':'application/octet-stream','.css':'text/css','.svg':'image/svg+xml','.webp':'image/webp'}.get(asset.suffix,'text/plain')
            if not name.endswith(('.html','.js','.css')):
                headers[0]=('Cache-Control','private,max-age=86400')
            return send(200,asset.read_bytes(),mime)
        check(e['REQUEST_METHOD']=='POST' and e.get('HTTP_ORIGIN')==origin and e.get('HTTP_SEC_FETCH_SITE','same-origin')=='same-origin')
        check(e.get('CONTENT_TYPE','').split(';')[0]=='application/json','只接受 JSON',415)
        length=int(e.get('CONTENT_LENGTH') or '0')
        check(0<length<=(MAX_IN if path=='/api/files/add' else 256000),'请检查请求大小',413)
        d=json.loads(e['wsgi.input'].read(length))
        check(isinstance(d,dict),'格式错误',400)
        cookies=SimpleCookie(e.get('HTTP_COOKIE',''))
        cid='mem_sid' if local else '__Host-mem_sid'
        token=cookies[cid].value if cid in cookies else ''
        ip=e.get('REMOTE_ADDR','')
        with closing(connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if EXPERIENCE:
                privacy.expire(db,int(time.time()))
                db.execute('DELETE FROM auth_codes WHERE expires<=?',(int(time.time()),))
            status,res,new=call(db,path,d,token,ip,local)
            if status>=400 and not path.startswith('/api/auth/'):db.rollback()
            if new is not None:
                seconds=7*86400 if EXPERIENCE and path=='/api/auth/login' and d.get('rememberDemo') is True and d.get('experienceAccess') is True and local else 43200
                headers.append(('Set-Cookie',f'{cid}={new}; Path=/; HttpOnly; SameSite=Strict; Max-Age={seconds if new else 0}'+('' if local else '; Secure')))
        if isinstance(res,tuple):
            headers.append(('Content-Disposition',"attachment; filename*=UTF-8''"+quote(res[1],safe='')))
            return send(status,res[0],'application/octet-stream')
        return send(status,res)
    except Denied as ex:return send(ex.args[0],{'error':ex.args[1]})
    except (KeyError,ValueError,TypeError,UnicodeError,OverflowError,RecursionError):return send(400,{'error':'数据格式有误，请检查输入'})
    except Exception as err:
        print('服务异常',type(err).__name__,traceback.extract_tb(err.__traceback__)[-1].lineno,flush=True)
        return send(500,{'error':'操作未完成，请重新打开项目确认'})
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--port',type=int,default=18579)
    a.add_argument('--home',default=str(HERE.parent/'.private/data'))
    a.add_argument('--open',action='store_true')

    a.add_argument('--experience',action='store_true')
    opts=a.parse_args()
    EXPERIENCE=opts.experience
    if EXPERIENCE and not (Path(opts.home)/'center.db').exists():
        raise SystemExit('请先建立独立体验库')
    base='http://127.0.0.1:'+str(opts.port)
    origins=[base]
    key=init(opts.home,origins)
    print('膜研已启动',base,'仅在本机首次设置中心账号。' if key else '',flush=True)
    if opts.open:
        import webbrowser
        threading.Timer(1.0,lambda:webbrowser.open(base+('/#setup='+key if key else '/'))).start()
    serve(app,host='127.0.0.1',port=opts.port,threads=8,max_request_body_size=MAX_IN,channel_timeout=100,connection_limit=80)
