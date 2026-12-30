'use strict'
window.MoyanRegistration=(()=>{
 const company=['org','creditCode','founded','address','registered','paid','legal','insured']
 const top=['title','org','summary','maturity','need']
 const groups=[
  ['项目与申报','Application',[
    ['title','项目名称','Project name',160,'wide'],
    ['channel','申报渠道','Application channel',160,'text','如自主申报、联盟推荐','e.g. direct or referred'],
    ['filledDate','填报日期','Application date',10,'date'],
    ['track','申请轨道','Track',2,'track'],
    ['maturity','技术成熟度','Technology readiness',120,'text','如 TRL 5（自评）','e.g. TRL 5 (self-assessed)'],
    ['scene','验证场景','Validation setting',4000,'wide']]],
  ['申报单位','Company',[
    ['org','申报单位','Registered company name',200,'wide'],
    ['creditCode','信用代码','Unified social credit code',18],
    ['founded','成立日期','Date established',10,'date'],
    ['address','注册地址','Registered address',500,'wide'],
    ['registered','注册资本','Registered capital',100,'text','注明金额和币种','Include currency'],
    ['paid','实缴资本','Paid-in capital',100,'text','注明金额和币种','Include currency'],
    ['legal','法定代表人','Legal representative',100],
    ['insured','参保人数','Insured employees',12,'text','填写人数，可填 0','Enter a count, including zero']]],
  ['联系人与团队','Contacts and team',[
    ['contact','项目联系人','Project contact',100],
    ['phone','办公电话','Office phone',50,'tel'],
    ['division','团队分工','Team responsibilities',4000,'area','列明成员、职责及交付任务','List contributors, roles and deliverables']]],
  ['技术与验证','Technology and validation',[
    ['summary','前期基础','Work completed',12000,'area','已完成哪些试验，有哪些样品或数据？','Previous trials, samples and results'],
    ['patent','核心授权专利','Granted patents',4000,'area','填写专利号、权利人和授权情况。尚无授权专利请据实说明。','Patent ID and holder, or explicitly state if there are none.'],
    ['goal','验证目标','Validation objectives',4000,'area','给出目标指标、试验条件和验收方法','Targets, test conditions and acceptance method'],
    ['need','申请支持','Support requested',4000,'area','希望中心提供的设备、机时或检测服务','Equipment, time or services needed']]],
  ['资金与附表','Funding and enclosures',[
    ['funding','建设资金','Funding plan',4000,'area','说明预算、资金来源和到位情况','Budget, funding sources and status'],
    ['attachments','随附材料','Enclosures',4000,'area','列明本次提交的附件','List the documents submitted'],
    ['author','填报人','Submitted by',100]]]
 ]
 const fields=groups.flatMap(g=>g[2])
 const names=Object.fromEntries(fields.map(([k,zh,en])=>[k,zh]))
 const isExempt=(f,k)=>f.elements.noCompany.checked&&company.includes(k)
 const trackName=x=>x==='I'?ct('I 轨 · 概念验证','I · Proof of concept'):x==='II'?ct('II 轨 · 中试产业化','II · Pilot production'):''
 const text=(pr,k)=>top.includes(k)?pr[k]:pr.registration?.[k]
 function entry(pr,[k,zh,en,n,kind='text',example='',eg='']){
   const value=text(pr,k)||''
   let control
   if(kind==='track')control='<select name="track"><option value="">'+ct('选择轨道','Select track')+'</option>'+['I','II'].map(v=>'<option value="'+v+'" '+(v===value?'selected':'')+'>'+trackName(v)+'</option>').join('')+'</select>'
   else{
     const attr=' name="'+k+'" maxlength="'+n+'" placeholder="'+h(ct(example,eg))+'"'+(k==='insured'?' inputmode="numeric"':'')
     control=kind==='area'?'<textarea rows="3"'+attr+'>'+h(value)+'</textarea>':'<input type="'+(kind==='wide'?'text':kind)+'" value="'+h(value)+'"'+attr+'>'
   }
   return '<label data-reg="'+k+'"'+(['area','wide'].includes(kind)?' class="rg-wide"':'')+'>'+ct(zh,en)+control+'<small class="rg-error"></small></label>'
 }
 function form(pr){
   return '<section class="rg-form"><div class="rg-status"><strong>'+ct('登记进度','Registration')+'</strong><span data-rg-count></span><button type="button" class="link" data-rg-jump>'+ct('定位缺项','Find gaps')+'</button></div><progress data-rg-progress max="24" value="0"></progress>'+
    groups.map(([zh,en,items],i)=>'<details data-group="'+i+'" '+(!i?'open':'')+'><summary><span>0'+(i+1)+'</span> '+ct(zh,en)+'<small></small></summary>'+
      (i===1?'<label class="tick rg-company"><input type="checkbox" name="noCompany" '+(pr.registration?.noCompany?'checked':'')+'>'+ct('暂无设立公司','Company not yet incorporated')+'</label>':'')+
      '<div class="rg-grid">'+items.map(x=>entry(pr,x)).join('')+'</div></details>').join('')+'</section>'
 }
 function problem(k,v,f){
    if(!v||/^(?:[-—/.…？?*]+|待定|空白|待补(?:充)?|未知|未填(?:写)?|不详|未提供|无|无资料|暂无|不适用|略|见附件|见BP|待核实|未披露|TBD|N\/?A|null|undefined)$/i.test(v))return ct('请填写具体内容','Enter a value')
    if(k==='creditCode'&&!/^[0-9A-Z]{18}$/.test(v))return ct('请输入 18 位信用代码','Use the 18-character code')
    if(k==='insured'&&!/^\d{1,12}$/.test(v))return ct('请输入人数','Use a whole number')
    if(k==='phone'&&(!/^[\d\s()+（）#转分机ext.\-]{7,50}$/i.test(v)||v.replace(/\D/g,'').length<7))return ct('请核对座机或手机号','Check the phone number')
    if(k==='founded'&&f.elements.filledDate.value&&v>f.elements.filledDate.value)return ct('成立日期不能晚于填报日期','Check the date order')
    return ''
 }
 function update(f,flag=false){
   if(!f?.elements?.noCompany)return []
   if(flag)f.dataset.showGaps='1'
   const problems=[]
   let required=0
   const absent=f.elements.noCompany.checked
   f.querySelector('[data-group="1"] .rg-grid').hidden=absent
   for(const [i,[,,items]] of groups.entries()){
     let missing=0
     for(const [k] of items){
       const node=f.elements.namedItem(k),disabled=isExempt(f,k)
       node.disabled=disabled;node.required=!disabled
       if(!disabled)required++
       const err=disabled?'':problem(k,node.value.trim(),f)
       if(err){missing++;problems.push(node)}
       node.setAttribute('aria-invalid',String(!!err&&!!f.dataset.showGaps))
       node.closest('label').querySelector('.rg-error').textContent=f.dataset.showGaps?err:''
     }
     const info=f.querySelector('[data-group="'+i+'"] summary small')
     info.textContent=i===1&&absent?ct('未设立公司','Not incorporated'):missing?ct('待填 '+missing,missing+' missing'):ct('已填齐','Complete')
     info.classList.toggle('rg-ok',!missing)
   }
   f.querySelector('[data-rg-count]').textContent=(required-problems.length)+' / '+required
   const bar=f.querySelector('[data-rg-progress]')
   bar.max=required;bar.value=required-problems.length
   const jump=f.querySelector('[data-rg-jump]')
   jump.hidden=!problems.length
   jump.onclick=()=>validate(f)
   return problems
 }
 function validate(f){
   const missing=update(f,true)
   if(missing.length){
     const node=missing[0]
     node.closest('details').open=true
     node.focus({preventScroll:true});node.scrollIntoView({block:'center'})
     say(ct('还有 '+missing.length+' 项需要补充或核对。',missing.length+' fields to complete or check.'))
     return false
   }
   return true
 }
 function read(f,confirmed=false){
   const noCompany=f.elements.noCompany.checked
   const data={noCompany,confirmed}
   for(const [k] of fields)if(!top.includes(k))data[k]=isExempt(f,k)?'':f.elements.namedItem(k).value.trim()
   return data
 }
 function summary(pr){
   const r=pr.registration
   if(!r||!r.channel||(!owner()&&!staff()))return ''
   return '<details class="fold rg-review"><summary>'+ct('入港申请登记表','Application record')+'</summary>'+
    groups.map(([zh,en,items],i)=>'<h4>'+ct(zh,en)+'</h4>'+(i===1&&r.noCompany?'<p>'+ct('暂无设立公司','Not yet incorporated')+'</p>':'<dl>'+items.map(([k,a,b])=>'<dt>'+ct(a,b)+'</dt><dd>'+h((k==='track'?trackName(r.track):text(pr,k))||'—')+'</dd>').join('')+'</dl>')).join('')+
    (r.confirmed?'<p>'+ct('填报人已确认资料真实完整，并同意中心核验本项目资料。','The applicant confirmed the information and agreed to project verification.')+'</p>':'')+'</details>'
 }
 return {form,read,validate,update,summary,names,isExempt}
})()
