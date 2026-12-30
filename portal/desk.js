'use strict'
window.DD=(()=>{
 const safe=(v)=>h(String(v??''))
 const gateLink=(url,title)=>/^https:\/\/[A-Za-z0-9.-]+(?:\/|$)/.test(url)?'<a href="'+safe(url)+'" rel="noopener noreferrer" referrerpolicy="no-referrer" target="_blank">'+safe(title)+' ↗</a>':safe(title)
 const lead=id=>(window.MoyanChannels||[]).find(row=>row.id===id)||{}
 const registry=(business=false)=>{
   const rows=(window.MoyanChannels||[]).filter(x=>business!==['criminal','zhejiang','credit','credithelp','education','degree','eduapply','eduhelp','degreeauth'].includes(x.id))
   return '<details class="dd-catalog"><summary>'+ (business?'公开信息核对':'本人办理指引')+'</summary><p>前往官网独立办理。本站不代填账号或提交证件。</p>'+rows.map(c=>'<div class="dd-reference">'+gateLink(c.url,c.title)+'<small>'+safe(c.source)+' · '+safe(c.status)+' '+safe(c.at)+'</small><p>'+safe(c.note)+'</p></div>').join('')+'</details>'
 }
 function group(id,title,src,rows){
   const c=lead(src)
   return {id,title,source:c.source||'核对指南',url:c.url||'',items:rows.map(([label,factor,note,editable],i)=>({id:id+'_'+i,label,factor,note,editable:editable??factor!==1}))}
 }
 function matrix(d){
   const yes=['模拟通过',1,'演示输入，不产生真实核验记录。']
   const wait=['未授权或未能核验',1,'资料缺失只提示补证，不推断存在问题。']
   const groups=[
     group('case','司法核验','conviction',[yes,wait,
       ['治安拘留 15 日（行政）',1,'行政处罚不属于刑事定罪。封存的治安记录不得当作项目评分依据。'],
       ['刑事拘留或侦查中',1,'没有生效有罪裁判，不推定犯罪。'],
       ['不起诉或无罪判决',1,'不作为犯罪风险。'],
       ['信息有异议、同名或已封存',1,'排除该信号，不进入负面项。'],
       ['模拟已生效 · 管制',.49,'限虚构场景。核清生效裁判和项目履职关联。'],
       ['模拟已生效 · 拘役',.44,'区别于行政或刑事拘留，不由天数换算。'],
       ['模拟已生效 · 有期徒刑并宣告缓刑',.38,'缓刑属于执行安排，单列情景，不叠加刑期。'],
       ['模拟已生效 · 有期徒刑不足 1 年',.34,'仅对模拟个案作敏感性演示。'],
       ['模拟已生效 · 1 年至不足 3 年',.28,'与其他刑期分档互斥。'],
       ['模拟已生效 · 3 年至不足 5 年',.20,'3 年情景触发人工复核，不能直接作出真实投资决定。'],
       ['模拟已生效 · 5 年及以上',.12,'示范极端情景，非风险概率。']]),
     group('credit','信用核验','credit',[yes,wait,
       ['已有信贷账户，正常履约',1,'账户与查询记录本身均不作负面解释。'],
       ['报告有异议、待更正',1,'暂停判断，等待正式处理结果。'],
       ['无信贷历史或记录不足',1,'未知，不代表违约。'],
       ['模拟孤立逾期 · 已结清',.95,'重点确认原因及后续履约，仅供对照。'],
       ['模拟逾期不超过 30 天 · 未结清',.83,'非官方评分区间，确认到期金额。'],
       ['模拟逾期 31 至 60 天',.72,'核对余额、原因、是否已经处理。'],
       ['模拟逾期 61 至 90 天',.60,'未结清情景，不能叠加前面档位。'],
       ['模拟严重逾期超过 90 天',.48,'演示重大流动性压力。'],
       ['模拟多笔持续严重逾期',.35,'合并同一事项，不重复惩罚。']]),
     group('school','学历与学位核对','education',[yes,wait,
       ['无学历要求或本人未声明',1,'按项目实际分工和可验证业绩评价。'],
       ['报告已过期',1,'本人续期后再核对。'],
       ['不在在线查询覆盖范围',1,'可补充院校证明或认证报告。'],
       ['曾用名、学籍异动或信息有异议',1,'身份一致性未确认，先补证。'],
       ['在读与已毕业表述待澄清',1,'等待本人说明，不按造假处理。'],
       ['模拟核实 · 非关键经历表述有误',.94,'只模拟材料真实性，不按学校和学历层次分级。'],
       ['模拟核实 · 关键岗位资格不符',.65,'如该资格确属必要条件，先验证是否有替代人选。'],
       ['模拟核实 · 核心证书伪造',.33,'仅用于虚构情景，不根据查无结果认定。']]),
     ...(window.MoyanIndustry||[])
   ]
   return {dimensions:d.dimensions,groups,thresholds:{A:75,B:45}}
 }
 function sandbox(el,d){
   const model=matrix(d), panel=el.querySelector('[data-dd-panel]'),out=el.querySelector('[data-dd-sim]')
   const list=el.querySelector('[data-dd-list]')
   let bench,active=false
   list.innerHTML=model.groups.map((g,i)=>'<label>'+safe(g.title)+'<select data-dd-choice="'+i+'">'+g.items.map((it,j)=>'<option value="'+j+'">'+safe(it.label)+'</option>').join('')+'</select><small></small></label>').join('')
   function calculate(){
     if(!bench||!active)return
     const defaults=bench.weights.every((w,i)=>Number(w)===d.dimensions[i].weight)
     const total=bench.weights.reduce((a,b)=>a+Number(b),0)
     const base=d.score==null?null:defaults?d.score:Number(d.dimensions.reduce((v,r,i)=>v+Number(bench.weights[i])*100*(r.level??0)/(4*total),0).toFixed(2))
     const applied=[],gaps=[]
     let factor=1
     for(const s of list.querySelectorAll('select')){
       const group=model.groups[+s.dataset.ddChoice],it=group.items[+s.value]
       const k=it.editable?Math.min(1,Math.max(0,Number(bench.factors[it.id]??it.factor))):it.factor
       factor*=k
       if(k!==1)applied.push(group.title+' × '+k.toFixed(2))
       if(s.value==='1')gaps.push(group.title)
       s.nextElementSibling.textContent='× '+k.toFixed(2)+'　'+it.note
     }
     const result=base==null?null:Math.round(base*factor*100)/100
     const cut=bench.thresholds
     const level=result==null||d.grade==='待补证'?'待补证':d.blocked?'C':d.eligible&&result>=cut.A?'A':result>=cut.B?'B':'C'
     const action=result==null?'材料不足，无法计算':applied.length&&result<=50?'本模拟情景不建议通过，转人工复核':gaps.length?'存在待核项，请先补证':applied.length?'需专项复核':'按项目底稿继续复核'
     out.classList.toggle('dd-low',!!applied.length)
     out.innerHTML='<small>模拟风控分 · 虚构样本，不写回项目</small><div class="dd-sum"><b>'+safe(result??'—')+'</b> / 100　'+safe(level)+'　'+safe(action)+'</div><p>模拟基础分 '+safe(base??'—')+'　'+safe(applied.join('　')||'× 1.00')+'</p><small>模拟沿用初筛证据要求。同一事件只选一项。</small>'
   }
   active=true
   list.onchange=calculate
   el.querySelector('[data-dd-reset]').onclick=()=>{for(const s of list.querySelectorAll('select'))s.value='0';calculate()}
   MoyanBench.mount(el.querySelector('[data-dd-table]'),model,cfg=>{bench=cfg;calculate()},u.id)
 }
 function mount(box,x,original,link){
   const d=x.diligence,more=x.discovery||{items:[]}
   const section=document.createElement('section')
   section.className='dd-core';section.dataset.noI18n=''
   section.innerHTML='<div class="dd-hero"><div><small>项目初筛分 · 试行口径</small><div class="dd-total"><b>'+safe(d.score??'—')+'</b> / 100</div><strong>'+safe(d.grade)+'　·　'+d.coverage+' / 8 维有依据</strong></div><div><h3>'+safe(more.topic)+'</h3><p>'+safe(d.conclusion)+'</p></div></div>'+
     '<div class="dd-risk"><b>风险与待核项</b><ul>'+((d.risks.length?d.risks:['暂无明确反证，仍需复核原始资料。']).map(item=>'<li>'+safe(item)+'</li>').join(''))+'</ul></div>'+
     '<div class="dd-dims">'+d.dimensions.map(row=>'<details><summary><span>'+safe(row.label)+'</span><strong>'+safe(row.points??'待核')+' / '+row.weight+'</strong><i><em style="width:'+((row.points||0)*100/row.weight)+'%"></em></i></summary><p>'+safe(row.reason)+'</p>'+(row.quote?'<blockquote>'+safe(row.quote)+' '+original(row)+'</blockquote>':'')+'<small>下一步　'+safe(row.action)+'</small></details>').join('')+'</div><p class="dd-small">'+safe(d.method)+'</p>'+
     '<details><summary>定向调查 · '+more.items.length+' 条线索　'+safe(({live:'OpenAIRE 新题录',cache:'题录缓存',unavailable:'无新增题录',offline:'本地资料'})[more.status])+'</summary><p>公开资料可用于比对。论文可能为预印本，不能据此认定项目方拥有该技术。</p>'+more.items.map(c=>'<div class="dd-reference">'+link(c.url,c.title)+'<small>'+safe(c.kind)+' · '+safe(c.source)+'</small><p>'+safe(c.why)+'</p></div>').join('')+'</details>'+
     (staff()?'<div class="dd-check">'+(x.simulated?'<div class="dd-commands"><b>项目方已模拟授权 · 仅演示</b><small>默认通过。以下选择只测试虚构样本 S-01，不写入真实核验记录。</small></div><section data-dd-panel><div data-dd-sim aria-live="polite"></div><details><summary>调整模拟结果</summary><div data-dd-list></div><button type="button" data-dd-reset>恢复模拟通过</button></details></section>':'<p>未收到本版模拟授权，仅按申报资料评估。</p>')+'<div data-dd-table></div></div>':'')
   box.querySelector('.sc-top').after(section)
   if(staff()&&x.simulated)sandbox(section,d)
   else if(staff())MoyanBench.mount(section.querySelector('[data-dd-table]'),matrix(d),()=>{},u.id)
 }
 function exportRows(x){
   if(!x.diligence)return []
   const d=x.diligence
   return [{title:'项目尽调与分级建议',rows:[{text:'初筛分 '+(d.score??'待核')+' / 100　'+d.grade+'　'+d.coverage+' / 8 维有依据'},{text:d.conclusion},{text:d.method},...(x.model.text?[{text:'AI 复核提示　'+x.model.text}]:[]),{text:'本表按 BP 原始依据生成。未计入背景模拟、个人信用或演示参数。'},...d.risks.map(text=>({text:'风险与待核　'+text})),...d.dimensions.map(r=>({text:r.label+'　'+(r.points??'待核')+' / '+r.weight+'　'+r.reason+(r.quote?'\n'+r.quote+'　· 第 '+r.page+' 页':'')+'\n建议　'+r.action}))]},
     {title:'补充研究与验证入口',rows:(x.discovery?.items||[]).map(r=>({text:r.title+' · '+r.source+'\n'+r.why,url:r.url}))}]
 }
 return {mount,exportRows,registry}
})()
