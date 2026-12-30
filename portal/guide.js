'use strict'
window.MoyanGuide=(()=>{
 const books=['guide_qa','water_qa','practice_qa']
 let entries=[],loading
 function ready(){
   if(!loading)loading=Promise.all(books.map(async book=>{
     const r=await fetch('/knowledge/'+book+'.json',{cache:'no-store'})
     if(!r.ok)throw Error(book)
     return r.json()
   })).then(rows=>{entries=rows.flat();return entries}).catch(()=>{loading=null;return []})
   return loading
 }
 function find(question){
   const q=question.trim().toLowerCase()
   const term=t=>/^[a-z]{1,4}$/i.test(t)?new RegExp('(?:^|[^a-z])'+t+'(?:$|[^a-z])','i').test(q):q.includes(t.toLowerCase())
   return entries.find(x=>x.q.toLowerCase()===q||x.en.toLowerCase()===q)||
     entries.filter(x=>x.terms?.length&&x.terms.every(g=>g.some(term))).sort((a,b)=>b.terms.length-a.terms.length)[0]
 }
 function ref(row){
   if(!row)return ''
   return /^https:\/\/[a-z0-9.-]+\//i.test(row.url||'')?'<a class="qa-link" rel="noreferrer noopener" target="_blank" href="'+h(row.url)+'">'+h(ct('延伸阅读 · ','Read more · ')+row.source)+'&nbsp;↗</a>':''
 }
 function shelf(){
   return '<details class="qa-book"><summary>'+ct('浏览常见问答','Browse questions')+'</summary><div data-book></div></details>'
 }
 async function bind(){
   const nodes=[...document.querySelectorAll('[data-book]')]
   if(!nodes.length)return
   await ready()
   for(const el of nodes)if(el.isConnected)el.innerHTML=entries.length?books.map((book,i)=>{
     const group=entries.filter(x=>x.id.startsWith(book.split('_')[0]+'-'))
     return '<details><summary>'+[ct('申报与进度','Applying'),ct('膜分离技术','Filtration'),ct('验证与商业化','Testing & markets')][i]+' · '+group.length+'</summary>'+
       group.map(x=>'<details><summary>'+h(ct(x.q,x.en))+'</summary><p>'+h(ct(x.answer,x.english))+'</p>'+ref(x)+'</details>').join('')+'</details>'
   }).join(''):ct('问答暂未载入，请重新打开。','Could not load the library. Please reopen it.')
 }
 function lines(s){return String(s||'').replace(/[\s\n]+/g,' ').trim()}
 function short(s,n=190){s=lines(s);return s.length>n?s.slice(0,n)+'…':s}
 function cards(project){
   const team=project.team.map(t=>[t.name,t.role].filter(Boolean).join(' · ')).filter(Boolean)
   const lead=[project.manager,project.due].filter(Boolean).join(' · ')
   const head=project.stageName||stages[project.stage-1]||''
   const summary=project.registration?.goal||project.summary||project.need
   return [
     {title:ct('这个项目要验证什么？','What is being tested?'), value:summary?short(summary)+(project.need&&project.need!==summary?'\n'+ct('申请支持　','Requested support: ')+short(project.need,110):''):ct('还没填验证目标。先说明样品、测试条件和希望达到的指标。','The test goal is missing. Specify a sample, test conditions and a target.'), pattern:/项目简介|项目做什么|项目是什么|验证需求|项目要验证|验证目标|项目概况|what is (?:this|the) project|what is being tested/i, field:/技术简介|验证需求/},
     {title:ct('谁在做，怎么分工？','Who is on the team?'),value:project.registration?.division?short(project.registration.division,420):team.length?ct('申报表中列出了','The application lists ')+team.join(ct('，','; '))+ct('。','.')+(team.length===1?ct(' 若还有其他成员，请补充其负责的任务。',' Add other contributors and their responsibilities if applicable.'):''):ct('申报表还没列出成员。可以先填技术负责人、试验执行人和客户验证联系人。','The application lists no members. Start with the technical lead, test owner and customer contact.'),pattern:/团队有哪些|团队成员|团队有谁|项目成员|谁在做|我.*团队|成员有谁|团队.{0,4}分工|who is on (?:the|our) team|team members/i,field:/团队成员/},
     {title:ct('进展到哪了，下一步做什么？','What is next?'),value:ct('目前是','Current stage: ')+head+' · '+(status[project.status]||'')+ct('。下一步，','. Next: ')+next(project)+(lead?'\n'+lead:''),pattern:/下一步|当前进度|到哪了|谁在跟进|中心负责人|进展到|项目进度|what.?s next|what is next|current status/i,field:/当前阶段/},
     {title:ct('客户和市场依据有哪些？','What market evidence is available?'),value:project.marketPlan?short(project.marketPlan,230):ct('申报表还缺市场依据。可以补一位目标客户的使用场景、现有方案和每年采购量。','Add a target use case, the current alternative and annual order volume.'),pattern:/市场依据|客户和市场|市场应用有哪些|what market evidence/i,field:/市场应用/}
   ]
 }
 function local(q,mode){
   if(mode==='general')return null
   const internal=page==='brief'||page==='packet'
   if(!p&&!internal)return null
   const card=p&&cards(p).find(x=>x.pattern.test(q))
   const exact=/原文|原件|第.{1,4}页|报告中|附件|这份|\bBP\b|文档|文件|原始|source page|attachment|in (?:the|this) report/i.test(q)
   if(card&&!exact){
     const doc=sources.find(x=>x.id==='project')
     return {a:card.value,c:(doc?.pages||[]).filter(x=>card.field.test(x.text)).slice(0,4).map(x=>({id:doc.id,page:x.page,quote:x.text}))}
   }
   if(mode!=='local'&&!internal&&!exact&&!/(我们|我的|本项目|这个项目|该项目|申报表|在材料|这家|our project|this project|my project)/i.test(q))return null
   const hit=Library.ask(q,sources)
   const c=hit.citations.slice(0,4)
   if(!c.length)return {a:ct('项目材料里还没有足够的记录。可以换个关键词或补一份试验报告。如果想问行业常识，请选「开放问答」。','The project files do not cover this yet. Try another term, add a report, or switch to General.'),c}
   const relevant=c.slice(0,2).map(x=>short(x.quote,160))
   const lead=ct('材料中提到，','The materials mention ')
   return {a:lead+[...new Set(relevant)].join('\n\n'),c}
 }
 function projectHTML(project){
   return '<section class="qa-project"><h3>'+ct('项目问答','Project questions')+'</h3>'+cards(project).map((x,i)=>'<details '+(!i?'open':'')+'><summary>'+h(x.title)+'</summary><p>'+h(x.value)+'</p></details>').join('')+shelf()+'</section>'
 }
 return {ready,find,ref,shelf,bind,local,projectHTML}
})()
