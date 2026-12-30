"""Reference-only, source-bound calculations. Never change the submitted form or scores."""
from datetime import datetime, timezone
from decimal import Decimal as D
import hashlib
import os
from pathlib import Path
import re

# A citation can only be emitted if an exact public edition is available.
PUBLIC = {
    'annual': ('Senior-A-2025.pdf','b2f89e89203be051346ab1560a5e1c313c6a99b95c43c837a6d5f5e9b43645c2',
               'https://static.cninfo.com.cn/finalpage/2026-03-31/1225059068.PDF',
               22,'星源材质 · 2025 年年度报告','第 19、22、24、25、27 页分别列出专利、隔膜业务、产销、客户及研发数据。'),
    'senior': ('Senior-HKEX-20260612.pdf','ba041e58ee098abe7e2666b06534c822a2717449b211fabab932bb4eabb57726',
               'https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0612/2026061200031.pdf',
               238,'星源材质 · 招股书','2025 年涂覆隔膜收入与销量见第 238 页，分部毛利见第 240 页。'),
    'ceramic': ('Materials-20251205.pdf','134964428a526c1e235fe95389ea95b7e32c17cd9b509923bb6e96acabea021b',
                'https://pdf.dfcfw.com/pdf/H3_AP202512051794406904_1.pdf',
                13,'材料行情 · 隔膜价格','2025 年 11 月 27 日，9+3 μm 陶瓷涂覆隔膜 0.80–1.175 元/㎡。'),
    'volume': ('GGII-Yishitong-20261216.pdf','8ffccb4986c8fdcac84ffb346cb960c7af181030bc984ca68fac80e0098b3960',
               'https://static.cninfo.com.cn/finalpage/2026-12-16/1225728499.PDF',
               24,'壹石通 · 募集说明书','GGII 统计，2025 年中国隔膜出货 322 亿㎡，其中涂覆 245 亿㎡。'),
    'price': ('Jinli-CNInfo.pdf','4b57823dc68ef7e9e4ae4b8ccda618cf8eb2d6d5a7f7bc451c1e8e87d1156cd9',
              'https://static.cninfo.com.cn/finalpage/2026-12-12/1225720895.PDF',
              32,'佛塑科技 · 问询回复','2025 年金力新能源与星源材质涂覆隔膜均价分别为 1.01 和 1.18 元/㎡。')
}
ARCHIVES = {
    'FLEX':'8dfa0dcf84344b5d0cf88f67759a105f5b248a288486fa5e60e187d3edf11841',
    'OPT':'4abb4aca79ee4f47b2af01f57cd2f4b336af7fccb19a0eabe1f38fe46fa593ed',
    'N':'aa897e79a03224fa622045af3612478b35ab500a92fafe442d61a20ff1610912',
    'CER':'99206da4fa5fe3aea264af0e17b41dc69a2cdaa1292ecd6f1d61927eb347f685',
    'JUICE':'5a0ae2c5d978994d9f20773e1694b909fa1ab665400e4475e556976f2c447b02',
    'ALK':'9286dc6e6a5e9c625964e4f3c9302233a360e1ddc20f07c8f618af3c88fc0896',
    'TEXTILE':'e61a01aadeb230fa110a2689b28b3c7f283b79007faba2b8cc5d1ff6d5e6ca08',
}


def _add_public(items):
    catalog=os.getenv('MOYAN_RESEARCH_CATALOG')
    if not catalog:return
    for name,digest,url,page,title,excerpt in PUBLIC.values():
        if any(x.get('sha256')==digest for x in items):continue
        path=Path(catalog)/'references'/name
        try:
            info=path.stat()
            if info.st_size>12_000_000 or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:continue
        except OSError:continue
        items.append(dict(id='public-'+digest[:16],kind='filing',source='港交所' if 'hkexnews' in url else '东方财富研报' if name.startswith('Materials-') else '巨潮资讯',url=url,title=title,
                          excerpt=excerpt,page=page,sha256=digest,size=info.st_size,referenceFile=name,
                          mime='application/pdf',provenance='verified_catalog',
                          at=datetime.fromtimestamp(info.st_mtime,timezone.utc).isoformat()))


def reference_bytes(item):
    for name,digest,*_ in PUBLIC.values():
        if item.get('referenceFile')==name and item.get('sha256')==digest:
            p=Path(os.environ['MOYAN_RESEARCH_CATALOG'])/'references'/name
            if p.stat().st_size<=12_000_000:
                data=p.read_bytes()
                if hashlib.sha256(data).hexdigest()==digest:return data,name
    raise ValueError('Catalog file not verified')


def _n(x):
    return f'{x:,.2f}'.rstrip('0').rstrip('.')


def _line(label,value,detail,item,page=None,**extra):
    return dict(label=label,value=value,detail=detail,source=item['id'],page=item.get('page',0) if page is None else page,**extra)


def _project(pages):
    """Read explicit, unambiguous commitments only, preserving document/page pointers."""
    hits={}
    def take(key,value,pg):hits.setdefault(key,{}).setdefault(value,pg)
    for pg in pages:
        if pg.get('kind') not in (None,'bp') or not pg.get('id'):continue
        text=re.sub(r'\s+','',pg.get('text','')[:60000])
        amt=r'(\d{1,7}(?:\.\d{1,4})?)万(?:元|人民币)'
        for m in re.finditer(r'(?:项目总预算|项目预算|验证预算|总预算|预算总额|预算合计)[为共约：:]?'+amt,text):
            take('budget',D(m[1]),pg)
        for m in re.finditer(r'(?:自筹(?:资金)?|已到位(?:资金)?)[为共约：:]?'+amt+r'(?:已到位|已落实|到账)',text):
            take('funded',D(m[1]),pg)
        for m in re.finditer(r'(?:资金缺口|缺口|尚缺|另)[为约：:]?'+amt+r'(?:待落实|尚待落实|尚未落实|待筹|待补)?',text):
            if not m[0].startswith('另') or '待' in m[0]:take('gap',D(m[1]),pg)
        for m in re.finditer(r'(?:首轮|首期|第一阶段)[^。；]{0,42}?(?:支出|预算|需投入)[为共约：:]?'+amt,text):
            take('first',D(m[1]),pg)
        for m in re.finditer(r'第(\d{1,3})周(?:计划|预计|前|内)?(?:提交|完成|出具|交付)([^。，；]{0,14}(?:报告|样件|样品|送样|复测|试验))',text):
            if int(m[1])>0:take('week',(int(m[1]),m[2]),pg)
        for m in re.finditer(r'(?:提供|申请|共需|需要|使用)(\d{1,5})小时([^，。；]{0,8}机时)',text):
            take('machine',(int(m[1]),m[2]),pg)
        for m in re.finditer(r'(?:验证周期|中试周期|测试周期|项目周期|验证期|试验周期)(?:预计|为|约|：|:)?(\d{1,3})(个月|周|天)',text):
            if int(m[1])>0:take('duration',m[1]+m[2],pg)
        for m in re.finditer(r'(?:连续运行|老化|连续测试|累计运行)(\d{1,5})小时',text):
            if int(m[1])>0:take('hours',int(m[1]),pg)
    uniq={k:next(iter(v)) for k,v in hits.items() if len(v)==1}
    rows=[]
    def add(k,label,value,detail,*others):
        pg=hits[k][uniq[k]]
        links=[]
        for q in others:
            if q in uniq:
                other=hits[q][uniq[q]]
                if other is not pg and other not in links:links.append(other)
        rows.append(_line(label,value,detail,pg,also=[dict(source=a['id'],page=a.get('page',1)) for a in links]))
    b,f,first=map(uniq.get,['budget','funded','first'])
    if b and b>0:
        add('budget','总预算',_n(b)+' 万元','申报预算，实际发生额以支出凭证为准。')
        if f is not None and 0<=f<=b:
            if 'gap' in hits and uniq.get('gap')!=b-f:
                add('funded','资金缺口','需对账','申报缺口与预算减到位资金不一致，暂停计算。','budget')
            else:
                add('funded','资金缺口',_n(b-f)+' 万元',f'预算 {_n(b)} − 自筹已到位 {_n(f)} 万元，覆盖 {_n(100*f/b)}%。','budget')
        if first is not None and 0<first<=b:
            add('first','首轮支出',_n(first)+' 万元',f'占预算 {_n(100*first/b)}%，首轮后剩余预算 {_n(b-first)} 万元。','budget')
            if f is not None and 0<=f<=b:
                add('first','首轮后自筹结余' if f>=first else '首轮资金不足',_n(abs(f-first))+' 万元',
                    f'按已到位 {_n(f)} 万元优先支付首轮 {_n(first)} 万元，未扣除其他占用。','funded')
    if 'duration' in uniq:add('duration','计划周期',uniq['duration'],'申报排期，尚需确认实际起止日。')
    if 'week' in uniq:
        week,goal=uniq['week']
        add('week','计划交付',f'第 {week} 周',goal+'。以项目启动周为第 1 周。')
    if 'machine' in uniq:
        hours,desc=uniq['machine']
        add('machine','申请机时',f'{hours} 小时',desc+'，单列设备占用时间。')
    if 'hours' in uniq:
        hr=uniq['hours']
        add('hours','试验时长',f'{hr} 小时',f'连续折算 {_n(D(hr)/24)} 天，仅覆盖本项试验。')
    return rows


def enrich(analysis,pages,items):
    import research_analysis
    sector=next((k for k,v in research_analysis._LABELS.items() if v==analysis.get('sector')),None)
    if sector=='CER':_add_public(items)
    known={x.get('sha256'):x for x in items if x.get('provenance')=='verified_catalog'}
    base=known.get(ARCHIVES.get(sector)) if sector in ARCHIVES else None
    peer=[]
    if sector=='CER':
        ceramic=known.get(PUBLIC['ceramic'][1])
        if ceramic:
            peer.append(_line('陶瓷隔膜行情','0.80–1.175 元/㎡','2025-11-27，9+3 μm 陶瓷涂覆成品。试样规格与批量需另核。',ceramic,13))
        volume=known.get(PUBLIC['volume'][1])
        price=known.get(PUBLIC['price'][1])
        if volume:
            peer.append(_line('中国涂覆隔膜出货','245 亿㎡','2025 年 GGII 统计，全部隔膜 322 亿㎡，涂覆占 76.09%。',volume,24))
        if price:
            peer.append(_line('同行成品均价','1.01–1.18 元/㎡','2025 年金力新能源 1.01、星源材质 1.18。含基膜，不能当涂层加工费。',price,32))
        if volume and price:
            lo,hi=(D(245)*v for v in (D('1.01'),D('1.18')))
            peer.append(_line('行业规模情景',f'{lo}–{hi} 亿元',
                '2025 年中国涂覆隔膜出货 × 两家成品均价。涵盖各类涂覆，未拆陶瓷工艺，企业销售地区不同。',volume,24,
                also=[dict(source=price['id'],page=32)]))
        if price:
            peer.append(_line('成品与基膜价差','0.46 元/㎡','星源材质 2025 年涂覆成品 1.18 − 湿法基膜 0.72。规格、地区及客户结构均有影响。',price,32))
        senior=known.get(PUBLIC['senior'][1])
        if senior:
            cost=(D(3017028)-645427)/2557598
            profit=D(645427)/2557598
            peer.append(_line('涂覆成品单位成本',f'{cost:.4f} 元/㎡',
                '星源材质 2025 年（销售收入 3,017,028 − 毛利 645,427）千元 ÷ 销量 2,557,598 千㎡。',senior,238,
                also=[dict(source=senior['id'],page=240)]))
            peer.append(_line('涂覆成品单位毛利',f'{profit:.4f} 元/㎡',
                '星源材质 2025 年涂覆隔膜毛利 ÷ 销量。分部毛利率 21.4%，涵盖多种涂覆产品。',senior,240,
                also=[dict(source=senior['id'],page=238)]))
        elif base:
            peer.append(_line('同行毛利率','18.01%','恩捷 2025 年锂电池隔膜收入 116.30 亿元、营业成本 95.35 亿元。混合产品口径。',base,15))
    if base and sector in ('N','FLEX','OPT'):
        title,unit,revenue,cost,volume,page,scope={
           'FLEX':('永新股份','吨','830536502.84','707367244.89','67892.23',16,'塑料软包装薄膜，销量见第 17 页。'),
           'N':('沃顿科技','支','1274220334.99','754070859.61','6638048',18,'膜产品混合口径，含多类元件。'),
           'OPT':('斯迪克','㎡','2077681516.96','1414442335.83','533821352.51',25,'功能性薄膜及电子级胶粘材料合并口径。')
        }[sector]
        sales,expense,vol=map(D,(revenue,cost,volume))
        other=[dict(source=base['id'],page=17)] if sector=='FLEX' else []
        for label,v in [('收入',sales),('营业成本',expense),('毛利',sales-expense)]:
            peer.append(_line('同行单位'+label,_n(v/vol)+' 元/'+unit,
                f'{title} 2025 年{label} {_n(v)} 元 ÷ {_n(vol)} {unit}。'+scope,base,page,also=other))
        if sector=='OPT':
            peer.extend([_line('供应商认证','6–12 个月','行业通常周期，部分核心材料超过 1 年。',base,16),
                         _line('回款账期','90–120 天','中游模切厂常见账期，需另核合同。',base,17)])
        if sector=='N':
            for ref in analysis.get('marketEvidence',[]):
                if ref.get('source')==base['id']:ref['page']=18
    if base and sector=='JUICE':
        peer.extend([_line('下游产销率','81.49%','安德利 2024 年苹果汁销量约 10.74 万吨 ÷ 产量约 13.18 万吨。',base,16),
                     _line('下游毛利率','23.56%','2024 年果汁及香精收入约 13.64 亿元、成本 10.42 亿元。未拆膜采购支出。',base,14)])
    if base and sector=='TEXTILE':
        peer.extend([_line('处理运营成本','0.61 欧元/m³','表 7 每立方米进水。含环境税费、维修及换膜，需统一计价边界。',base,0),
                     _line('回用水量','644 m³/日','论文模型，进水 920 m³/日 × 回收率 70%。',base,0),
                     _line('节水与免排','914.48 欧元/日','按 644 ×（0.56 + 0.86）试算，未扣运营成本。',base,0)])
    if base and sector=='ALK':
        peer.append(_line('同行名义产能','50 万㎡/年','按年产能 ÷ 12 折约 4.17 万㎡/月，实际产出还取决于开工率及良率。',base))
    analysis.update(projectResources=_project(pages),comparables=peer)
