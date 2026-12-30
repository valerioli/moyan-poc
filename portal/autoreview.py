"""Project-specific working papers. No workflow transitions or external I/O here."""
import re
from collections import defaultdict

import rubric
import stage_report

STAGES = ('申报与初筛','立项评估','方案与立项','实施与管控','验收转化')
TYPES = (
    ('结构参考',r'空表|模板|初筛评分表|初筛分级标准|参考样式|自测用例|盲评选票导入格式'),
    ('受理索引',r'受理登记簿|收件台账|\.eml$'),
    ('跟进台账',r'日常跟进|进度台账|跟踪台账'),
    ('阶段报告',r'阶段报告|里程碑|验收报告'),
    ('申报登记',r'登记表|申请书|申报函'),
    ('行业对标',r'标准与主流竞品|竞品参考|行业汇编'),
    ('设备台账',r'工位|设备.*台账'),
    ('专利与权属',r'专利|权属|知识产权'),
    ('外部记录',r'工商|备案|环评|裁判|许可|处罚|司法|执行|公示|年报'),
    ('财务凭证',r'资信|授信|成本|资金|存款|预算|财务|出资'),
    ('客户验证',r'回执|意向|客户|协议|订单'),
    ('技术实测',r'检测|测试|实测|试验|初测|样片|样卷'),
    ('项目方案',r'路演|商业计划|可研|可行性|方案|BP\b'))
REFERENCE = {'结构参考','受理索引','行业对标','设备台账'}
def classify(file):
    if file['kind'] in ('tech','market'):
        return '技术报告' if file['kind']=='tech' else '市场报告'
    return next((k for k,r in TYPES if re.search(r,file['name'],re.I)),'项目材料')


def short(s,n=120):
    text=re.sub(r'\s+',' ',str(s or '')).strip()
    return text[:n]+('…' if len(text)>n else '')


def document_set(files, pages):
    by_id = {x['id']:classify(x) for x in files}
    counts = defaultdict(int)
    for page in pages:
        counts[page['id']]+=int(bool(page.get('text','').strip()))
    groups = [dict(id=k,category=v,pages=counts[k],reference=v in REFERENCE) for k,v in by_id.items()]
    primary=[p for p in pages if by_id.get(p['id']) not in REFERENCE|{'跟进台账','阶段报告','技术报告','市场报告'}]
    return groups,primary


def relationships(p,external):
    """Use explicit statements only. Never resolve an identity by surname alone."""
    rows=[]
    def add(origin,edge,target,detail):
        if not origin or not target or origin==target:return
        if any(r['from']==origin and r['relation']==edge and r['to']==target for r in rows):return
        rows.append({'from':short(origin,100),'relation':short(edge,50),'to':short(target,100),'detail':detail,'ref':''})
    reg=p.get('registration') or {}
    org=p.get('org') or ''
    title=p.get('title') or '申报项目'
    add(org,'申报',title,'入港登记表 · 申报单位')
    add(reg.get('legal'),'法定代表人',org,'入港登记表 · 法定代表人')
    add(reg.get('contact'),'项目联系人',title,'入港登记表 · 联系人')
    for t in p.get('team',[]):
        add(t.get('name'),t.get('role') or '项目成员',title,'团队自述')
    for r in external.get('relationships',[]):
        if all(r.get(k) for k in ('from','relation','to')):rows.append(r)
    return rows


def build(project,files,pages,role,external=None,votes=()):
    groups,primary=document_set(files,pages)
    p=project
    reg=p.get('registration',{})
    evidence=external or {}
    calc=rubric.evaluate(p,primary,dict(gates=evidence.get('gates',{}),reviews=list(votes)))
    events=stage_report.build(p,[x for x in pages if not any(t['reference'] and t['id']==x['id'] for t in groups)])
    rows=events.get('rows',[])
    def find(label):
        return next((short(r['value']) for r in rows if re.search(label,r['label']) and r.get('value') and r.get('id')),'')
    def has(category):
        return any(g['category']==category and g['pages'] for g in groups)
    m=p.get('milestones') or {}
    goal=short(reg.get('goal') or find('验收指标|验证目标|目标值'))
    funding=short(reg.get('funding') or find('经费|资金|预算'))
    domain=short(p.get('field') or reg.get('scene') or p.get('title'),55)
    market=short(p.get('marketPlan') or reg.get('scene') or find('市场|客户'))
    need=short(p.get('need') or find('诉求|支持|需求'))
    base=short(p.get('summary') or find('项目简介|前期'))
    received={x['kind'] for x in files}
    steps=[
        [(g['label'],g['value'] is True) for g in calc['gates']],
        [('技术与市场评估',bool(base and market)),('专家复核',bool(p.get('grade'))),
         ('资金安排',bool(funding)),('团队分工',bool(p.get('team') or reg.get('division')))],
        [('验证目标',bool(goal)),('设备与支持需求',bool(need)),('计划节点',bool(m.get('total') or events.get('milestones'))),
         ('责任人与期限',bool((p.get('manager') and p.get('due')) or (m.get('owner') and m.get('due'))))],
        [('实测原始数据',has('技术实测') or bool(find('实测|检测结果|完成值'))),
         ('进度跟踪',bool(m.get('done') or find('进展|完成情况'))),('阶段报告',bool(rows and (has('阶段报告') or any(r.get('kind')=='metric' for r in rows)))),
         ('技术报告交付',p.get('tech')=='done' and 'tech' in received),('市场报告交付',p.get('market')=='done' and 'market' in received)],
        [('技术报告交付',p.get('tech')=='done' and 'tech' in received),('市场报告交付',p.get('market')=='done' and 'market' in received),
         ('验收结论',bool(find('验收结论') or p.get('status')=='completed')),('转化去向',bool(find('转化去向|转化路径|转化建议') or has('客户验证')))]
    ]
    flow=[]
    for index,items in enumerate(steps,1):
        present=[k for k,v in items if v]
        missing=[k for k,v in items if not v]
        flow.append(dict(name=STAGES[index-1],stage=index,ready=present,missing=missing,
                         percent=round(100*len(present)/len(items)) if items else None))
    stage=p.get('stage') or 1
    focus=flow[stage-1]
    pending=[g for g in calc['gates'] if g['value'] is None]
    blocked=[g for g in calc['gates'] if g['value'] is False]
    unknown=[i['label'] for i in calc['items'] if i['raw'] is None]
    estimate=calc['estimate']
    def result():
        if calc['grade']=='不适用':return '受理范围待复核'
        if calc['score'] is not None:return '合评 '+str(calc['score'])+' 分 · '+calc['grade']
        if blocked:return '资格不符，建议复核 '+blocked[0]['label']
        if estimate['score'] is not None:return '试算 '+str(estimate['score'])+' 分 · '+estimate['grade']+' 档'
        if estimate['range']:return '已评 '+str(estimate['coverage'])+' / '+str(estimate['total'])+' 项 · 小计 '+str(estimate['subtotal'])+' 分'
        return '暂缺可评分依据'
    directions=[
        calc['next'], '核对技术路线与客户需求，确认立项边界。','确认验收指标、设备排期和负责人。',
        '按最新一批实测结果核对偏差与下一节点。','核对两份报告、验收结论与转化去向。']
    next_step=('核实'+blocked[0]['label'] if stage==1 and blocked else
               '补齐'+'、'.join(focus['missing'][:2]) if focus['missing'] else directions[stage-1])
    if p['status'] in ('completed','stopped','returned'):
        next_step={'completed':'查看验收归档','stopped':'查看终止记录','returned':'等候团队补件'}[p['status']]
    need_list=[x['label']+'（'+short(x['reason'],75)+'）' for x in pending+blocked] if stage==1 else focus['missing']
    body='请补充'+'、'.join(need_list or unknown)+'，并标明附件及页码。' if need_list or unknown else '请提供最近一批试验的原始记录，并标明日期与样品编号。'
    technical=('基于'+base+'。' if base else '')+('目标为'+goal+'。' if goal else '请确认样品、测试条件与目标值。')+('重点核对'+need+'。' if need else '')
    finance=('资金安排为'+funding+'。' if funding else '资金规模和到位凭证尚待核对。')+('应用与客户线索为'+market+'。' if market else '尚缺客户验证依据。')+'建议对照订单、回款和量产成本核实现金需求。'
    risks=list(dict.fromkeys([*evidence.get('risks',[]),*events.get('risks',[]),*calc['risks']]))
    opinion='。'.join([domain+' · '+focus['name'],result(),next_step])+'。'
    note=finance if role=='投资' else technical if role=='技术' else '应用场景为'+market+'。核实试用批次及客户反馈。' if role=='产业' and market else technical+finance
    memo=opinion+'\n'+note+('\n待核对　'+'；'.join(risks[:3]) if risks else '')
    grade=calc['grade'] if calc['grade'] in ('A','B','C') else estimate['grade'] if calc['eligibility']=='有依据' and estimate['grade'] in ('A','B','C') else 'service'
    if not primary and not (base or goal or funding):body='请上传项目原件，注明目标指标、验收方法及试验条件。'
    return dict(rubric=calc,external=evidence,relationships=relationships(project,evidence),progress=events,flow=flow,groups=groups,summary=result(),action=next_step,
                risks=risks,drafts=dict(review=memo[:3700],note=(note+'\n'+opinion)[:3700],request=body[:3700],grade=grade,
                finance=(domain+' · '+finance)[:3600],next=next_step,advance=directions[min(stage,4)],
                technical=technical,stage=events.get('summary','')))
