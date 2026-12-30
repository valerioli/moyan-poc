"""Time-limited connection for the four synthetic accounts only.
No file server, contest material, private knowledge or setup routes.
Only the fixed sample website may be contacted. Closing stops registration.
"""
import http.client
import argparse,base64,collections,hashlib,io,json,os,re,secrets,threading,time,urllib.request
from pathlib import Path
from http.cookies import SimpleCookie
import server
from cryptography.hazmat.primitives.asymmetric import ed25519,rsa,padding
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from concurrent.futures import ThreadPoolExecutor

HOME=Path(os.environ.get('MOYAN_PRIVATE_DIR') or Path(__file__).resolve().parent.parent/'.private')
SITE='https://membrane.cvunicorn.com'
PATHS=re.compile(r'(?:auth/(?:me|login|logout|phone|profile|send|withdraw|support)|projects/[a-z]+|files/(?:add|list|open|pages|remove)|portfolio/[a-z]+|permits/[a-z]+|remember|recall|invite|accept|ask)')
def b64(data):return base64.b64encode(data).decode('ascii')
def initialize():
    data=HOME/'data'
    assert all((data/f).is_file() for f in ('center.db','vault.key'))
    if data.resolve().parent!=HOME.resolve() or HOME.is_junction() or data.is_junction():raise RuntimeError('目录异常')
    server.EXPERIENCE=True
    if server.init(data,[SITE]):raise RuntimeError('缺少体验中心')
    for k in list(os.environ):
        if k.startswith('MEMBRANE_') or 'ALIBABA_CLOUD' in k:os.environ.pop(k)
    # Use only the isolated local profile. Never inherit another service's SMS keys.
    import sms_local
    sms_local.ROOT=HOME
    sms_local.CONFIG=HOME/'短信认证.dpapi'
    sms_local.apply()
    server.ai_ready=lambda:False

class Gateway:
    def __init__(self):
        self.rsa=rsa.generate_private_key(65537,2048)
        self.key=b64(self.rsa.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo))
        self.seen={}
        self.guard=threading.Lock()
        self.throttle=collections.defaultdict(list)
        self.count=0
    def execute(self,meta,payload):
        path=meta['path']
        if not PATHS.fullmatch(path) or len(payload)>(4050000 if path=='files/add' else 256000):raise ValueError
        if not re.fullmatch('[a-zA-Z0-9_-]{0,128}',meta['token']):raise ValueError
        ip=meta['ip'];assert len(ip)<=50
        now=time.time()
        with self.guard:
            self.count+=1
            if self.count%100==0:self.throttle={k:v for k,v in self.throttle.items() if v and now-v[-1]<60}
            key=(ip,path=='auth/register')
            batch=[n for n in self.throttle.get(key,[]) if now-n<60]
            if len(batch)>=(4 if key[1] else 160):return 429,None,server.enc({'error':'请稍后再试'})
            self.throttle[key]=batch+[now]
        # The public preview may not read local-only routes, even with staff credentials.
        e={'REQUEST_METHOD':'POST','HTTP_HOST':SITE[8:],'HTTP_ORIGIN':SITE,
           'HTTP_SEC_FETCH_SITE':'same-origin','HTTP_COOKIE':'__Host-mem_sid='+meta['token'],
           'PATH_INFO':'/api/'+path,'REMOTE_ADDR':ip,'CONTENT_TYPE':'application/json',
           'CONTENT_LENGTH':str(len(payload)),'wsgi.input':io.BytesIO(payload)}
        out={}
        data=b''.join(server.app(e,lambda status,head:out.update(status=int(status[:3]),head=dict(head))))
        cookie=SimpleCookie(out['head'].get('Set-Cookie',''))
        if len(data)>4050000:return 413,None,server.enc({'error':'远程试用仅限模拟资料，单次提交请控制在 3 MB 内。'})
        return out['status'],cookie['__Host-mem_sid'].value if '__Host-mem_sid' in cookie else None,data
    def exchange(self,packet):
        key=self.rsa.decrypt(packet[:256],padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
        cipher=AESGCM(key)
        raw=cipher.decrypt(packet[256:268],packet[268:],b'membrane/request/1')
        head,payload=raw.split(b'\n',1)
        meta=json.loads(head)
        now=time.time()
        if abs(now-meta['ts']/1000)>50:raise ValueError
        with self.guard:
            self.seen={k:v for k,v in self.seen.items() if now-v<110}
            ident=hashlib.sha256(key).digest()
            if ident in self.seen:raise ValueError
            self.seen[ident]=now
        code,token,data=self.execute(meta,payload)
        nonce=secrets.token_bytes(12)
        return nonce+cipher.encrypt(nonce,server.enc(dict(status=code,session=token))+b'\n'+data,b'membrane/reply/1')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None

class Pull:
    def __init__(self):
        self.gateway=Gateway()
        self.signing=ed25519.Ed25519PrivateKey.from_private_bytes((HOME/'预览登记.key').read_bytes())
    def post(self,path,raw,uid=''):
        head=server.enc(dict(at=int(time.time()*1000),hash=hashlib.sha256(raw).hexdigest(),id=uid))
        headers={'Content-Type':'application/octet-stream','X-Center-Claim':head.decode('ascii'),
                'X-Center-Signature':b64(self.signing.sign(head))}
        rq=urllib.request.Request(SITE+'/api/'+path,data=raw,headers=headers)
        with urllib.request.build_opener(NoRedirect).open(rq,timeout=6 if path=='respond' else 16) as r:
            return r.status,r.headers.get('X-Id',''),r.read(4060000)
    def collect(self):
        claim=server.enc(dict(nonce=secrets.token_hex(16),until=int(time.time())+65,key=self.gateway.key))
        return self.post('receive',server.enc(dict(claim=claim.decode('ascii'),signature=b64(self.signing.sign(claim)))))
    def answer(self,uid,data):
        try:
            reply=self.gateway.exchange(data)
            # Retrying a lost acknowledgement must NEVER repeat the operation
            # (sending SMS, signing in, or writing a project). Both the reply and
            # the remote cache key stay byte-for-byte identical on each attempt.
            for attempt in range(3):
                try:
                    code,_,_=self.post('respond',reply,uid)
                    break
                except urllib.error.HTTPError as ex:
                    if attempt==2 or ex.code not in (408,502,503,504):raise
                except (OSError,http.client.HTTPException):
                    if attempt==2:raise
                time.sleep(.25*(attempt+1))
            print(time.strftime('%H:%M:%S'),'签收',code,'累计',self.gateway.count,flush=True)
        except Exception as ex:
            print('响应未送达',type(ex).__name__,getattr(ex,'code',''),flush=True)

def run(minutes):
    initialize()
    conn=Pull()
    stop=HOME/'暂停官网'
    end=time.monotonic()+minutes*60
    last=0
    accepted={}
    print('限时体验已启动',time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(time.time()+minutes*60)),flush=True)
    with ThreadPoolExecutor(max_workers=5) as workers:
        while time.monotonic()<end and not stop.exists():
            try:
                status,uid,data=conn.collect()
                if status==200 and re.fullmatch(r'[0-9a-f]{48}',uid):
                    # The cache can repeat a recently collected envelope. Only
                    # dispatch the first copy, even while work is in progress.
                    now=time.monotonic()
                    accepted={k:t for k,t in accepted.items() if t>now-110}
                    if uid not in accepted:
                        accepted[uid]=now
                        workers.submit(conn.answer,uid,data)
                    else:
                        time.sleep(.15)
                elif status!=204:raise ValueError('无效响应')
                if time.monotonic()-last>60:
                    print(time.strftime('%H:%M:%S'),'服务在线',conn.gateway.count,flush=True)
                    last=time.monotonic()
            except Exception as ex:
                print(time.strftime('%H:%M:%S'),'连接暂不可用',type(ex).__name__,type(getattr(ex,'reason',None)).__name__,getattr(ex,'code',''),flush=True)
                time.sleep(1.5)
    print('已关闭官网连接',flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--minutes',type=int,required=True,choices=range(1,721),metavar='1..720')
    import ctypes as ct
    api=ct.WinDLL('kernel32',use_last_error=True)
    api.CreateMutexW.restype=ct.c_void_p
    exclusive=api.CreateMutexW(None,False,r'Local\MembraneExperienceOutbound')
    if not exclusive or ct.get_last_error()==183:raise SystemExit('已有官网体验服务')
    try:run(a.parse_args().minutes)
    finally:api.CloseHandle(ct.c_void_p(exclusive))
