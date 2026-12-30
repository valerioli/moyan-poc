"""Durable BP-triggered discovery. Drafts never become reviewer records."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import secrets
import threading
import time

import research_jobs as jobs
import research_sources as sources

PUBLIC = {'free_only': True}
FETCH = ThreadPoolExecutor(2, thread_name_prefix='discovery')
MUTEX = threading.Lock()
IN_FLIGHT = {}
DAEMONS = set()


def enabled():
    return os.getenv('MOYAN_RESEARCH_PUBLIC') == '1' and os.getenv('MOYAN_RESEARCH_AUTO') == '1'


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS automatic_jobs(
        job TEXT PRIMARY KEY REFERENCES research_tasks(job) ON DELETE CASCADE)""")
    db.execute("""CREATE TABLE IF NOT EXISTS discovery_queue(
        pid TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
        nonce TEXT NOT NULL, due INT NOT NULL, stage TEXT NOT NULL, attempts INT DEFAULT 0)""")


def schedule(db, pid, draft):
    if not enabled():
        return False
    db.execute("INSERT OR REPLACE INTO discovery_queue(pid,nonce,due,stage) VALUES(?,?,?,?)",
               (pid, secrets.token_hex(12), int(time.time()) + (3 if draft else 0), 'draft' if draft else 'submit'))
    return True


def _key(project, pages):
    # plan only returns a fixed vocabulary. No free-form text or identifiers.
    plan = sources.plan(project, pages, PUBLIC)
    assert not any(plan[k] for k in ('companies', 'people', 'patents', 'terms'))
    return plan, hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def _cache(service, pid, key):
    path = service.DB.parent / 'research' / pid / 'discovery' / key
    if not path.resolve().is_relative_to((service.DB.parent / 'research').resolve()):
        raise ValueError('Invalid cache location')
    return path


def _collect(home, plan):
    # Pass only known vocabulary to the transport, even for a private draft.
    def publish(e):
        if not home.exists():
            raise ValueError('Cancelled')
        tmp = home / 'progress.tmp'
        tmp.write_text(json.dumps(e), 'utf8')
        tmp.replace(home / 'progress.json')
    result = sources.collect({}, [], home, publish, approved=PUBLIC, public_plan=plan)
    dest = home / 'result.tmp'
    dest.write_text(json.dumps(result, ensure_ascii=False), 'utf8')
    dest.replace(home / 'result.json')


def _prefetch(home, plan):
    if not plan.get('main'):
        return False
    with MUTEX:
        for k in list(IN_FLIGHT):
            if IN_FLIGHT[k].done():
                IN_FLIGHT.pop(k)
        if home in IN_FLIGHT:
            return True
        cached = home / 'result.json'
        if cached.exists() and time.time()-cached.stat().st_mtime < 6*3600:
            return True
        if len(IN_FLIGHT) >= 4:
            return False
        IN_FLIGHT[home] = FETCH.submit(_collect, home, plan)
    return True


def collect(service, project, bp, folder, save, deadline):
    plan,key = _key(project,bp)
    home = _cache(service,project['id'],key)
    with MUTEX:
        task = IN_FLIGHT.get(home)
    while task and not task.done() and time.monotonic() < deadline-25:
        try:
            progress = json.loads((home/'progress.json').read_text('utf8'))
        except (ValueError,OSError):
            progress = dict(message='正在追踪上传时发现的同行资料',round=1,pct=0)
        save(progress)
        try:
            task.result(timeout=3)
        except TimeoutError:
            continue
        except Exception:
            break
    try:
        cached = home/'result.json'
        if time.time()-cached.stat().st_mtime < 6*3600:
            data=json.loads(cached.read_text('utf8'))
            if data.get('plan')==plan and data.get('items'):
                (folder/'originals').mkdir(parents=True,exist_ok=True)
                for item in data['items']:
                    path=jobs.safe_file(home,item)
                    target=(folder/'originals'/path.name)
                    target.write_bytes(path.read_bytes())
                    jobs.safe_file(folder,item)
                save(dict(message='合并上传后已归档的同行原件',round=2,pct=85,captured=len(data['items'])))
                return data
    except (ValueError,OSError,KeyError):
        pass
    return sources.collect({},[],folder,save,deadline=deadline,approved=PUBLIC,public_plan=plan)


def _process(service, db, row):
    pid=row['pid']
    if row['stage']=='draft':
        project=db.execute('SELECT status FROM projects WHERE id=?',(pid,)).fetchone()
        if not project or project['status'] not in ('draft','returned'):
            return True
        pages=[]
        for f in db.execute("SELECT fid,idx FROM files WHERE pid=? AND kind='bp' ORDER BY at DESC,rowid DESC",(pid,)):
            pages.extend(json.loads(service.unseal(f['idx'],f['fid']+'i')))
            if len(pages)>=160:
                break
        if not pages:
            return True
        import case_review
        if case_review.prepared(pages):return True
        plan,key=_key({},pages)
        return not plan['main'] or _prefetch(_cache(service,pid,key),plan)

    users=db.execute("SELECT id,name,role FROM auth_users WHERE enabled=1 AND role='staff' ORDER BY created,id").fetchall()
    user=next((dict(x) for x in users if x['id']==os.getenv('MOYAN_RESEARCH_REVIEWER')),None)
    if not user and len(users)==1:
        user=dict(users[0])
    if not user:
        return False
    live=service.projects.info(db,pid,user)
    if not live or live['status'] not in ('submitted','active'):
        return True
    project,files,pages=service._bundle(db,user,pid)
    db.commit()
    kinds={x['id']:x['kind'] for x in files}
    pages=[dict(x,kind=kinds[x['id']]) for x in pages if x['id'] in kinds]
    if not any(x['kind']=='bp' for x in pages):
        return True
    paper=service.autoreview.build(project,files,pages,None)
    db.execute('BEGIN IMMEDIATE')
    current=service.projects.info(db,pid,user)
    if not current or current['status'] not in ('submitted','active'):
        return True
    if current['version']!=project['version'] or not db.execute(
            'SELECT 1 FROM discovery_queue WHERE pid=? AND nonce=?',(pid,row['nonce'])).fetchone():
        return False
    if db.execute("SELECT COUNT(*) FROM research_tasks WHERE phase IN ('queued','running')").fetchone()[0]>=8:
        return False
    job=jobs.enqueue(service,db,user,project,files,pages,paper,PUBLIC,notify=True,automatic=True)
    return bool(job)


def tick(service):
    with closing(service.connect()) as db,db:
        row=db.execute('SELECT * FROM discovery_queue WHERE due<=? ORDER BY due LIMIT 1',(int(time.time()),)).fetchone()
        if not row:
            return False
        try:
            done=_process(service,db,row)
        except Exception as e:
            db.rollback()
            print('Discovery postponed',type(e).__name__,flush=True)
            done=False
        if done:
            db.execute('DELETE FROM discovery_queue WHERE pid=? AND nonce=?',(row['pid'],row['nonce']))
        else:
            db.execute('UPDATE discovery_queue SET attempts=attempts+1,due=? WHERE pid=? AND nonce=?',
                       (int(time.time())+min(120,5+row['attempts']*5),row['pid'],row['nonce']))
        return True


def start(service):
    if not enabled():
        return
    target=service.DB
    with MUTEX:
        if target in DAEMONS:
            return
        DAEMONS.add(target)
    # A relay can be restarted while a collection is in progress.
    with closing(service.connect()) as db,db:
        for row in db.execute("SELECT pid,job FROM research_tasks JOIN automatic_jobs USING(job) WHERE phase IN ('queued','running')").fetchall():
            if row['job'] in jobs.PENDING:continue
            db.execute("UPDATE research_tasks SET phase='stale' WHERE job=?",(row['job'],))
            db.execute("INSERT OR IGNORE INTO discovery_queue(pid,nonce,due,stage) VALUES(?,?,?,'submit')",
                       (row['pid'],secrets.token_hex(12),int(time.time())))
    def work():
        try:
            while enabled() and service.DB==target:
                try:
                    busy=tick(service)
                except Exception as e:
                    print('Discovery queue unavailable',type(e).__name__,flush=True)
                    busy=False
                time.sleep(.2 if busy else 2)
        finally:
            with MUTEX:
                DAEMONS.discard(target)
    threading.Thread(target=work,daemon=True,name='moyan-discovery').start()
