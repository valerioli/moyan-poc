"""Evidence coverage, not a predicted investment outcome. Only fixed industry terms leave this process."""
import hashlib, json, re, time, threading, os
from pathlib import Path
from collections import OrderedDict
from functools import lru_cache
import assistant, literature, markets, diligence, discovery
from concurrent.futures import ThreadPoolExecutor
_workers=ThreadPoolExecutor(4,thread_name_prefix="research")

CATEGORIES={
 'battery':r'锂电|电池隔膜|电芯|动力电池|储能电池|battery|lithium',
 'hydrogen':r'电解槽|制氢|氢能|质子交换|电解水|燃料电池|electrolys|hydrogen',
 'nf':r'纳滤|nanofiltration|\bNF\d*\b',
 'uf':r'超滤|ultrafiltration|\bUF\b',
 'gas':r'气体分离|沼气|碳捕集|气体净化|gas separation|biogas',
 'acoustic':r'声学|扬声器|麦克风|听筒|acoustic',
 'electronics':r'封装|光学|半导体|显示屏|光伏|电子器件|chip|optical|semiconductor|photovoltaic',
 'packaging':r'食品|包装|保鲜|阻隔膜|packaging|freshness',
 'water':r'反渗透|水处理|净水|淡化|污水|中空纤维|膜通量|海水|水质|desalination|osmosis|water treatment',
}
DIM=[
 ('团队与分工','Team',r'负责人|团队成员|联合创始|研发总监|教授|工程师|founder|principal investigator'),
 ('技术指标','Performance',r'通量|选择性|截留率|脱盐率|阻隔率|孔径|电阻|强度|透过率|耐温|WVTR|rejection|flux|porosity'),
 ('验证条件','Test design',r'测试条件|测试报告|检测报告|实验方法|对照组|测试温度|测试压力|MPa|mg/L|温度.{0,6}℃|test conditions|test report'),
 ('放大与制造','Scale-up',r'产能|中试|小试|样机|样品|产线|良率|试制|pilot|prototype|production line'),
 ('知识产权','IP',r'专利|技术许可|知识产权|发明人|patent|license'),
 ('客户与需求','Customer',r'目标客户|客户|采购|订单|合同|试用|采购意向|customer|order|end user'),
 ('市场口径','Market',r'市场规模|市场容量|年需求|可达客户|市场份额|TAM\b|SAM\b|SOM\b|market size'),
 ('单位经济性','Economics',r'成本|单价|毛利|报价|经济性|售价|cost|margin|price'),
]
@lru_cache
def facts():
    docs=[]
    for path in sorted((Path(__file__).parent/'knowledge').glob('*.md')):
        for line in path.read_text('utf8').splitlines():
            if line.startswith('- {'):
                row=json.loads(line[2:])
                if row['url'].startswith('https://'):
                    docs.append(dict(row,collection=path.stem))
    return docs

def classify(text):
    scores={k:len(re.findall(v,text,re.I)) for k,v in CATEGORIES.items()}
    for name in ('uf','nf'):
        if scores[name]:scores[name]+=scores['water']
    return max(scores,key=scores.get) if any(scores.values()) else 'other'

def select(domain):
    order=[domain]+(['water'] if domain in ('nf','uf') else [])
    rows=[v for v in facts() if v['domain'] in order and v['kind']!='team']
    return sorted(rows,key=lambda x:(order.index(x['domain']),x['kind']!='technology',x['collection']!='products'))

def excerpt(raw, match):
    # Prefer the clause containing the hit. Never attach a neighbouring page
    # label, OCR header or the next line's measurements to the selected claim.
    a,b=match.span()
    line_start=raw.rfind('\n',max(0,a-95),a)+1
    start=max(0,line_start,a-95)
    left=raw[start:a]
    right=raw[b:b+125]
    sep=r'[。！？；;|\n]|(?<=\D)[，,]|[，,](?=\D)|(?<=\D)\.\s'
    for boundary in re.finditer(sep,left):
        start=a-len(left)+boundary.end()
    end_match=re.search(sep,right)
    end=b+(end_match.start() if end_match else len(right))
    # Text layers often wrap a measured value onto its own line. Continue only
    # for a numeric quantity with a unit and a claim that still lacks a value.
    if end_match and end_match.group()=='\n' and not re.search(r'\d',raw[b:end]):
        qty=re.match(r'[ \t]*(?:约|达|为|[<>≤≥~])?\s*\d[\d,.]*(?:\s*[万亿千百])?\s*(?:平方米|平方千米|件|%|％|人|家|元|美元|吨|个|公斤|千克|米|℃|nm|lmh|bar|mpa|m²|μm|kg)(?:\s*/\s*(?:年|月|日|平方米|m²))?',raw[end+1:end+64],re.I)
        if qty and '\n' not in qty.group():
            end+=1+qty.end()
    result=re.sub(r'\s+',' ',raw[start:end]).strip()
    if start>0 and start==a-95: result='…'+result
    if end<len(raw) and not end_match: result+='…'
    return result

# Show where supporting detail was mentioned, without drawing conclusions from a match.
_TOPICS = [
    '负责人:负责人|创始|founder 研发:研发|研究员|教授 工程:工艺|工程师 分工:负责|分工|担任 成果:投产|交付|验收|获奖',
    '通量:通量|flux 分离:选择性|截留|脱盐|rejection 结构:孔径|厚度|层数 性能:透过率|强度|阻隔|电阻 稳定性:寿命|稳定性|耐温|衰减',
    '样品:样品|样本|批号 工况:温度|压力|MPa|℃ 对照:对照|空白组 复测:重复|复测|误差 报告:测试报告|检测报告|第三方',
    '制样:制样|样品|样机 小试:小试|试制 中试:中试|pilot 产能:产能|产线|年产 良率:良率|合格率',
    '专利:专利|patent 权利人:权利人|申请人 许可:许可|license 授权:专利授权|授权专利 布局:布局|FTO',
    '客户:客户|customer 需求:需求|痛点 试用:试用|送样|试样 合同:合同|订单|order 回款:回款|收款|到账',
    '总需求:TAM\b|市场规模|市场容量 可服务:SAM\b|可服务市场 可获得:SOM\b|可得份额 年需求:年需求|年采购 客户群:客户群|可达客户|细分市场',
    '售价:单价|报价|售价|price 成本:成本|cost 毛利:毛利|margin 费用:费用|加工费 回收:回收期|投资回报',
]


def _topics(pages, index):
    axes=[]
    for pair in _TOPICS[index].split():
        label,pattern=pair.split(':')
        chosen=None
        for item in pages:
            m=re.search(pattern,item['text'],re.I)
            if not m:continue
            quote=excerpt(item['text'],m)
            if re.search(r'暂无|未提供|尚无|待补|未披露|无法核实|尚未|not available|unknown|无专利',quote,re.I):
                continue
            chosen=dict(id=item['id'],name=item.get('name','申报原件'),page=item['page'],quote=quote[:150])
            break
        axes.append(dict(label=label,source=chosen))
    return axes


def snapshot(pages):
    body='\n'.join(x['text'] for x in pages)
    domain=classify(body)
    dims=[]
    for title,en,pattern in DIM:
        best=None
        for page in pages:
            for match in re.finditer(pattern,page['text'],re.I):
                raw=page['text']
                clip=excerpt(raw,match)
                if re.search(r'暂无|未提供|尚无|待补|未披露|无法核实|尚未|not available|unknown|无专利',clip,re.I):
                    continue
                strong=bool(re.search(r'[\d.]+\s*(?:%|％|年|个|家|万元|元|万平|平米|平方米|℃|nm|lmh|bar|mpa|m²|μm|件|公斤|吨)|(?:CN|US|WO)\s?\d{6}',clip,re.I))
                score=2 if strong else 1
                if best is None or score>best['points']:
                    best=dict(id=page['id'],page=page['page'],quote=clip,points=score)
                if strong:break
            if best and best['points']==2:break
        dims.append(dict(label=title,en=en,profile=_topics(pages,len(dims)),**(best or dict(points=None))))
    num=sum(1 for d in dims if d['points'])
    pts=sum(d['points'] or 0 for d in dims)
    annotations=[]
    for x in pages:
        if len(annotations)>=160:break
        labels=[i for i,d in enumerate(DIM) if re.search(d[2],x['text'],re.I)]
        annotations.append(dict(id=x['id'],page=x['page'],name=x['name'],labels=labels,empty=not x['text'].strip()))
    return {'domain':domain,'dims':dims,'coverage':num,'score':round(50*pts/num) if num else None,
            'notes':annotations,'total':len(pages),'market':markets.estimate(domain,pages),
            'refs':select(domain),'libraryCount':len(facts())}

def general_context(prompt):
    key=classify(prompt)
    rows=select(key)[:3] if key!='other' else []
    return ' '.join(row['title']+' '+row['fact']+' '+row['use'] for row in rows)[:1200]

_jobs=OrderedDict()
_lock=threading.Lock()
def screening(pages,actor,first=False,online=True,internal=True):
    data=snapshot(pages)
    domain=data['domain']
    seed=json.dumps([domain,[d['points'] for d in data['dims']],sorted(s['id'] for s in pages),hashlib.sha256(json.dumps([x['text'] for x in pages]).encode()).hexdigest()])
    key=hashlib.sha256(seed.encode()).digest()
    status={'status':'unavailable','items':[],'at':''}
    data['diligence']=diligence.evaluate(pages,data['market'])
    search=_workers.submit(discovery.collect,domain,pages,facts(),online) if internal or first else None
    if online and domain!='other':
        status=literature.search(domain)
    if search is not None:
        try:data['discovery']=search.result(timeout=5.8)
        except Exception:data['discovery']={'items':[],'status':'unavailable','topic':'暂无新增对标'}
    if not internal:
        data.pop('diligence',None)
        data.pop('discovery',None)
    data['papers']=status
    # Send a bounded taxonomy and evidence flags. Omit uploads, quotes, URLs and identities.
    with _lock:
        if key not in _jobs and first and domain!='other' and assistant.reserve(actor):
            if len(_jobs)>128:_jobs.popitem(last=False)
            _jobs[key]={'state':'running','text':''}
            def generate():
                try:
                    evidence=', '.join(d['label']+'有线索' for d in data['dims'] if d['points'])
                    refs=' '.join(v['fact']+' '+v['use'] for v in data['refs'][:3])
                    out=assistant.answer('请对 '+domain+' 方向做初筛。列出一个可比指标、一个缺口和最有价值的下一次验证。缺少证据不能判定团队失败，不许编造。',evidence+'。公开行业基准：'+refs,timeout=22)
                    result=dict(state='ok',text=out)
                except Exception:result=dict(state='unavailable',text='')
                with _lock:
                    if key in _jobs:_jobs[key]=result
            threading.Thread(target=generate,daemon=True).start()
        data['model']=dict(_jobs.get(key,dict(state='offline',text='')))
    return data
