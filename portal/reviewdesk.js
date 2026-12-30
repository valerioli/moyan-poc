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
 function mount(host,x){
   const project=p,r=x.rubric,first=files.find(f=>f.kind==='bp'),refs=[],docs=new Map();
   let state={phase:'loading'},panel=0,selected=null,seq=0,poll=0;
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
   const progress=()=>busy()?'采集 '+(state.notice?.captured||0)+' 份':state.phase==='ready'?'取证 '+state.items.length+' 份':state.phase==='loading'?'读取中':state.phase==='partial'?'部分完成 · '+state.items.length+' 份':state.phase==='failed'?'未完成':'检索范围';
   const proof=()=>state.verification||x.verification||{total:0,verified:0,contradicted:0,pending:0,rows:[]};
   const metric=()=>proof().rate==null?'待核':compact(proof().rate)+'%';
   function header(){
     query('.rv-status').innerHTML='<div><b>'+h((r.track?r.track+' 轨'+(r.trackInferred?' · 建议':''):'待定轨')+'　V3.1')+'</b><small>'+h(status())+'</small></div><div class="rv-gates">'+gates()+'</div>'+
       '<div><small>外证核验率</small><strong>'+metric()+'</strong></div>'+
       action('progress',h(progress())+(state.phase==='partial'?'<small>长文待补审</small>':''),'class="rv-progress"')+action('export',ico('download')+' PDF','class="rv-export" aria-label="导出审计 PDF"')+
       action('pane','证据','class="rv-switch" title="显示或收起证据"')
   }
   function marketMini(a){
     const data=a.markets||[];
     if(!data.length)return '<div class="rv-prepare"><b>先核对申报依据，再查同业原件</b><p>检索竞品工况、专利、公告与论文，分别复算市场规模。</p>'+action('progress','查看检索范围 →')+'</div>';
     const max=Math.max(1,...data.map(m=>m.sam||0));
     return '<div class="rv-market"><small>可服务市场 · 元 / 年</small>'+data.map(m=>
       '<div><span>'+h(m.label)+'</span><progress max="'+max+'" value="'+(m.sam||0)+'"></progress><b>'+money(m.sam)+'</b></div>').join('')+
       action('market','对照假设与公式 →')+'</div>'
   }
   const origin=m=>({catalog:'已验行业基准库',live:'本轮公网检索',application:'按申报推算',missing:'缺少基准'})[m.basis]||'来源待核';
   const itemOrigin=m=>m.provenance==='verified_catalog'?'已验行业基准库':'本轮公网检索';
   function provenance(){
     if(!state.items)return '';
     const local=state.items.filter(t=>t.provenance==='verified_catalog').length;
     return '<p class="rv-origin">本轮公网检索 '+(state.items.length-local)+' 份　·　已验行业基准库 '+local+' 份<small>基准库复用已校验的公开原件。各赛道收录不同，归档不代表项目主张已证实。</small></p>'
   }
   function top(a){
     const flags=[...new Set([...r.gates.filter(g=>g.value===false).map(g=>g.label+' · '+g.reason),...(a.flags||[]),...x.risks])].slice(0,3);
     const pts=r.items.map(z=>({...z,tag:({innovation:'创新',feasibility:'可行性',market:'市场',team:'团队',need:'必要性',maturity:'成熟度',engineering:'工程化',customers:'客户',economics:'经济性',organization:'组织',compliance:'合规'})[z.key],max:10}));
     return '<div class="rv-heading"><small>项目判断</small><h2>'+h(x.action)+'</h2></div>'+
       '<div class="rv-hero"><div>'+(pts.length?Exhibits.svg(pts):blank(r.reason))+'<small>材料试算 · 10 分制　○ 待核　独立外证另计</small></div>'+marketMini(a)+'</div>'+
       provenance()+'<div class="rv-statline">'+chip('有外证 '+proof().verified,'good')+chip('待核 '+proof().pending)+chip('反证 '+proof().contradicted,proof().contradicted?'bad':'')+'<small>外证与反证合计 / '+proof().total+' 项核对对象</small></div>'+
       '<div class="rv-findings">'+(flags.length?flags.map(s=>'<p>'+h(s)+'</p>').join(''):'<p>尚未发现直接反证，需继续核对原件。</p>')+'</div>'+
       textHead(r.gates.length+' 项准入')+'<div class="rv-thresholds">'+r.gates.map((g,i)=>action('gate',h(g.label)+chip(g.value===true?'有依据':g.value===false?'不符合':'待核',g.value===true?'good':g.value===false?'bad':''),'data-i="'+i+'"')).join('')+'</div>'+
       textHead('分轨依据')+wrapTable(['维度','试算 / 10','主要依据'],pts.map((d,i)=>tr(record(d.evidence?.find(e=>e.page>0)||d.evidence?.[0],d.label),compact(d.raw),h(d.reason))).join(''))+
       (proof().rows.length?textHead('主张与外证')+wrapTable(['核对项','材料与原件','状态'],proof().rows.map(row=>tr(h(row.label),record(row,row.claim.slice(0,90)),h(row.state))).join('')):'')
   }
   function matrix(a){
     const comp=a.competitors||[],claim=comp.find(m=>m.claim?.source)?.claim;
     return textHead('技术与竞品对照')+(claim?'<p>申报工况　'+record(claim,'核对第 '+claim.page+' 页')+'</p><p>'+h(claim.value)+'</p>':'')+(comp.length?wrapTable(['对象与原件','工况与方法','性能及价格','可比性'],comp.map(m=>tr(record(m,m.model||m.name)+'<small>'+h(m.name)+'<br>'+h(origin(m))+'</small>',h(m.conditions)+'<small>'+h(m.method)+'</small>',h(m.metric)+'<small>'+record(m.priceRef,m.price)+'</small>',chip(m.comparable?'可比':'需核工况',m.comparable?'good':'')+'<small>'+h(m.verdict)+'</small>')).join('')):noData())+
       tableRows('复测条件',a.protocol)
   }
   const tableRows=(name,rows)=>rows?.length?textHead(name)+wrapTable(['核对项','数据','口径'],rows.map(z=>tr(h(z.label),record(z,z.value),h(z.detail))).join('')):'';
   function markets(a){
     const rows=a.markets||[];
     return textHead('三种市场口径 · 元 / 年')+(rows.length?
       wrapTable(['依据','TAM','SAM','SOM'],rows.map(m=>tr(record(m,m.key+'  '+m.label)+'<small>'+h(origin(m))+'</small>',money(m.tam),money(m.sam),money(m.som))).join(''))+
       rows.map(m=>'<section class="rv-method"><h4>'+h(m.label)+'</h4><p>'+h(m.formula)+'</p><small>'+h(m.assumptions)+'</small><div>'+m.steps.map(k=>record(k,k.label+' '+k.value)).join(' · ')+'</div></section>').join(''):noData())+
       tableRows('单位经济性',a.economics)+tableRows('压力情景',a.sensitivity)
   }
   function company(){
     const c=state.company||{},ips=(state.items||[]).filter(d=>d.kind==='patent')
     return textHead('申报主体与权益')+blank((p.org||'尚无申报公司')+' · '+(c.status||'外部工商数据未运行'))+
       tableRows('主体档案',c.rows)+(c.owners?.length?wrapTable(['出资方','持股'],c.owners.map(z=>tr(record(z,z.name),h(z.share))).join('')):'')+
       button('tab','导入公示文件 → 智能资料库','link','data-key="archive"')+
       textHead('专利权利与实施风险')+(ips.length?wrapTable(['公开号','登记线索','独立权利要求','提示'],ips.map(z=>tr(record({id:z.id},z.patent||z.title),h(z.owner||z.applicant||'未知')+'<small>'+h(z.status||'待核')+'</small>',h((z.claim||'未取得权利要求').slice(0,115)),h(z.holderCheck||'同类文献，不推断权属'))).join('')):noData())
   }
   function academic(a){
     const list=(state.items||[]).filter(z=>['paper','grant'].includes(z.kind));
     return textHead('团队与课题')+(list.length?wrapTable(['原件','作者或机构','核验'],list.map(d=>tr(record({id:d.id},d.title),h(d.authors||d.journal||d.source),h(d.authorOrgMatch?'姓名和机构匹配，待确认':'同领域线索')+'<small>'+h(d.retractionNotice||'不能据此判定重复资助')+'</small>')).join('')):noData())+
       tableRows('送样验证',a.protocol)+(a.questions?.length?textHead('面谈追问')+'<ol>'+a.questions.map(z=>'<li>'+h(z.text||z.question||z)+'</li>').join('')+'</ol>':'')
   }
   function noData(){
     return '<div class="rv-empty">本版还没有可对照的原件。'+action('progress',busy()?'查看采集进度 →':'查看检索范围 →')+'</div>'
   }
   function telemetry(){
     const n=state.notice||{},c=n.counts||{},g=n.bygroup||{},a=state.analysis||{};
     const done=!!state.items,live=busy(),pc=done?100:Math.min(99,Number(n.pct)||0);
     const elapsed=Math.floor(n.elapsed||0),pad=i=>String(i).padStart(2,'0');
     const summary=proof(),recent=n.recent||[];
     const status=(type,label,text,note)=>{
       const t=g[type],finished=done||type==='pages'||type!=='audit'&&n.round===3;
       const val=finished?100:t?.total?Math.floor(t.done*100/t.total):type==='audit'&&n.round===3?50:0;
       const stateLabel=type==='audit'&&done?'待补审':finished?'已检查':val===100?'本批已查':val>0||t?.total?'检索中':'待处理';
       return '<div class="rv-lane" data-live="'+(live&&!finished)+'"><div><b>'+label+'</b><small>'+stateLabel+' '+val+'%</small></div><progress max="100" value="'+val+'"></progress><div>'+h(text)+'</div>'+(note?'<small>'+h(note)+'</small>':'')+'</div>'
     };
     const clock='<svg viewBox="0 0 164 164" role="img" aria-label="取证进度 '+pc+'%"><circle cx="82" cy="82" r="76" fill="none" stroke="#91a5c2" stroke-width="5" stroke-dasharray="1 4"/><circle cx="82" cy="82" r="64" fill="none" stroke="#e2e9f3" stroke-width="5"/><circle cx="82" cy="82" r="64" fill="none" stroke="#117c74" stroke-width="5" stroke-linecap="round" transform="rotate(-90 82 82)" pathLength="100" stroke-dasharray="'+pc+' 100"/>'+(live?'<path class="rv-sweep" d="M82 82V20A62 62 0 0 1 122 35Z" fill="#1181ba22"/>':'')+'<text x="82" y="83" font-size="30" font-weight="610" fill="#142e56" text-anchor="middle">'+pc+'%</text><text x="82" y="106" font-size="13" fill="#415777" text-anchor="middle">'+pad(Math.floor(elapsed/60))+':'+pad(elapsed%60)+'</text></svg>';
     const hit=i=>Number(c[i]||0);
     const step=done?'本机取证结束 · 长文待补审':live?['准备取证','第一轮 · 赛道发现','第二轮 · 定向追查','第三轮 · 公式与底稿'][n.round||0]:'取证中断';
     return '<div class="rv-track"><div>'+clock+'</div><div><small>公开取证任务 · 含未取得结果的请求</small><h2>'+step+'</h2><p>'+h(n.message||'已排队')+'　已归档 '+Number(n.captured||0)+' 份</p><small>'+(live?'可离开本页，任务会继续运行。查看铃铛接收进度。':'进度只计本机任务。归档不等于项目核实。')+'</small></div></div>'+
       '<div class="rv-lanes">'+status('pages','原件与图表',Number(n.pages||0)+' 页 · '+summary.total+' 项主张','曲线、印章待人工确认')+
       status('tech','赛道与规格',hit('web')+hit('benchmark')+' 份网页或规格 · '+(n.competitors||0)+' 条对照')+
       status('market','市场与同行',hit('filing')+' 份披露 · '+(n.formulas||0)+' 个公式参数')+
       status('patent','专利与权属',hit('patent')+' 项专利 · 权属待核')+
       status('company','公开主体',hit('registry')+' 份工商摘录',state.company?.status||'未取得工商授权结果')+
       status('audit','证据对照与底稿',summary.verified+' 项支持 · '+summary.pending+' 项待核 · '+(n.flags||0)+' 项提醒','长文质询未完成')+'</div>'+
       textHead('最近归档')+'<div class="rv-log">'+recent.map(z=>'<div><time>'+h(String(z.at).slice(11,19))+' UTC</time><b>'+h(z.source)+'</b><span>'+h(z.title)+'</span><code>'+h(String(z.sha256).slice(0,8))+'</code></div>').join('')+'</div>'
   }
   function monitor(){
     const plan=state.plan||{},notice=state.notice||{},items=state.items||[];
     const scope=[plan.zh||plan.main,plan.en,...(plan.companies||[]),...(plan.patents||[]),...(plan.people||[]).map(q=>q.name+' · '+q.org)].filter(Boolean);
     const start=state.online&&!closed()&&!busy()&&!['ready','partial'].includes(state.phase)&&scope.length;
     return '<div class="rv-monitor">'+
       ((busy()||state.items||state.phase==='failed')?telemetry():'')+
       (state.mail?'<p>'+h(state.mail)+' '+action('mail','预览通知邮件')+'</p>':'')+
       provenance()+textHead('公开检索范围')+
       '<div class="rv-scope"><span>'+h(scope.join('　/　')||'本版未提取到可检索的明确对象')+'</span>'+
       '<small>仅以所列公开信息检索。原始文件、联系方式与保密配方留在本机。模型不自动调用。</small>'+
       (start?'<label><input type="checkbox" checked data-alert> 完成后通知我</label><label>通知邮箱（选填）<input type="email" maxlength="254" data-email value="'+h(u.email||'')+'" placeholder="留空可在站内预览"></label><small>通知留在收件箱，未配置发信服务时只生成邮件原件。</small>'+action('start','确认并启动深度尽调','class="primary"'):!state.online?blank('本机未启用公开检索。'):'')+
       (state.online?action('desktop','开启桌面提醒'):'')+'</div>'+
       (state.errors?.length?blank('部分未取得或需复核 · '+state.errors.join('、')):'')+
       (state.synthesis?blank('模型质询 · '+state.synthesis.status):'')+
       (items.length?wrapTable(['外部原件','出处','归档时间 UTC'],items.map(q=>tr(record({id:q.id,page:q.page},q.title),h(q.source||q.kind)+'<small>'+itemOrigin(q)+'</small>',h(String(q.at||'').slice(0,16).replace('T',' ')))).join('')):'')+'</div>'
   }
   function body(){
     refs.length=0;
     const renderer=[top,matrix,markets,company,academic,monitor][panel];
     query('.rv-main').innerHTML=renderer(state.analysis||{})+(state.phase==='partial'?'<small class="rv-report-note">部分完成 · 长文质询未完成。当前仅提供本机检索、证据对照和公式核算，需补审。</small>':'');
     query('.rv-rail').innerHTML=labels.map((s,i)=>action('panel','<small>0'+(i+1)+'</small>'+s,'aria-pressed="'+(panel===i)+'" data-i="'+i+'"')).join('');
     if(mobile())query('.rv-rail').scrollLeft=query('[aria-pressed="true"]').offsetLeft-query('.rv-rail').offsetLeft-10;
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
     const link=x?secure(x.url,'原网址'):'';
     const local=x?'<small>'+h(itemOrigin(x)+' · '+(x.source||x.kind)+' · '+String(x.at||'').slice(0,19).replace('T',' ')+' UTC')+'</small><code title="'+h(x.sha256)+'">SHA-256 '+h(x.sha256)+'</code>':'';
     const file=()=>f?rawFile(f):parts('deepfile',project,{ref:x.id,job:state.job,size:x.size});
     const pages=(x?[]:(await indexFile(f)).pages);
     if(!alive()||ordinal!==seq)return;
     const pg=pages.find(z=>z.page===selected.page)||pages[0];
     const quote=ref.quote||x?.claim||x?.excerpt||pg?.text||'';
     body.innerHTML='<h3>'+h(title)+'</h3>'+local+'<div class="rv-tools">'+link+action('dl','取原件 ↓')+'<span data-pager></span></div><div data-pdf></div><p class="rv-text"></p>';
     body.querySelector('[data-rv=dl]').onclick=async e=>{
       const b=e.currentTarget;b.disabled=true;
       try{const blob=await file();if(alive())download(blob,f?.name||'archive-'+x.id+(/pdf/i.test(x.mime)?'.pdf':'.txt'))}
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
     state=data;header();
     if(different||panel===5)body();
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
         const email=query('[data-email]');
         if(!email.reportValidity())return;
         b.disabled=true;
         try{await api('projects/deepstart',{id:project.id,version:project.version,consent:true,notify:query('[data-alert]').checked,recipient:email.value.trim()});if(alive()){ResearchInbox.refresh();await update()}}finally{b.disabled=false}
       }
     }catch(ex){say(ex.message)}
   };
   header();body();
   if(first&&!mobile())openSource(first,false,true).catch(e=>say(e.message));
   else if(first)query('.rv-content').innerHTML=action('bp','查看本版申报原件');
   else query('.rv-content').innerHTML=blank('暂无可读的申报原件');
   update().catch(failed);
 }
 return {mount,pdf};
})();
