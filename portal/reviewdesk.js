/* Non-blocking project review and a single, independently scrollable source reader. */
'use strict';
window.ReviewDesk=(()=>{
 const labels=['投决摘要','技术与竞对','市场与经济性','主体与专利','学术与验证','取证进度'];
 const compact=n=>n==null?'—':Number(n).toLocaleString('zh-CN',{maximumFractionDigits:1});
 const chip=(s,css='')=>'<span class="rv-state '+css+'">'+h(s)+'</span>';
 const money=n=>n==null?'待核':n>=1e8?(n/1e8).toFixed(2)+' 亿':compact(n/10000)+' 万';
 const action=(code,text,extra='')=>'<button type="button" data-rv="'+code+'" '+extra+'>'+text+'</button>';
 const wrapTable=(heads,body)=>'<div class="rv-scroll"><table><thead><tr>'+heads.map(a=>'<th>'+a+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody></table></div>';
 const cell=s=>'<td>'+s+'</td>';
 const tr=(...fields)=>'<tr>'+fields.map(cell).join('')+'</tr>';
 const fileUrl=s=>{try{const u=new URL(s);return /^https?:$/.test(u.protocol)&&!u.username&&!u.password?h(u.href):''}catch{return ''}};
 const secure=(s,title)=>fileUrl(s)?'<a target="_blank" rel="noopener noreferrer" href="'+fileUrl(s)+'">'+h(title)+' ↗</a>':'';
 const textHead=s=>'<h3>'+h(s)+'</h3>';
 const blank=s=>'<p class="rv-empty">'+h(s)+'</p>';
 async function parts(path,project,other={}){
   const list=[];
   for(let i=0;i<34;i++){
     const b=await api('projects/'+path,{id:project.id,version:project.version,...other,part:i},true);
     if(p!==project||$('#new'))throw Error('项目已变化，请重新查看');
     list.push(b);
     if(b.size<2000000||other.size&&list.reduce((n,q)=>n+q.size,0)>=other.size)return new Blob(list);
   }
   throw Error('文件过大，请从原网站获取')
 }
 function download(blob,name){
   const a=document.createElement('a'),url=URL.createObjectURL(blob);
   a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),45000)
 }
 async function pdf(project){
   const blob=await parts('deepreport',project)
   if(await blob.slice(0,5).text()!=='%PDF-')throw Error('没有获得有效报告');
   download(new Blob([blob],{type:'application/pdf'}),'Moyan-V3.1-'+project.id.slice(0,7)+'.pdf')
 }
 let targetPanel=null;
 function focus(project,index){targetPanel={project,index}}
 function mount(host,x){
   const project=p,r=x.rubric,first=files.find(f=>f.kind==='bp'),refs=[],docs=new Map();
   let state={phase:'loading'},panel=0,selected=null,seq=0,poll=0,clockTick=0,receivedAt=0;
   if(targetPanel?.project===p&&[3,4,5].includes(targetPanel.index))panel=targetPanel.index;
   targetPanel=null;
   const alive=()=>host.isConnected&&p===project&&!!host.querySelector('.rv-layout')&&!$('#new');
   const known=r.items.filter(z=>z.raw!=null).length;
   const status=()=>r.score!=null?'合评 '+compact(r.score)+' 分 · '+r.grade:r.eligibility==='不通过'?'准入待复核':r.items.length?'已定位 '+known+'/'+r.items.length+' 维 · '+(known===r.items.length?'待合评':'待补证'):'待确认轨道';
   const query=(s)=>host.querySelector(s);
   const record=(a,text)=>{
     if(!a)return h(text||'—');
     let id=a.id||a.source, page=a.page||1;
     if(!id)return h(text||a.label||'—');
     const b=String(id).match(/^BP(\d+)$/);
     if(b){id=first?.id;page=Number(b[1])}
     if(String(id).startsWith('form:'))return action('claim',h(text||a.name||'申报栏'),'data-i="'+(refs.push({...a,id})-1)+'"');
     if(String(id).startsWith('case:'))return button('evidence',h(text||a.name||'查底档'),'link','data-id="'+h(id)+'"');
     return action('ref',h(text||a.name||'查看依据')+' ↗','data-i="'+(refs.push({...a,id,page,quote:a.quote||(typeof a.claim==='string'?a.claim:'')})-1)+'"')
   };
   const gates=()=>r.gates.map((g,i)=>'<button type="button" data-rv="gate" data-i="'+i+'" class="'+(g.value===true?'good':g.value===false?'bad':'wait')+'" title="'+h(g.label+' · '+g.reason)+'" aria-label="'+h(g.label)+'">'+(g.value===true?'✓':g.value===false?'×':'·')+'</button>').join('');
   const busy=()=>['queued','running'].includes(state.phase);
   const progress=()=>busy()?'深研 '+(state.notice?.pct||0)+'%':state.phase==='ready'?'取证 '+state.items.length+' 份':state.phase==='loading'?'读取中':state.phase==='partial'?'来源 '+state.items.length+' 份':state.phase==='failed'?'未完成':'检索范围';
   const proof=()=>state.verification||x.verification||{total:0,verified:0,contradicted:0,pending:0,rows:[]};
   const metric=()=>proof().rate==null?'待核':compact(proof().rate)+'%';
   const hasReview=()=>state.synthesis?.sections?.length===7;
   const reviewLink=()=>hasReview()?'<div class="rv-insight">'+action('panel','查看 7 项交叉质询 →','data-i="6"')+'<small>逐项核对原页与行业资料 · 等待人工复核</small></div>':'';
   function judgments(){
     if(!hasReview())return blank('本版尚未生成完整质询。');
     return textHead(state.synthesis.archivedAt?'交叉质询 · 同版归档复用':'交叉质询')+'<p class="rv-sub">根据申报原页和公开资料自动起草。请核对工况、算式和权属。模型建议不替代三方合评与正式分级。</p>'+
       state.synthesis.sections.map((row,i)=>{
         const citations=row.sources.map(id=>{
           const b=id.match(/^BP(\d+)$/);
           if(b)return record({id},'BP 第 '+b[1]+' 页');
           const index=state.items.findIndex(x=>x.id===id);
           const item=state.items[index];
           if(!item)return '原件待核';
           const match=(i===1?state.analysis?.competitors||[]:i===2?state.analysis?.economics||[]:[]).find(c=>c.source===id);
           const pg=match?.page||item.page||1;
           return record({id,page:pg},'E'+String(index+1).padStart(2,'0')+' '+(item.source||item.kind));
         }).join('');
         return '<section class="rv-opinion"><h4><span>0'+(i+1)+'</span>'+h(row.title)+'</h4>'+(row.checks?.length?'<aside class="rv-check">核对提示　'+h(row.checks.join(''))+'</aside>':'')+'<p>'+h(row.text)+'</p><div>'+citations+'</div></section>'
       }).join('')
   }
   function header(){
     const check=state.analysis?.publicCase;
     query('.rv-status').innerHTML='<div><b>'+h((r.track?r.track+' 轨'+(r.trackInferred?' · 建议':''):'待定轨')+'　V3.1')+'</b><small>'+h(status())+'</small></div><div class="rv-gates">'+gates()+'</div>'+
       '<div><small>'+(check?'公开案例相符':'申报印证 / 主张')+'</small><strong>'+(check?check.matched:proof().verified)+' / '+(check?check.total:proof().total)+'</strong></div>'+
       action('progress',h(progress())+(state.items?.length?'<small>打开原件目录</small>':''),'class="rv-progress"')+action('export',ico('download')+' PDF','class="rv-export" aria-label="导出审计 PDF"')+
       action('pane','证据','class="rv-switch" title="显示或收起证据"')
   }
   function marketMini(a){
     const data=(a.markets||[]).filter(m=>m.sam!=null);
     const first=a.calculations?.[0],count=a.competitors?.length||0;
     if(first)return '<div class="rv-prepare rv-result"><small>原页复算 · '+h(first.label)+'</small><strong>'+record(first,first.value)+'</strong><p>'+h(first.detail)+'</p>'+action('panel','查看 '+a.calculations.length+' 项复算与 '+count+' 组对照 →','data-i="1"')+'</div>';
     if(!data.length&&count)return '<div class="rv-prepare rv-result"><small>同行对照 · '+h(a.sector)+'</small><strong>'+count+' 组</strong><p>'+h(a.competitors[0].model)+' · '+h(a.competitors[0].metric)+'</p>'+action('panel','核对工况与原件 →','data-i="1"')+'</div>';
     if(!data.length)return '<div class="rv-prepare"><b>先核对申报依据，再查同业原件</b><p>检索竞品工况、专利、公告与论文，分别复算市场规模。</p>'+action('progress','查看取证记录 →')+'</div>';
     const max=Math.max(1,...data.map(m=>m.sam||0));
     return '<div class="rv-market"><small>可服务市场 · 元 / 年</small>'+data.map(m=>
       '<div><span>'+h(m.label)+'</span><progress max="'+max+'" value="'+(m.sam||0)+'"></progress><b>'+money(m.sam)+'</b></div>').join('')+
       action('market','对照假设与公式 →')+'</div>'
   }
   const origin=m=>({catalog:'已验行业基准库',live:'本轮公网检索',application:'按申报推算',missing:'缺少基准'})[m.basis]||'来源待核';
   const itemOrigin=m=>m.provenance==='public_archive'?'已归档公开检索':m.provenance==='local_registry'?'企查查 735 · 本机回执':m.provenance==='verified_catalog'?'已验行业基准库':'本轮公网检索';
   function provenance(){
     if(!state.items)return '';
     const archived=state.items.filter(t=>t.provenance==='public_archive').length;
     const local=state.items.filter(t=>t.provenance==='verified_catalog').length;
     const receipts=state.items.filter(t=>t.provenance==='local_registry').length;
     return '<p class="rv-origin">本轮公网检索 '+(state.items.length-local-receipts-archived)+' 份'+(archived?'　·　归档检索 '+archived+' 份':'')+'　·　已验行业基准库 '+local+' 份'+(receipts?'　·　本机登记回执 '+receipts+' 份':'')+'<small>基准库复用已校验的公开原件。各赛道收录不同，归档不代表项目主张已证实。</small></p>'
   }
   function caseBlock(test){
     if(!test)return '';
     const link=r=>record(r,r.label+' p.'+r.page+' · '+r.number);
     return '<section class="rv-public"><h3>星源材质 · 公开案例复盘 <strong>'+test.matched+' / '+test.total+' 项相符</strong></h3>'+
       '<p>2025 年公开披露，单独核对。不可替代模拟团队的实测、客户或专利。</p>'+
       test.rows.map(row=>'<details><summary><span>'+h(row.claim)+'</span><b>'+h(row.state)+'</b></summary>'+
       '<div>'+record(row,'申报原页')+row.proof.map(link).join('')+'</div><p>'+h(row.detail)+'</p></details>').join('')+'</section>'
   }
   function top(a){
     const todo={readiness:'追溯申报时点',ip:'补权属依据',subsidy:'核对资助',authenticity:'补承诺书',intent:'确认转化意愿',sample:'补样件记录',entity:'核对主体',capital:'核对投入'};
     const flags=[...new Set([...r.gates.filter(g=>g.value===false).map(g=>g.label+' · '+g.reason),...(a.flags||[]),...x.risks])].slice(0,3);
     const pts=r.items.map(z=>({...z,tag:({innovation:'创新',feasibility:'可行性',market:'市场',team:'团队',need:'必要性',maturity:'成熟度',engineering:'工程化',customers:'客户',economics:'经济性',organization:'组织',compliance:'合规'})[z.key],max:10}));
     const total=Exhibits.scoreband(r);
     const weights=pts.length?'<div class="ex-index rv-dims"><div><span>评估维度</span><span>单项 / 10</span><span>加权 / 满分</span></div>'+
       pts.map((q,i)=>action('dimension','<span>'+h(q.label)+'</span><span>'+h(q.raw==null?'待补':Exhibits.n(q.raw))+'</span><span>'+h(Exhibits.n(q.points))+' / '+q.weight+'</span>','data-i="'+i+'"')).join('')+'</div>':'';
     const brief=(a.projectResources||[]).filter(z=>['计划交付','资金缺口','计划周期'].includes(z.label)).slice(0,2);
     const reference=a.comparables?.[0];
     if(reference)brief.push(reference);
     return (a.archiveAt?'<p class="rv-origin">本次重新解析与复算　·　公开检索归档于 '+h(new Date(a.archiveAt*1000).toLocaleString('zh-CN',{hour12:false}))+(state.synthesis?.archivedAt?'　·　沿用同版七项质询':'')+'</p>':'')+total+'<div class="rv-hero"><div>'+(pts.length?Exhibits.svg(pts):blank(r.reason))+'<small>'+Exhibits.scoringLegend+'</small></div>'+weights+'</div>'+
       caseBlock(a.publicCase)+
       '<div class="rv-heading"><h2>'+h(r.gates.some(g=>g.value===false)||!a.nextCheck?x.action:a.nextCheck)+'</h2></div>'+
       '<div class="rv-economic">'+marketMini(a)+(brief.length?action('panel','<b>市场与经济性</b>'+brief.map(z=>'<span>'+h(z.label)+' <strong>'+h(z.value)+'</strong></span>').join(''),'data-i="2"'):'')+'</div>'+
       reviewLink()+'<div class="rv-statline">'+(state.items?.length?action('panel','原始资料 '+state.items.length,'data-i="5"'):'')+(a.competitors?.length?action('panel','同行对照 '+a.competitors.length,'data-i="1"'):'')+(a.marketEvidence?.length?action('panel','行业与经营依据 '+a.marketEvidence.length,'data-i="2"'):'')+chip('反证 '+proof().contradicted,proof().contradicted?'bad':'')+'<small>行业参照仅供比较，项目实测须独立验证</small></div>'+
       '<div class="rv-findings">'+(flags.length?flags.map(s=>'<p>'+h(s)+'</p>').join(''):'<p>尚未发现直接反证，需继续核对原件。</p>')+'</div>'+
       '<details class="rv-entry"'+(r.gates.some(g=>g.value===false)?' open':'')+'><summary>准入核查 · '+r.gates.filter(g=>g.value===true).length+' / '+r.gates.length+' 项有依据</summary><div class="rv-thresholds">'+r.gates.map((g,i)=>action('gate',h(g.label)+chip(g.value===true?'有依据':g.value===false?'不符合':todo[g.key]||'查看缺项',g.value===true?'good':g.value===false?'bad':''),'data-i="'+i+'"')).join('')+'</div></details>'+
       '<details class="rv-entry rv-basis"><summary>分轨依据与补证要求</summary>'+pts.map((d,i)=>'<section tabindex="-1" data-basis="'+i+'"><b>'+h(d.label)+'</b><p>'+h(d.reason)+'</p>'+(d.evidence||[]).slice(0,3).map(e=>record(e,e.name||'查看原件')).join(' ')+
       (d.points==null?'<small>待补线索　'+h((d.profile||[]).filter(item=>!item.source).map(item=>item.label).join('、')||'请复核评审条件')+'</small>':'')+'</section>').join('')+'</details>'+
       (proof().rows.length?textHead('申报团队自述 · 独立印证 '+proof().verified+' / '+proof().total)+wrapTable(['核对项','材料与原件','状态'],proof().rows.map(row=>tr(h(row.label),record(row,row.claim.slice(0,90)),h(row.state))).join('')):'')
   }
   function matrix(a){
     const comp=a.competitors||[],claim=comp.find(m=>m.claim?.source)?.claim;
     return tableRows('原页复算 · 申报与交付材料',a.calculations)+textHead('技术与竞品对照')+(claim?'<p>申报工况　'+record(claim,'核对第 '+claim.page+' 页')+'</p><p>'+h(claim.value)+'</p>':'')+(comp.length?wrapTable(['对象与原件','工况与方法','性能及价格','可比性'],comp.map(m=>tr(record(m,m.model||m.name)+'<small>'+h(m.name)+'<br>'+h(origin(m))+'</small>',h(m.conditions)+'<small>'+h(m.method)+'</small>',h(m.metric)+'<small>'+record(m.priceRef,m.price)+'</small>',chip(m.comparable?'可比':'参考',m.comparable?'good':'')+'<small>'+h(m.verdict)+'</small>')).join('')):noData())+
       tableRows('复测条件',a.protocol)
   }
   const tableRows=(name,rows)=>rows?.length?textHead(name)+wrapTable(['核对项','数据','口径'],rows.map(z=>tr(h(z.label),record(z,z.value),h(z.detail))).join('')):'';
   function markets(a){
     const rows=(a.markets||[]).filter(m=>[m.tam,m.sam,m.som].some(v=>v!=null));
     const actual=(a.economics||[]).filter(z=>z.value!=null&&z.value!=='待核');
     const comparables=a.comparables||[],resources=a.projectResources||[];
     const detail=(title,lines)=>!lines.length?'':textHead(title)+'<div class="rv-ledger">'+lines.map(z=>'<div><div><b>'+h(z.label)+'</b>'+record(z,z.value)+'</div><p>'+h(z.detail)+(z.also||[]).map(w=>' '+record(w,'另一依据 · 第 '+w.page+' 页')).join('')+'</p></div>').join('')+'</div>';
     return detail('验证周期与资金 · 按申报原件复算',resources)+
       detail('公开市场参照 · 不计入项目得分',comparables)+
       tableRows('项目经济测算',(a.calculations||[]).filter(z=>z.value.endsWith(' 元')))+textHead('项目市场规模 · 元 / 年')+(rows.length?
       wrapTable(['依据','TAM','SAM','SOM'],rows.map(m=>tr(record(m,m.key+'  '+m.label)+'<small>'+h(origin(m))+'</small>',money(m.tam),money(m.sam),money(m.som))).join(''))+
       rows.map(m=>'<section class="rv-method"><h4>'+h(m.label)+'</h4><p>'+h(m.formula)+'</p><small>'+h(m.assumptions)+'</small><div>'+m.steps.map(k=>record(k,k.label+' '+k.value)).join(' · ')+'</div></section>').join(''):blank(a.marketGap||'需要同一地区和年份的目标用量、服务比例与成交单价。暂不作总量外推。'))+
       tableRows('单位经济性',actual)+tableRows('压力情景',a.sensitivity)+tableRows('同行公开披露 · 不等同于市场总量',a.marketEvidence)
   }
   function company(){
     const c=state.company||{},ips=(state.items||[]).filter(d=>d.kind==='patent')
     const peer=c.peer,share=owners=>owners?.length?wrapTable(['登记企业股东','持股比例'],owners.map(z=>tr(record(z,z.name),h(z.share))).join('')):'';
     const related=peer?textHead('同行参照 · 与申报主体分列')+'<p><b>'+h(peer.name)+'</b></p><p>'+record(peer,'年报第 '+peer.page+' 页')+'　'+h(peer.code)+'</p>'+
       (peer.verified?tableRows('企查查 735 · 同行登记回执',peer.rows)+share(peer.owners):'<p class="rv-sub">依据同行公开年报。尚无该企业的接口回执。</p>'):'';
     return textHead('申报主体与权益')+'<p><b>'+h(p.org||'未提供企业名称')+'</b></p>'+blank(c.status||'正在检查登记依据')+
       action('reload','重新读取本机回执')+'<small> 不发起外部查询</small>'+
       tableRows('主体档案',c.rows)+(c.owners?.length?wrapTable(['出资方','持股'],c.owners.map(z=>tr(record(z,z.name),h(z.share))).join('')):'')+
       button('tab','导入公示文件 → 智能资料库','link','data-key="archive"')+related+
       (!peer&&state.analysis?.marketEvidence?.length?action('panel','查看同行公开披露 →','data-i="2"'):'')+
       textHead('专利权利与实施风险')+(ips.length?wrapTable(['公开号','登记线索','独立权利要求','提示'],ips.map(z=>tr(record({id:z.id},z.patent||z.title)+(z.citedPatent?'<small>申报原文提及</small>':''),h(z.owner||z.applicant||'未知')+'<small>'+h(z.status||'待核')+'</small>',h((z.claim||'未取得权利要求').slice(0,115)),h(z.holderCheck||'同类文献，不推断权属'))).join('')):noData())
   }
   function academic(a){
     const list=(state.items||[]).filter(z=>['paper','grant'].includes(z.kind));
     const check=a.publicReview;
     const byline=check?.people?.length?wrapTable(['团队成员','机构线索','署名与履历'],check.people.map(x=>tr(h(x.name),h(x.orgs.join('、')||'材料未列明机构'),x.links.length?x.links.map(z=>record(z,z.label)).join(' ')+'<small>姓名与机构吻合，身份未独立确认</small>':'未找到可归属的公开记录')).join('')):blank('未提取到可定位的团队成员，以下资料只作行业参照。');
     return textHead('公开履历与成果归属')+byline+textHead('论文与课题')+(list.length?wrapTable(['原件','作者或机构','核验'],list.map(d=>tr(record({id:d.id},d.title),h(d.authors||d.journal||d.source),h(d.authorOrgMatch?'姓名和机构匹配，待确认':'同领域线索')+'<small>'+h(d.retractionNotice?'存在撤稿提示，请查原刊':'不能据此判定重复资助')+'</small>')).join('')):noData())+
       tableRows('送样验证',a.protocol)+(a.questions?.length?textHead('面谈追问')+'<ol>'+a.questions.map(z=>'<li>'+h(z.text||z.question||z)+'</li>').join('')+'</ol>':'')
   }
   function noData(){
     return '<div class="rv-empty">本版还没有可对照的原件。'+action('progress',busy()?'查看采集进度 →':'查看取证记录 →')+'</div>'
   }
   function telemetry(){
     const n=state.notice||{},counts=n.counts||{},groups=n.bygroup||{},recent=n.recent||[];
     const live=busy(),done=state.phase==='ready'||state.phase==='partial',halted=!live&&!done;
     const clamp=x=>Math.min(100,Math.max(0,Math.trunc(Number(x)||0)));
     const pc=clamp(n.pct),round=Number(n.round||0),hit=k=>Number(counts[k]||0),pad=i=>String(i).padStart(2,'0');
     const summary=proof(), rows=[];
     function lane(key,name,metric,desc,missing=false){
       const t=groups[key],files=key==='pages',audit=key==='audit';
       const closed=done||(files&&n.pages>0)||(!audit&&!files&&round===3);
       const total=files?Number(n.pages||0):audit?3:t?.total||0;
       const count=files?total:audit?n.auditSteps||0:t?.done||0;
       const val=closed?100:total?clamp(100*count/total):0;
       const skipped=closed&&missing;
       const sealed=closed&&!skipped;
       const working=!closed&&!halted&&val<100&&(audit?round===3:total>0);
       const status=skipped?(audit?'待补审':'未取得'):sealed?'已完成 ✓':halted?'已中断':val===100?'本批已查':working?'扫描中':'待处理';
       const color=skipped||halted&&!closed?'check':sealed?'ok':working?'active':'idle';
       const value=skipped&&!audit?'—':val+'%';
       rows.push('<section class="rv-sensor" data-state="'+color+'" data-key="'+key+'"><div><span>'+pad(rows.length+1)+'</span><b>'+name+'</b></div>'+
         '<div class="rv-meter"><span>'+status+'</span><strong>'+value+'</strong></div>'+
         '<div class="rv-band" role="progressbar" aria-label="'+name+'" aria-valuetext="'+status+' '+value+'" aria-valuemin="0" aria-valuemax="100"'+(skipped&&!audit?'':' aria-valuenow="'+val+'"')+'><i style="transform:scaleX('+(skipped&&!audit?0:val/100)+')"></i></div>'+
         '<div class="rv-meta">'+h(metric)+'</div><small>'+h(desc||'')+'</small></section>');
     }
     const total=Number(n.claims??summary.total),checks=Number(n.patentChecks??hit('patent'));
     lane('pages','原件与图表解构',(n.pages||0)+' 页 · '+total+' 项主张','图表与印章需人工确认');
     lane('tech','赛道与竞品规格',(hit('web')+hit('benchmark'))+' 份网页及基准 · '+(n.competitors||0)+' 条对照',hit('paper')+' 份题录 · '+hit('open')+' 份全文');
     lane('market','市场三口径与财报',hit('filing')+' 份披露 · '+(n.formulas||0)+' 个公式项','巨潮资讯与同行基准');
     lane('patent','专利权属与 FTO',checks+' 个公开号 · '+(n.patentGaps||0)+' 份缺项','核对署名与权利要求',!checks);
     lane('company','主体工商与招采',(n.registryMatches||0)+' 条主体线索 · '+hit('registry')+' 份工商摘录',n.organizations||state.company?.status||'尚无授权登记结果',!groups.company?.total&&!hit('registry')&&!n.registryMatches);
     lane('audit','交叉质询与底稿',(n.verified??summary.verified)+' 项支持 · '+(n.pending??summary.pending)+' 项待核 · '+(n.flags||0)+' 项预警',hasReview()?'七项质询待人工复核':done?'未取得完整质询':round===3?'核对外证与申报主张':'等待归档完成',!hasReview());
     const ticks=Array.from({length:120},(_,i)=>'<path transform="rotate('+(3*i)+' 90 90)" d="M90 5v'+(i%10?i%5?3:5:8)+'" stroke="'+(i%10?'#a4b5cc':'#3d587d')+'"/>').join('');
     const dial='<svg viewBox="0 0 180 180" role="img" aria-label="取证进度 '+pc+'%">'+ticks+
       '<g fill="none"><circle cx="90" cy="90" r="72" stroke="#dae3ef" stroke-width="5"/>'+
       '<circle class="rv-dial" cx="90" cy="90" r="72" stroke="'+(done?'#087a6e':'#1657b3')+'" stroke-width="5" transform="rotate(-90 90 90)" pathLength="100" stroke-dasharray="'+pc+' 100"/>'+
       '<circle cx="90" cy="90" r="61" pathLength="60" stroke="#829fbe" stroke-width="3" stroke-dasharray=".15 .85"/>'+
       (live?'<g class="rv-ray" stroke="#2a6ab9"><path d="M90 20V40M90 29A61 61 0 0 0 49 45" stroke-width="1.5"/><circle cx="90" cy="29" r="2" fill="#2a6ab9"/></g>':'')+'</g>'+
       '<text class="rv-num" x="90" y="92" text-anchor="middle" fill="#102a4b" font-size="33" font-weight="620">'+pc+'%</text><text class="rv-time" x="90" y="118" text-anchor="middle" fill="#405776" font-size="15">'+clockLabel(n.elapsed||0)+'</text></svg>';
     const title=done?(hasReview()?'七项质询待复核':'取证结束 · 核对原件'):halted?'深研中断':['任务已排队','赛道发现','靶向追抓','交叉算账'][round];
     const wait=live?'可离开本页，点进度胶囊随时回来。':'归档只代表取得资料。请核对原件与申报主张。';
     return '<div class="rv-radar"><div class="rv-track"><div>'+dial+'</div><div class="rv-round"><small>'+(round?'ROUND '+pad(round)+'　/　03':'等待调度')+'</small><h2>'+title+'</h2><p>'+h(n.message||'等待后台响应')+'</p><div class="rv-totals"><b>'+(n.captured||0)+'</b> 份归档　<b>'+(n.flags||0)+'</b> 项预警</div><small>'+wait+'</small></div></div>'+
       '<div class="rv-lanes">'+rows.join('')+'</div><div class="rv-tape"><b>最近归档</b><small>原件指纹 · SHA-256</small></div><div class="rv-log">'+
       (recent.length?recent.map(z=>'<div data-sha="'+h(z.sha256)+'"><time>'+h(String(z.at).slice(11,19))+' UTC</time><b>'+h(z.source)+'</b><span title="'+h(z.title)+'">'+h(z.title)+'</span><code>'+h(String(z.sha256).slice(0,8))+'</code></div>').join(''):'<small>等待第一份原件落盘</small>')+'</div></div>'
   }
   function clockLabel(t){
     return [Math.floor(t/60),Math.floor(t%60)].map(i=>String(i).padStart(2,'0')).join(':')
   }
   function tickTime(){
     clearTimeout(clockTick);
     if(!alive()||!busy()||panel!==5)return;
     const el=query('.rv-time');
     if(!el)return;
     el.textContent=clockLabel((state.notice?.elapsed||0)+Math.floor((performance.now()-receivedAt)/1000));
     clockTick=setTimeout(tickTime,1000)
   }
   function instrumentUpdate(){
     const fresh=document.createElement('div');
     fresh.innerHTML=telemetry();
     for(const sel of ['.rv-round','.rv-num','.rv-log']){
       const target=query(sel),update=fresh.querySelector(sel);
       if(target.innerHTML===update.innerHTML)continue;
       const changed=sel==='.rv-log'&&target.firstElementChild?.dataset.sha!==update.firstElementChild?.dataset.sha;
       target.replaceWith(update);
       if(changed)update.firstElementChild?.classList.add('rv-new')
     }
     for(const sel of ['.rv-track svg','.rv-dial']){
       const attr=sel.endsWith('svg')?'aria-label':'stroke-dasharray';
       query(sel).setAttribute(attr,fresh.querySelector(sel).getAttribute(attr))
     }
     fresh.querySelectorAll('.rv-sensor').forEach(el=>{
       const old=query('[data-key="'+el.dataset.key+'"].rv-sensor');
       old.dataset.state=el.dataset.state;
       const band=old.querySelector('.rv-band'),updated=el.querySelector('.rv-band');
       band.setAttribute('aria-valuetext',updated.getAttribute('aria-valuetext'));
       band.setAttribute('aria-valuenow',updated.getAttribute('aria-valuenow'));
       band.firstElementChild.style.transform=updated.firstElementChild.style.transform;
       for(const sel of ['.rv-meter','.rv-meta','small']){
         const before=old.querySelector(sel),after=el.querySelector(sel);
         if(before.textContent===after.textContent)continue;
         before.replaceWith(after);
         if(sel==='.rv-meta')after.classList.add('rv-new')
       }
     });
     tickTime()
   }
   function monitor(){
     const plan=state.plan||{},items=state.items||[];
     const scope=[plan.zh||plan.main,plan.en].filter(Boolean);
     const retry=state.online&&!closed()&&state.phase==='failed'&&p.status!=='returned';
     return '<div class="rv-monitor">'+
       ((busy()||state.items||state.phase==='failed')?telemetry():'')+
       (state.mail?'<p>'+h(state.mail)+' '+action('mail','预览通知邮件')+'</p>':'')+
       provenance()+textHead('公开资料 · 自动检索')+
       '<div class="rv-scope"><span>'+h(scope.join('　/　')||'未提取到明确的技术检索词')+'</span>'+
       '<small>自动检索使用中英文技术词。公开署名、机构及专利号与申报材料在本机比对。同名不作身份确认。</small>'+
       (retry?action('start','重试中断的自动检索'):!state.online?blank('本机未启用公开检索。'):'')+
       (state.online?action('desktop','开启桌面提醒'):'')+'</div>'+
       (state.errors?.length?blank('部分未取得或需复核 · '+state.errors.join('、')):'')+
       (hasReview()?reviewLink():state.synthesis?blank('模型质询 · '+state.synthesis.status):'')+
       (items.length?wrapTable(['外部原件','出处','归档时间 UTC'],items.map(q=>tr(record({id:q.id,page:q.page},q.title)+'<small>'+h((q.excerpt||'').slice(0,145))+'</small>',h(q.source||q.kind)+'<small>'+itemOrigin(q)+(/json/i.test(q.mime||'')?' · 题录或结构化数据':'')+'</small>',h(String(q.at||'').slice(0,16).replace('T',' ')))).join('')):'')+'</div>'
   }
   function body(){
     refs.length=0;
     const renderer=[top,matrix,markets,company,academic,monitor,judgments][panel];
     query('.rv-main').innerHTML=renderer(state.analysis||{})+(state.phase==='partial'?'<small class="rv-report-note">本轮已结束。已复算材料并检索外证，长文质询未完成。</small>':'');
     query('.rv-rail').innerHTML=(hasReview()?[...labels,'交叉质询']:labels).map((s,i)=>action('panel','<small>0'+(i+1)+'</small>'+s,'aria-pressed="'+(panel===i)+'" data-i="'+i+'"')).join('');
     tickTime();
     alignActive()
   }
   function alignActive(){
     if(mobile()){
       const rail=query('.rv-rail'),active=rail?.querySelector('[aria-pressed="true"]');
       if(active)rail.scrollLeft+=active.getBoundingClientRect().left-rail.getBoundingClientRect().left-10
     }
   }
   const mobile=()=>innerWidth<1050;
   function screen(n){
     panel=n;body();
     if(host.getBoundingClientRect().top<0)host.scrollIntoView({block:'start'});
   }
   function pane(){
     query('.rv-layout').classList.remove('rv-hidden');
     if(mobile())query('.rv-side').classList.add('rv-shown')
   }
   function note(title,text,meta=''){
     seq++;selected=null;pane();
     query('.rv-content').innerHTML='<h3>'+h(title)+'</h3><p class="rv-text">'+h(text)+'</p>'+meta;
   }
   async function openSource(ref,full=false,initial=false){
     if(!ref)return;
     if(!initial){pane();query('.rv-side').scrollTop=0}
     const id=ref.id,ordinal=++seq,body=query('.rv-content');
     const f=files.find(z=>z.id===id),x=state.items?.find(z=>z.id===id);
     if(!f&&!x){note('引用待核','本版未找到对应原件。');return}
     selected={...ref,page:Number(ref.page)||1};
     const title=f?.name||x.title;
     const link=x?secure(x.url,x.provenance==='local_registry'?'接口说明':'原网址'):'';
     const local=x?'<small>'+h(itemOrigin(x)+' · '+(x.source||x.kind)+' · '+String(x.at||'').slice(0,19).replace('T',' ')+' UTC')+'</small><code title="'+h(x.sha256)+'">SHA-256 '+h(x.sha256)+'</code>':'';
     const file=()=>f?rawFile(f):parts('deepfile',project,{ref:x.id,job:state.job,size:x.size});
     if(f)body.innerHTML='<h3>'+h(title)+'</h3><div class="opening" role="status"><progress></progress> 正在读取原页</div>';
     const pages=(x?[]:(await indexFile(f)).pages);
     if(!alive()||ordinal!==seq)return;
     const pg=pages.find(z=>z.page===selected.page)||pages[0];
     const quote=ref.quote||x?.claim||x?.excerpt||pg?.text||'';
     body.innerHTML='<h3>'+h(title)+'</h3>'+local+'<div class="rv-tools">'+link+action('dl','取原件 ↓')+'<span data-pager></span></div><div data-pdf></div><p class="rv-text"></p>';
     body.querySelector('[data-rv=dl]').onclick=async e=>{
       const b=e.currentTarget;b.disabled=true;
       try{const blob=await file();if(alive())download(blob,f?.name||'archive-'+x.id+(/pdf/i.test(x.mime)?'.pdf':/json/i.test(x.mime)?'.json':'.txt'))}
       catch(ex){say(ex.message)}finally{b.disabled=false}
     };
     const excerpt=body.querySelector('.rv-text');
     excerpt.textContent=x?quote:pg?.text||'';
     const target=body.querySelector('[data-pdf]');
     const isPdf=f?/\.pdf$/i.test(f.name):/pdf/i.test(x.mime||'')||/\.pdf$/i.test(x.url);
     if(x&&!isPdf){
       target.innerHTML=action('raw','查看归档正文');
       target.querySelector('button').onclick=async()=>{
         try{
           const parsed=await (await file()).slice(0,2500000).text();
           if(ordinal!==seq)return;
           const plain=parsed.replace(/<(script|style|noscript|svg)\b[^>]*>[\s\S]*?<\/\1>/gi,' ').replace(/<[^>]*>/g,' ').replace(/[ \t\r\n]+/g,' ');
           excerpt.textContent=plain.slice(0,75000)
         }catch(ex){say(ex.message)}
       };
       return
     }
     if(!isPdf)return;
     target.innerHTML=blank('正在载入本机原页…');
     if(x&&!full&&x.size>6500000){
       target.innerHTML=action('load','打开原始 PDF · '+compact(x.size/1048576)+' MB');return
     }
     try{
       let pdf=docs.get(id);
       if(!pdf){
         const pdfjs=await import('/pdf.min.mjs');pdfjs.GlobalWorkerOptions.workerSrc='/pdf.worker.min.mjs';
         pdf=await pdfjs.getDocument({data:await (await file()).arrayBuffer(),isEvalSupported:false,maxImageSize:32000000}).promise;
         if(!alive()||ordinal!==seq){pdf.destroy();return}
         if(docs.size>=3){const old=docs.keys().next().value;docs.get(old).destroy();docs.delete(old)}
         docs.set(id,pdf);
       }
       const i=Math.min(pdf.numPages,Math.max(1,selected.page));selected.page=i;
       const page=await pdf.getPage(i),v=page.getViewport({scale:1}),vp=page.getViewport({scale:Math.min(1550/v.width,2160/v.height)});
       const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
       canvas.width=vp.width;canvas.height=vp.height;
       await page.render({canvasContext:ctx,viewport:vp}).promise;
       const content=await page.getTextContent();
       const norm=t=>String(t).replace(/\s|[，,。；;.…：:]/g,'').toLowerCase();
       const needle=norm(ref.quote||'').slice(0,120);
       let offset=0,found=0;
       const all=content.items.map(z=>norm(z.str)).join('');
       const pos=needle.length>=4?all.indexOf(needle):-1;
       for(const z of content.items){
         const t=norm(z.str);const start=offset;offset+=t.length;
         if(!t||pos<0||offset<=pos||start>=pos+needle.length)continue;
         const rect=vp.convertToViewportRectangle([z.transform[4],z.transform[5],z.transform[4]+z.width,z.transform[5]+z.height]);
         ctx.fillStyle='rgba(255,202,46,.37)';ctx.fillRect(rect[0],rect[1]+2,rect[2]-rect[0],rect[3]-rect[1]-4);found++;
       }
       if(!alive()||ordinal!==seq)return;
       body.querySelector('[data-pager]').innerHTML=action('prev','‹','aria-label="上一页" '+(i===1?'disabled':''))+' '+i+' / '+pdf.numPages+' '+action('next','›','aria-label="下一页" '+(i===pdf.numPages?'disabled':''));
       target.replaceChildren(canvas);
       if(ref.quote)excerpt.innerHTML='<b>'+(found?'已标出原文':'原页摘录 · 请逐字确认')+'</b><br>'+h(ref.quote)
     }catch(e){if(ordinal===seq)target.innerHTML=blank('原页预览不可用，可下载核对。')}
   }
   async function update(){
     const data=await api('projects/deepstatus',{id:p.id,version:p.version});
     if(!alive())return;
     const different=state.phase!==data.phase;
     state=data;receivedAt=performance.now();header();
     if(!different&&busy()&&panel===5&&query('.rv-radar'))instrumentUpdate();
     else if(different||panel===5||panel===3)body();
     if(busy()){
       clearTimeout(poll);poll=setTimeout(()=>{if(alive())update().catch(failed)},publicTrial?6500:2500)
     }
   }
   function failed(err){
     if(!alive())return;
     state={phase:'failed'};header();
     query('.rv-main').innerHTML=blank(err.message)+action('reload','重新同步')
   }
   host.innerHTML='<section class="wp-sheet rv-layout"><div class="rv-review"><div class="rv-status"></div><div class="rv-rail"></div><div class="rv-main"></div></div><div class="rv-grip" role="separator" aria-label="调整证据宽度" aria-orientation="vertical" tabindex="0"></div><aside class="rv-side"><div class="rv-cap">证据核对'+action('bp','申报原件')+action('close','收起')+'</div><div class="rv-content"></div></aside></section>';
   const layout=query('.rv-layout'),grip=query('.rv-grip');
   let ratio=60;
   const resize=x=>{ratio=Math.min(71,Math.max(50,x));layout.style.setProperty('--share',ratio+'%');grip.setAttribute('aria-valuenow',Math.round(ratio))};
   grip.onpointerdown=e=>grip.setPointerCapture(e.pointerId);
   grip.onpointermove=e=>{if(grip.hasPointerCapture(e.pointerId))resize((e.clientX-layout.getBoundingClientRect().left)/layout.clientWidth*100)};
   grip.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();resize(ratio+(e.key==='ArrowLeft'?-2:2))}};
   host.onclick=async e=>{
     const b=e.target.closest('button[data-rv]');if(!b)return;
     const op=b.dataset.rv,i=Number(b.dataset.i),a=refs[i];
     try{
       if(op==='panel')screen(i);
       if(op==='market')screen(2);
       if(op==='progress')screen(5);
       if(op==='dimension'){
         query('.rv-basis').open=true;
         const selectedRow=query('[data-basis="'+i+'"]');
         selectedRow.focus({preventScroll:true});
         selectedRow.scrollIntoView({block:'center'})
       }
       if(op==='reload')await update();
       if(op==='pane'){if(mobile())pane();else layout.classList.toggle('rv-hidden')}
       if(op==='close'){query('.rv-side').classList.remove('rv-shown');if(!mobile())layout.classList.add('rv-hidden')}
       if(op==='claim')note(a.name||'申报表',a.quote||a.claim||'见申报表');
       if(op==='gate'){
         const g=r.gates[i],ref=g.evidence.find(e=>e.page>0)||g.evidence[0];
         if(ref&&files.some(f=>f.id===ref.id))await openSource(ref);
         else note(g.label,g.reason+(ref?.quote?'\n'+ref.quote:''),ref?record(ref,'查看核对依据'):'')
       }
       if(op==='ref')await openSource(a);
       if(op==='bp')await openSource(first);
       if(op==='load')await openSource(selected,true);
       if(op==='prev'||op==='next')await openSource({...selected,page:selected.page+(op==='prev'?-1:1),quote:''},true);
       if(op==='export'){b.disabled=true;b.textContent='排版中';try{await pdf(project)}finally{header()}}
       if(op==='desktop')await ResearchInbox.permission();
       if(op==='mail'){
         const z=await api('projects/deepmail',{job:state.job});
         if(alive())note('完成通知 · 邮件原件',z.text)
       }
       if(op==='start'){
         b.disabled=true;
         try{await api('projects/deepstart',{id:project.id,version:project.version,consent:true,retryAutomatic:true});if(alive()){ResearchInbox.refresh();await update()}}finally{b.disabled=false}
       }
     }catch(ex){say(ex.message)}
   };
   header();body();
   if('ResizeObserver' in window){
     const observer=new ResizeObserver(()=>{if(!host.isConnected)observer.disconnect();else alignActive()});
     observer.observe(query('.rv-rail'))
   }
   if(first&&!mobile())openSource(first,false,true).catch(e=>say(e.message));
   else if(first)query('.rv-content').innerHTML=action('bp','查看本版申报原件');
   else query('.rv-content').innerHTML=blank('暂无可读的申报原件');
   update().catch(failed);
 }
 return {mount,pdf,focus};
})();
