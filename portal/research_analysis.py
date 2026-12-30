"""Evidence-linked market bridges. Sector-specific source data lives outside the repository."""
from pathlib import Path
from urllib.parse import urlsplit
import hashlib
import json
import math
import os
import re
import evidence_checks as checks

_FIELDS = {
    "demand": r"(?:市场年需求量?|年需求量?|年用膜量|年市场需求量?|每年需求量?|年均需求量?)",
    "price": r"(?:未税单价|销售单价|单价|预计售价|未税售价|不含税售价|产品售价)",
    "service": r"(?:可服务比例|可服务占比|可触达比例|市场覆盖率)",
    "share": r"(?:可获份额|可得份额|预期份额|可获取份额|预计市占率|目标市占率)",
    "capacity": r"(?:量产设计年产能|有效年产能|年产能|年交付上限|年产能力|年供货能力)",
    "material": r"(?:单位材料成本|材料成本|原料成本)",
    "process": r"(?:加工费|加工成本)",
    "yield": r"(?:综合良率|良率|合格率)",
    "lines": r"(?:可覆盖产线数?|可服务产线数?)",
    "area": r"(?:单线装膜面积|每线用膜面积)",
    "months": r"(?:换膜周期|更换周期|膜寿命)",
}
_AREA = r"(?:平方米|平米|㎡|m²|m2|m\^2)"
_UNITS = dict.fromkeys(['demand','area','capacity'], _AREA)
_UNITS.update(dict.fromkeys(['price','material','process'], r"元(?:/|／|每)"+_AREA))
_UNITS.update(dict.fromkeys(['service','share','yield'], r"[%％]"))
_UNITS.update(lines=r"条",months=r"个月|月|年")


def _extract(pages):
    values, refs, conflicts = {}, {}, set()
    for page in pages:
        for sentence in re.split(r'[。；;]',page.get('text','')):
            text = re.sub(r'\s+','',sentence)
            if re.search(r'竞对|友商|同行|厂商报价|对标|境外|全球|美元|行业报告|参考文献', text):
                continue
            for key, name in _FIELDS.items():
                pattern = name + r'(?:为|[:：]|约为|约|预计|共计|=){0,3}(\d{1,3}(?:,\d{3})+|\d{1,14})(\.\d+)?([万亿千]?)('+_UNITS[key]+r')(?![至~～—-]|/月|每月|以上|以下)'
                for found in re.finditer(pattern,text,re.I):
                    if re.search(r'(未确定|未确认|未披露|不超过|无|没有|(?<!不)含税)$',text[:found.start()]):continue
                    value = float(found[1].replace(',','')+(found[2] or ''))*{'':1,'千':1000,'万':10000,'亿':1e8}[found[3]]
                    if key=='months' and found[4]=='年':value *= 12
                    if key in ('service','share','yield'):
                        if value>100:continue
                        value /= 100
                    if key in ('price','months','area','yield') and not value: continue
                    if key in values and values[key]!=value:conflicts.add(key)
                    values[key] = value
                    refs[key] = dict(source=page.get('id',''),page=page.get('page',0),url='')
    for k in conflicts:
        values.pop(k,None)
        refs.pop(k,None)
    return values, refs, conflicts


def _catalog(sector,folder,research):
    """Use only curated measurements accompanied by a hash-matching original."""
    raw=os.environ.get('MOYAN_RESEARCH_CATALOG')
    if not raw or sector not in ('A','B','N',*checks.ROUTES):return {},{},[]
    root=Path(raw).resolve()
    try:
        spec=json.loads((root/'catalog.json').read_text('utf8'))[sector]
    except (OSError,KeyError,TypeError,ValueError):return {},{},[]
    references={}
    added=[]
    known={i.get('sha256'):i for i in research.setdefault('items',[]) if isinstance(i,dict)}
    urls={i.get('url'):i.get('sha256') for i in known.values()}
    for key,rec in spec.get('items',{}).items():
        path=(root/rec['file']).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size>28_000_000:continue
        if urlsplit(rec['url']).scheme!='https':continue
        data=path.read_bytes()
        digest=hashlib.sha256(data).hexdigest()
        if digest!=rec['sha256']:continue
        item=known.get(digest)
        if item and _verified(folder,item) is not None:
            references[key]=item
            continue
        if urls.get(rec['url']) not in (None,digest):
            research.setdefault('errors',[]).append({'source':rec['title'],'reason':'同一网址原件已更新，旧参数待复核。'})
            continue
        if path.suffix not in ('.pdf','.html','.xlsx','.json'):continue
        item=dict(rec,archived=True,provenance='verified_catalog')
        item['id']='src-'+digest[:16]
        item['file']='originals/'+item['id']+path.suffix
        if not folder:continue
        target=(Path(folder)/item['file']).resolve()
        if not target.is_relative_to(Path(folder).resolve()) or not target.is_relative_to((Path(folder)/'originals').resolve()):continue
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)
        references[key]=item
        added.append(item)
        known[digest]=item
        urls[item['url']]=digest
    research['items'].extend(added)
    return spec,references,list({i['id']:i for i in references.values()}.values())


def _fmt(v):
    if v is None:return '待核'
    return f'{v:,.2f}'.rstrip('0').rstrip('.')


def _amount(v):
    return round(v,2) if v is not None and math.isfinite(v) else None


def _mul(*args):
    return math.prod(args) if None not in args else None


def _metric_claim(pages,sector):
    if not sector:return {}
    pattern = r'(?:水解离电压|水解电压|跨膜电压)' if sector=='A' else r'(?:水通量|渗透通量|分离因子)' if sector=='B' else r'(?:脱盐率|截留率|脱除率|纯水通量|透过率|孔径|拉伸强度|分离系数|渗透率)'
    pattern={'FLEX':'透氧量','OPT':'剥离力','CER':'热收缩率','ALK':'面积电阻','TEXTILE':'平均通量','JUICE':'初始通量'}.get(sector,pattern)
    for page in pages:
        text=re.sub(r'[\r\n]+\s*','',page.get('text') or '')
        m=re.search(pattern+r'.{0,8}\d',text)
        if m:
            start=max(0,text.rfind('。',0,max(0,m.start()-24))+1, m.start()-125)
            return dict(source=page.get('id',''),page=page.get('page',0),value=text[start:m.start()+92].strip())
    return {}



# Route by the submitted technology first. A citation in a comparison appendix
# must not select a different project's commercial benchmarks.
_FAMILIES = {
    'A': ('双极膜电渗析', r'双极膜|bipolar membrane|(?<![a-z])BMED(?![a-z])'),
    'B': ('乙醇脱水分子筛膜', r'分子筛膜|沸石膜|zeolite membrane|(?<![a-z])NaA(?![a-z])'),
    'N': ('水处理纳滤膜', r'纳滤|nanofiltration|\bNF(?:90|270|1000)\b'),
    'G': ('气体分离膜', r'气体分离膜|气体渗透膜|gas separation membrane'),
    'U': ('超滤膜', r'超滤|ultrafiltration'),
    'R': ('反渗透膜', r'反渗透|reverse osmosis'),
    'M': ('微滤膜', r'微滤|microfiltration'),
    'H': ('中空纤维膜', r'中空纤维膜|hollow fiber membrane'),
    'F': ('光学膜', r'光学膜|光学保护膜|偏光片保护膜|optical film'),
    'D': ('电池隔膜', r'电池隔膜|电池分隔膜|battery separator'),
    'C': ('陶瓷膜', r'陶瓷膜|ceramic membrane'),
}
_LABELS = {k:v[0] for k,v in {**_FAMILIES,**checks.ROUTES}.items()}


def _sector(project, pages):
    title = str(project.get('title') or '').strip()
    front = (pages[0].get('text') or '')[:350] if pages else ''
    body = title+'\n'+'\n'.join((p.get('text') or '')[:2400] for p in pages[:5])
    for block in (title, front.split('\n')[0], front, body):
        text = re.sub(r'(?<=\w)\s+(?=[\u3400-\u9fff])','',block)
        if re.search(r'有机溶剂纳滤|有机相纳滤|organic solvent nanofiltration',text,re.I):
            return ''
        result = [k for k,(_,pattern) in _FAMILIES.items() if re.search(pattern,text,re.I)]
        if len(result)>1:
            result = [k for k in result if k not in ('C','H')] or result
        special=checks.focus(text)
        if special and (not result or set(result)<=dict(JUICE={'U','H'},OPT={'F'},CER={'D','C'}).get(special,set())):
            return special
        if not result:
            if re.search(r'[\u3400-\u9fff]{2,}膜',text):
                return ''
            continue
        if len(result)!=1:return ''
        if result[0]=='B' and not (re.search('乙醇|ethanol',body,re.I) and re.search('脱水|渗透汽化|pervaporation|dehydration',body,re.I)):
            return ''
        return result[0]
    return ''


def _verified(folder, item):
    """Read only job snapshots; never follow a path supplied by a BP."""
    if not folder or not item.get('id') or not item.get('file'):return None
    try:
        root=Path(folder).resolve()
        path=(root/item['file']).resolve()
        if not path.is_relative_to(root) or not path.is_relative_to((root/'originals').resolve()):return None
        if not path.is_file() or path.stat().st_size>28_000_000:return None
        data=path.read_bytes()
        return data if hashlib.sha256(data).hexdigest()==item.get('sha256') else None
    except (OSError,ValueError,TypeError):
        return None


def _raw_records(data, item):
    """A title/excerpt alone is not evidence. Extract from the signed-off bytes."""
    if data.startswith(b'%PDF'):
        try:
            import fitz
            with fitz.open(stream=data,filetype='pdf') as doc:
                p=int(item.get('page') or 1)-1
                indices=dict.fromkeys([max(p,0),*range(min(3,len(doc)))])
                for i in indices:
                    if i < len(doc):yield i+1,doc[i].get_text()[:18000]
        except Exception:
            return
        return
    mime=(item.get('mime') or '').split(';')[0]
    if mime not in ('text/html','text/plain','application/xhtml+xml'):return
    from html import unescape
    text=data[:800000].decode('utf8','replace')
    if 'html' in mime:
        text=re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>','',text,flags=re.S|re.I)
        text=unescape(re.sub(r'<[^>]{1,500}>',' ',text))
    yield 0,text


def _additional(sector, items, folder):
    """Harvest only explicitly qualified claims in archived source documents."""
    found, markets = {}, {}
    if not sector:return [],None
    name=_LABELS[sector]
    market=re.compile(r'(20\d\d)年(?:中国|我国|国内)'+re.escape(name)+r'(?:行业)?市场规模(?:达到|约为|为|达)(\d{1,7}(?:\.\d{1,4})?)(亿元|万元|元)(?![至~～—-]|以上|以下|左右|/月)')
    model=re.compile(r'(?:型号|产品型号|Model)[:：]?([A-Za-z][A-Za-z0-9_/.-]{2,35})',re.I)
    metric=re.compile(r'(?:稳定截留率|截留率|分离系数|渗透率|脱盐率|纯水通量|产水量|水通量|透过率|孔径|拉伸强度)(?:为|达|[:：])?([<>≥≤]?\d{1,8}(?:\.\d+)?(?:[%％]|GPU|LMH|m³/d|MPa|nm|μm|L/\(m²·h\)))',re.I)
    for item in items[:48]:
        if not isinstance(item,dict) or item.get('provenance')=='verified_catalog':continue
        if item.get('kind') not in ('filing','benchmark','market','product','technical','official','web','product_sheet'):continue
        url=item.get('url','')
        if not url.startswith('https://'):continue
        raw=_verified(folder,item)
        if not raw:continue
        for page,text in _raw_records(raw,item):
            ref=dict(source=item['id'],page=page,url=url)
            for part in re.split(r'[。；;！？]',text):
                part=re.sub(r'\s+','',part)
                if len(part)>360 or not re.search((checks.ROUTES[sector][-1] if sector in checks.ROUTES else _FAMILIES[sector][1]),part,re.I):continue
                if re.search(r'暂无|未披露|尚无|无法|未达|并非|不含|谣传|预计|预测|假设|模拟|传言|虚构|引用示例|不实|样例|目标值|不代表|未来',part):continue
                m=market.search(part)
                if m and float(m[2]):
                    amount=float(m[2])*{'亿元':1e8,'万元':1e4,'元':1}[m[3]]
                    markets.setdefault(m[1],{})[amount]=dict(amount=amount,year=m[1],name=name,**ref)
                models=list(model.finditer(part))
                if len(models)!=1 or not re.search(r'\d',models[0][1]):continue
                metrics=[x[0] for x in metric.finditer(part)]
                if not metrics:continue
                label=models[0][1]
                conditions=re.findall(r'(?:\d+(?:\.\d+)?(?:℃|°C|MPa|bar|ppm)|回收率\d+%)',part)
                found.setdefault(label.casefold(),dict(name=urlsplit(url).hostname,model=label,method='原件规格候选',
                    metric='，'.join(metrics[:3]),conditions='，'.join(conditions[:4]) or '工况待核',
                    verdict='公开资料自动摘录，须复核型号、系统边界与试验方法。',price='同规格价格待核',comparable=False,**ref))
    last=markets[max(markets)] if markets else {}
    return list(found.values()),next(iter(last.values())) if len(last)==1 else None


def _matching_nf(pages, definition):
    """Only compare a reported *stabilized* rejection at every stated test condition."""
    rows=[]
    if not definition:return None
    for p in pages:
        for sentence in re.split(r'[。；;]',p.get('text') or ''):
            txt=re.sub(r'\s+','',sentence).replace('MgSO₄','MgSO4').replace('硫酸镁','MgSO4').replace('，',',').replace('MgSO4','MgSO4,')
            if re.search(r'目标|约为|预计|竞品|对照|不低于|至少|上限|NaCl|氯化钠|混盐|混合|工况未|未测|标准值|设计值|理论|拟达|待测',txt):continue
            if not re.search(r'实测|试验测得|检测结果',txt):continue
            pats=[r'(\d+(?:\.\d+)?)ppm',r'(\d+(?:\.\d+)?)bar',r'(\d+(?:\.\d+)?)(?:℃|°C)',r'回收率(?:为|[:：])?(\d+(?:\.\d+)?)%',r'稳定(?:盐)?(?:脱盐率|截留率|脱除率)(?:为|[:：])?(\d+(?:\.\d+)?)%']
            vals=[re.findall(x,txt,re.I) for x in pats]
            if not all(len(v)==1 for v in vals):continue
            if definition['salt'] not in txt or re.search(r'[<≥≤>~～±]|至\d|\d-\d',txt):continue
            if [float(v[0]) for v in vals[:4]] != [definition[k] for k in ('ppm','bar','celsius','recovery')]:continue
            value=float(vals[4][0])
            if 0<value<=100:
                rows.append((value,dict(source=p.get('id',''),page=p.get('page',0),value=sentence.strip()[:300])))
    return rows[0] if len(rows)==1 else None


def analyze(project,pages,research,folder):
    sector=_sector(project,pages)
    additional,external=_additional(sector,research.get('items',[]),folder)
    spec,src,evidence=_catalog(sector,folder,research)
    vals,refs,conflicts=_extract(pages)
    null=dict(source='',page=0,url='')
    def ref(k,page=0):
        if k in src:return dict(source=src[k]['id'],page=page,url=src[k]['url'])
        return refs.get(k,null)
    def line(label,value,k='',page=0,detail=''):
        return dict(label=label,value=str(value),detail=detail,**ref(k,page))
    def fact(k,label,unit,pct=False):
        v=vals.get(k)
        return line(label,(_fmt(v*100 if pct else v)+unit) if v is not None else '待核', k)
    competitors=[]
    flags=[]
    protocol=[]
    economics=[]
    sensitivity=[]
    markets=[]
    params=spec.get('params',{})
    if conflicts:flags.append('同名测算参数存在不同值，冲突项已停止自动推导。')
    claim=_metric_claim(pages,sector)
    if sector in ('A','B','N') and not src:flags.append('本赛道规格书原件未安装或摘要校验失败，未采用外部基准。')
    if not sector or (not src and not additional):flags.append('赛道不唯一或尚未建立同工况基准，保持原始市场口径。')
    for row in spec.get('competitors',[]):
        key=row['ref']
        if key not in src:continue
        price='未披露同规格报价'
        if key=='a_annual' and '蓝然' in row['name']:price='2025 同类膜主区间 3000–4000 元/㎡，非同款报价'
        if key=='a_fb' and 'a_fb2' in src:price='试片 20×30 cm，493 美元/张'
        c={k:v for k,v in row.items() if k not in ('ref','page','test')}
        c.update(ref(key,row['page']),basis='catalog',price=price,comparable=False,claim=claim)
        if key=='a_fb' and 'a_fb2' in src:c['priceRef']=ref('a_fb2')
        if key=='a_annual' and '蓝然' in row['name']:c['priceRef']=ref('a_annual',161)
        pair=_matching_nf(pages,row.get('test')) if sector=='N' else None
        if pair:
            value,sample=pair
            delta=round(value-row['test']['rejection'],4)
            c.update(comparable=True,claim=sample,deltaPP=delta,
                verdict='列示工况一致。项目自述稳定值 '+_fmt(value)+'%，较规格值相差 '+f'{delta:+.2f}'+' 个百分点，须同台复验。')
        competitors.append(c)
    seen={x['model'].casefold() for x in competitors}
    for c in additional:
        if len(competitors)>=16:break
        if c['model'].casefold() not in seen:
            competitors.append(dict(c,claim=claim,basis='live'))
            seen.add(c['model'].casefold())
    demand,price,service,share,capacity,lines,area,months,material,fee,yield_=[vals.get(k) for k in ('demand','price','service','share','capacity','lines','area','months','material','process','yield')]
    def bridge(key,label,tam,formula,assumptions,steps,source='',page=0,local=False,sam0=None):
        sam=sam0 if local else _mul(tam,service)
        potential=_mul(sam,share)
        cap=_mul(capacity,price)
        som=min(potential,cap) if potential is not None and cap is not None else None
        if not local:steps.append(fact('service','可服务比例','%',True))
        steps.extend([fact('share','可获份额','%',True),fact('capacity','年产能',' ㎡'),fact('price','项目单价',' 元/㎡')])
        steps.append(line('可争取额 / 供货上限',_fmt(potential)+' / '+_fmt(cap)+' 元/年'))
        if potential is not None and cap is not None and potential>cap:
            flags.append(label+'受年产能约束，可争取额超供货上限 '+_fmt(potential-cap)+' 元/年。')
        markets.append(dict(key=key,label=label,unit='元/年',tam=_amount(tam),sam=_amount(sam),som=_amount(som),steps=steps,formula=formula+'。SOM 取 SAM × 可获份额与年产能 × 单价的较小值。',assumptions=assumptions,**ref(source,page)))
    bridge('A','申报需求',_mul(demand,price),'年需求 × 项目单价，再按可服务比例收窄','按申报自述复算。产能按可售面积处理，需核对良率是否已扣除。',[fact('demand','年度用膜',' ㎡')],'demand')
    peer=None
    if sector=='A' and 'a_annual' in src:
        ratio=params['peer_membrane']/params['peer_device']
        base=params['ed_cny']*ratio
        peer=ref('a_annual',161)
        bridge('B','行业支出类比',base,'国内电渗析设备额 × 可比企业双极膜单销收入/设备收入，再取可服务比例',
               '跨年支出代理。企业销售结构不代表全行业膜片占比，设备内含膜和整套交付未拆价。本口径仅测试数量级。',[
               line('2026 中国设备预测','8.69 亿元，QY Research','a_annual',72),
               line('2025 膜片单销','963.22 万元','a_annual',161),line('2025 设备收入','22,142.08 万元','a_annual',298),
               line('类比比率',_fmt(100*ratio)+'%，不代表设备 BOM 占比','a_annual',161)],'a_annual',72)
    elif sector=='B' and all(k in src for k in ('b_mysteel','b_bio')):
        base=params['tons']/params['plant']*params['area']/params['years']*params['peer_price']
        peer=ref('b_bio',12)
        bridge('B','国内在产规模类比',base,'在产规模 ÷ 算例年产 × 单线面积 ÷ 更换年限 × 算例单价，再取可服务比例',
               '按全部产能均转用膜法的替代情景。学术算例为蒸汽渗透与精馏组合，不能等同液相新膜的实际成交价或当前渗透率。',[
               line('2025 在产能力','486.5 万吨/年，剔除两家停车厂','b_mysteel'),
               line('算例设计产量','1 万吨/年，年运行 8760 小时','b_bio',11),
               line('NaA 用量与报价','90 ㎡ × 20,000 元/㎡，2021 年表 2','b_bio',12),
               line('更换周期','按论文假设 3 年','b_bio',12)],'b_mysteel')
    elif sector=='N' and 'n_ovn' in src:
        bridge('B','国内纳滤膜市场预测',params['market'],'中国纳滤膜行业预测值 × 可服务比例',
               '仅作历史预测情景。未拆工业与家用、膜片与膜元件，不把整行业预测当作申报膜片已成交规模。',[
               line('2025 行业预测','接近 60 亿元，按 60 亿元测试','n_ovn',0,'湖南澳维公开转让说明书申报稿，市政给水章节。')],'n_ovn')
    elif external:
        ext={k:external[k] for k in ('source','page','url')}
        bridge('B','公开披露参照',external['amount'],'公开市场规模 × 可服务比例',
              '原件明确给出地区、年份及计价单位。是否含组件或服务、是否与申报产品边界一致仍待核。',[
              dict(label=external['year']+' 年中国'+external['name'],value=_fmt(external['amount'])+' 元',detail='原件自动摘录，仅作行业参照。',**ext)])
        markets[-1].update(ext)
    else:
        bridge('B','行业支出类比',None,'行业规模 × 适用比例 × 材料价值占比','缺少同口径原件，未采用其他行业总盘。',[])
    local=_mul(lines,area,12/months if months else None,price)
    implied=local/service if local is not None and service else None
    bridge('C','终端换膜推算',implied,'已覆盖线数 × 单线面积 × 12 ÷ 周期月数 × 单价为 SAM，除以覆盖率反推 TAM',
           '只估换膜，不含新增装机。覆盖线数和服务率相关，反推总额不可当作独立实证。',[
           fact('lines','覆盖线数',' 条'),fact('area','单线面积',' ㎡'),fact('months','换膜周期',' 个月'),fact('service','覆盖率','%',True)],'lines',local=True,sam0=local)
    if local is not None and markets[0]['sam']:
        flags.append('终端可服务额与申报值相差 '+_fmt(100*(local/markets[0]['sam']-1))+'%，需逐线确认面积与实际换膜年月。')
    if claim:
        flags.append('核心性能仍是项目自述。'+('FBM 的公开浓度对应氯化钠，电极液含硫酸钠，不能混作试验料液。' if sector=='A' and 'a_fb' in src else '尚未取得组分通量、下游绝压和料液定义全部一致的外部重测。' if sector=='B' else '尚未取得完整同条件复测数据。'))
    economics.extend([fact('price','项目报价',' 元/㎡'),fact('material','单平材料',' 元/㎡'),fact('process','单平加工',' 元/㎡'),fact('yield','申报良率','%',True)])
    unit_cost=None
    if material is not None and fee is not None and yield_:
        unit_cost=(material+fee)/yield_
        economics.extend([line('合格品成本',_fmt(unit_cost)+' 元/㎡','yield',detail='（材料＋加工）÷ 良率。按投入面积计费，未含折旧、封装、质保。'),
                          line('良率损耗',_fmt(unit_cost-fee-material)+' 元/㎡','yield',detail='每合格平方米增加的材料及加工成本。')])
        if price:
            economics.append(line('单平贡献率',_fmt(100*(1-unit_cost/price))+'%','price',detail='1 − 合格品成本 ÷ 未税单价，不等于会计毛利率。'))
            for shift in (-10,0,10):
                p=price*(100+shift)/100
                ratios=[max(yield_-.05,.001),yield_,min(1,yield_+.05)]
                rates=[100*(1-(material+fee)/rate/p) for rate in ratios]
                sensitivity.append(line('报价 '+_fmt(p)+' 元/㎡',' / '.join(_fmt(x)+'%' for x in rates),'yield',
                    detail='单平贡献率。良率情景依次为 '+ ' / '.join(_fmt(r*100)+'%' for r in ratios)+'，报价上下浮动 10% 为压力假设。'))
    if peer:
        refprice=params['peer_price']
        econ_detail='双极膜片销售均价，未提供相同批量报价。' if sector=='A' else '万吨线论文设备估算价，非招标成交。'
        economics.append(dict(label='外部价格参照',value=_fmt(refprice)+' 元/㎡',detail=econ_detail,**peer))
        if price:
            economics.append(dict(label='项目相对价差',value=_fmt((price/refprice-1)*100)+'%',detail='项目单价 ÷ 参照价 − 1。税费、数量与年份未统一。',**peer))
        if sector=='A' or 'b_annual' in src:
            economics.append(line('同行披露毛利率',_fmt(params['peer_margin'])+'%','a_annual' if sector=='A' else 'b_annual',161 if sector=='A' else 14,params['peer_margin_scope']+'。成本边界不同，不作优劣排序。'))
        opt=params.get('price_range')
        if opt and local is not None and price:
            for tag,v in zip(('低价带','基准带','高价带'),opt):
                sensitivity.append(line(tag+'换膜支出',_fmt(local/price*v)+' 元/年','a_annual',161,
                    '2025 价格分层均价 '+_fmt(v)+' 元/㎡ × 覆盖线年换膜面积。只测试客户支出，不当作项目售价。'))
        if sector=='B' and local is not None and months:
            bounds=[2,3,4]
            for years,case in zip(bounds,('短周期','基准','长周期')):
                sensitivity.append(line(case+'换膜支出',_fmt(local*months/(12*years))+' 元/年','b_bio',12,
                 '以论文 3 年为中心，情景 ±1 年。项目装膜面积与报价固定，按 '+str(years)+' 年摊销。'))
    if sector=='A':
        protocol=[
          line('对照选样','对照膜与送验膜同时进场','a_fb',2,'记录型号、湿态面积、批号及供应批次。留存未开封对照样。'),
          line('工况分组','分开记录氯盐规格书与客户硫酸盐工况','a_fb',2,'先复核电极液和进料定义。浓度、电流密度、温度和流量缺一项就不比较。'),
          line('膜堆归因','明确单片压降与整堆电耗','a_annual',128,'同一台架锁定阴阳膜、隔板、极液与终浓度，记录酸碱产量和交叉污染。'),
          line('寿命复核','从短期曲线扩展到客户要求的连续周期','a_bps',0,'记录初始电压、停机清洗和恢复率。并列每公斤碱的电耗，禁止按短测直接年化。')]
        technical=['电极液与料液分别是什么，原始电压曲线在哪一批？','电流效率按酸侧还是碱侧计算，是否有物料平衡？','对照膜更换时是否也改变了阴阳膜配置？','钙镁干扰是否触发清洗，连续试验的失败标准是什么？']
    elif sector=='B':
        protocol=[
          line('基准复核','明确液相、蒸汽以及料液乙醇质量分数','b_shin',0,'核对下游绝压计校准和冷凝损失，质量分数与体积分数分栏。'),
          line('同台对照','先比较同温、同浓度、同绝压的平行组','b_paper',0,'逐批列示膜管有效面积、进出料浓度、总通量和水组分通量。'),
          line('时间序列','同时记录初值、稳态及停机后恢复','b_xlsx',0,'固定称量间隔，统计批次离散度，保留温度漂移与渗透液原始称量。'),
          line('装置口径','由单管有效面积换算实际组件数','b_zeolite',1,'计入端封、缺陷剔除与检修备用，比较再生吸附方案的等产量总能耗。')]
        technical=['下游绝压如何标定，真空波动对通量的影响多大？','报告给的是水通量还是总通量，分离因子如何复算？','为何选用该乙醇浓度，与客户塔顶组成的差距多大？','端封泄漏、热循环和微量酸耐久性分别怎样检测？']
    elif sector=='N':
        protocol=[
          line('同盐种复核','按单盐规格逐支记录，不混用混盐工况','n_nf1000',1,'对照进料浓度单位、温度、操作压力及回收率。'),
          line('定义统一','分列最低脱盐率与稳定脱盐率','n_nf270',1,'记录稳定运行时长、膜面积、温压修正与原始进出水数据。'),
          line('有效面积换算','单支产水量与单位面积通量分栏','n_v',1,'列明膜面有效面积与流量测定日期，对照供应商允差。'),
          line('复测边界','转入真实进水前确认混盐选择性与污染恢复','n_art',0,'同一批号做重复测试，记录清洗后通量恢复。')]
        technical=['原始离子浓度与脱盐率如何复算？','最低指标、稳定值或单支峰值分别是什么？','回收率、压力和有效膜面积是否与对照一致？','混盐水与纯盐试验的失效模式是否一致？']
    else:
        technical=['性能指标在何种试验条件下获得？','是否可提供第三方原始记录？','参照样件是否同批次同工况？','寿命与失效边界如何确认？']
        protocol=[line('项目自述复核','补齐样品批号和试验方法'),line('同台对照','固定温度、压力、浓度和检测方法')]
    questions=technical+[
      ('请提交覆盖 '+_fmt(lines)+' 条产线的去重客户清单与装膜台账。' if lines else '有多少独立产线可以回访，已接触多少家终端？'),
      ('更换周期 '+_fmt(months)+' 个月由哪些历史订单支持？' if months else '膜片更换频率由谁确认？'),
      ('单价 '+_fmt(price)+' 元/㎡对应多大批量，是否包含安装与质保？' if price else '销售含税价、阶梯折扣与质保如何约定？'),
      ('良率 '+_fmt(yield_*100)+'% 指出厂合格还是客户验收，损耗如何入账？' if yield_ else '良率分母和报废成本如何确认？'),
      '核心专利由谁持有，哪些权利要求覆盖拟交付产品？',
      '哪些财政项目使用相同试验、预算或设备，如何区分资助范围？']
    for row in markets:
        if row['key']!='B':
            row['basis']='application' if row.get('tam') is not None or row.get('sam') is not None else 'missing'
        elif row.get('tam') is None:row['basis']='missing'
        elif any(item['id']==row.get('source') for item in src.values()):row['basis']='catalog'
        else:row['basis']='live'
    return dict(sector=_LABELS.get(sector,'待核细分赛道'),
                competitors=competitors,markets=markets,economics=economics,sensitivity=sensitivity,
                flags=flags,protocol=protocol,questions=questions,evidence=evidence,claim=claim)
