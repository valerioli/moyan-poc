"""Offline re-evaluation against the exact filing editions, separate from applicant claims."""
from decimal import Decimal as D, ROUND_HALF_UP
import hashlib
import json
import os
from pathlib import Path
import re
import time

def _hash(body):
    return hashlib.sha256(body).hexdigest()


def content_key(pages):
    return _hash(json.dumps([[p.get('page'),p.get('text')] for p in pages],ensure_ascii=False).encode())


def prepared(pages):
    """Lookup is local only, by the complete parsed pages, never by title or company."""
    base=os.getenv('MOYAN_PRIVATE_DIR')
    if not base:return None
    folder=Path(base)/'review-cache'/content_key(pages)
    try:
        meta=json.loads((folder/'manifest.json').read_text('utf8'))
        if (meta.get('kind')!='public-simulation' or not 0<=time.time()-meta['created']<72*3600
                or meta['pages']!=content_key(pages)):return None
        return folder,meta
    except (KeyError,ValueError,TypeError,OSError):
        return None


def reuse(files,pages,project,plan,home,save):
    """Recheck all source bytes. Never import a previous application or a score."""
    entry=prepared(pages)
    if not entry:return None
    folder,meta=entry
    actual=[x.get('digest') for x in files]
    if (len(files)!=1 or actual!=[meta.get('digest')] or files[0].get('kind')!='bp'
            or any(project.get(k)!=meta.get(k) for k in ('title','org'))):return None
    from research_jobs import safe_file
    try:
        body=(folder/'sources.json').read_bytes()
        if _hash(body)!=meta['sources']:return None
        data=json.loads(body)
        if data.get('plan')!=plan or not data['items']:return None
        src=[safe_file(folder,x) for x in data['items']]
        save(dict(round=1,pct=26,message='已核对上传原文、公开检索条件及归档指纹'))
        (home/'originals').mkdir(parents=True,exist_ok=True)
        for path,item in zip(src,data['items']):
            (home/'originals'/path.name).write_bytes(path.read_bytes())
            safe_file(home,item)
            item['provenance']='public_archive'
        data['events']=[]
        data['archiveAt']=meta['created']
        save(dict(message='已核验归档原件，重新计算本次材料',round=2,pct=82,captured=len(src)))
        return data
    except (KeyError,TypeError,ValueError,OSError):return None


def saved_review(files,pages,deep):
    entry=prepared(pages)
    if not entry or len(files)!=1:return
    folder,meta=entry
    if meta.get('digest')!=files[0].get('digest'):return
    try:
        body=(folder/'review.json').read_bytes()
        if _hash(body)!=meta.get('review'):return
        stored=json.loads(body)
        if stored['digest']!=meta['digest']:return
        current={x['id']:x['sha256'] for x in deep['items']}
        if any(current.get(k)!=v for k,v in stored['refs'].items()):return
        ids=set(stored['refs'])|{'BP'+str(p['page']) for p in pages}
        sections=stored['synthesis']['sections']
        if len(sections)!=7 or any(not s['sources'] or set(s['sources'])-ids for s in sections):return
        deep['synthesis']=dict(stored['synthesis'],archivedAt=stored['at'])
        deep['status']='ready'
    except (KeyError,TypeError,ValueError,OSError):return


def compare(pages,items):
    """Only check explicit 2025 historical business KPIs, never the host's own claims."""
    import reference_economy as refs
    src=next((p for p in pages if '公开案例复盘' in p.get('text','') and
              '深圳市星源材质科技股份有限公司' in p['text'] and '2025年' in re.sub(r'\s','',p['text']) and
              '核对对象' in p['text']),None)
    if not src:return None
    text=re.sub(r'[\s,，]','',src['text'])
    if '2025年度' not in text:return None
    import pymupdf
    docs={}
    for code in ('senior','annual','price'):
        info=refs.PUBLIC[code]
        item=next((i for i in items if i.get('sha256')==info[1] and i.get('referenceFile')==info[0]),None)
        if not item:continue
        try:
            blob,_=refs.reference_bytes(item)
            with pymupdf.open(stream=blob,filetype='pdf') as doc:
                docs[code]=item,{i:re.sub(r'[\s,，]','',doc[i-1].get_text()) for i in
                     {'senior':[15,147,166,172,238,240],'annual':[19,22,24,25,27],'price':[32]}[code]}
        except (ValueError,IndexError,OSError,KeyError):continue
    def collect(label,field,unit,citations,note):
        hit=re.findall(re.escape(field)+r'(\d+(?:\.\d+)?)'+re.escape(unit),text)
        if len(hit)!=1:return
        actual=D(hit[0])
        proof=[]
        for code,pg,pattern,scale,precision in citations:
            if code not in docs:continue
            item,raw=docs[code]
            value=re.search(pattern,raw[pg],re.I)
            if not value:continue
            num=(D(value[1])*D(scale)).quantize(D(precision),rounding=ROUND_HALF_UP)
            proof.append(dict(source=item['id'],page=pg,number=str(num),
                         label={'senior':'港股招股书','annual':'A 股年报','price':'问询回复'}[code]))
        distinct={D(x['number']) for x in proof}
        status=('缺原件' if not proof else '口径有差异' if len(distinct)>1 else
                '相符' if distinct=={actual} else '数值不符')
        rows.append(dict(label=label,claim=field+hit[0]+unit,source=src['id'],page=src['page'],
                         state=status,unit=unit,proof=proof,detail=note))
    rows=[]
    collect('研发人员','研发人员','人',[
        ('annual',27,r'研发人员数量（人）(\d{3})',1,'1'),('senior',147,r'R&Dteamof(\d+)members',1,'1')],'年末在岗人数。')
    collect('专利存量','有效专利','项',[
        ('annual',19,r'有效专利(\d+)件',1,'1'),('senior',172,r'obtained(\d+)validpatents',1,'1')],'年末有效专利，非当年新申请。')
    collect('隔膜收入','隔膜业务收入','万元',[
        ('annual',22,r'锂离子电池隔膜新能源新材料(\d+\.\d{2})','0.0001','0.01')],'年报分行业收入，元换算万元。')
    collect('涂覆销量','涂覆隔膜销量','千平方米',[
        ('senior',238,r'Coatedseparators\.*\d{7}\d{6}\d+\.\d{2}\d{7}\d{7}\d+\.\d{2}\d{7}(\d{7})\d+\.\d{2}',1,'1')],'涂覆产品销量，未将其当作陶瓷单品销量。')
    collect('成品均价','涂覆隔膜平均售价','元/平方米',[
        ('senior',238,r'Coatedseparators\.*\d{7}\d{6}\d+\.\d{2}\d{7}\d{7}\d+\.\d{2}\d{7}\d{7}(\d+\.\d{2})',1,'0.01'),
        ('price',32,r'星源材质涂覆隔膜未披露(\d+\.\d{2})',1,'0.01')],'成品均价，非纯加工费。')
    collect('分部毛利率','涂覆隔膜毛利率','%',[
        ('senior',240,r'Coatedseparators\.*\d+\.\d\d{6}\d{2}\.\d\d{6}(\d{2}\.\d)',1,'0.1')],'涂覆分部，非公司综合毛利率。')
    collect('客户集中度','前五大客户收入占比','%',[
        ('annual',25,r'前五名客户合计销售金额占年度销售总额比例(\d+\.\d+)%',1,'0.01'),
        ('senior',15,r'accountingfor\d+\.\d%[^%]{1,18}%and(\d+\.\d)%',1,'0.1')],'需核对营业收入分母和客户合并范围。')
    collect('总产量','隔膜产量','百万平方米',[
        ('annual',24,r'生产量万㎡(\d+\.\d{2})','0.01','0.001'),
        ('senior',166,r'ActualProductionVolume.{1,24}?\d{4}\.\d\d{4}\.\d(\d{4}\.\d)',1,'0.1')],'需核对生产工序及并表范围。不得等同于产能。')
    if rows:return dict(rows=rows,matched=sum(t['state']=='相符' for t in rows),total=len(rows))
