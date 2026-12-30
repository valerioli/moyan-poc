'use strict'
window.Workpaper=(()=>{
  let active,request,result,desk='home'
  function clear(){active=null;request=result=null}
  function seed(project,x){active=project;result=x;request=Promise.resolve(x)}
  function load(){
    const project=p
    if(!project||owner())return Promise.resolve(null)
    if(project===active&&request)return request
    clear();active=project
    request=api('projects/report',{id:project.id,version:project.version}).then(x=>{
      if(p!==project||active!==project)throw Error('项目已切换')
      result=x
      return x
    }).catch(e=>{if(active===project)request=null;throw e})
    return request
  }
  const current=()=>active===p?result:null
  const attr=(key,value)=>'data-'+key+'="'+h(value)+'"'
  function ref(a){
    const id=String(a.id||'')
    if(id.startsWith('case:'))return button('evidence',h(a.name||'核验摘录')+' ↗','link',attr('id',id))
    if(files.some(f=>f.id===id))return button('source',h(a.name||'查看原件')+' · '+(Number(a.page)||1)+' ↗','link',attr('id',id)+' '+attr('num',Number(a.page)||1))
    return h(a.name||'申报自述')
  }
  function proof(row){
    return (row.evidence||[]).map(e=>'<blockquote>'+h(e.quote)+'<br>'+ref(e)+'</blockquote>').join('')
  }
  function fold(label,html,opened=false){return '<details class="fold wp-fold"'+(opened?' open':'')+'><summary>'+h(label)+'</summary>'+html+'</details>'}
  function links(x){
    const lines=x?.relationships||[]
    if(!lines.length)return ''
    const body=lines.map(a=>'<div class="wp-edge"><b>'+h(a.from)+'</b><span>'+h(a.relation)+' →</span><b>'+h(a.to)+'</b><small>'+h(a.detail)+' '+(a.ref?button('evidence','看依据 ↗','link',attr('id',a.ref)):'')+'</small></div>').join('')
    return fold('团队、企业与专利关系 · '+lines.length+' 条','<p>同一项目可以有不同的负责人、股东和发明人。任职和持股不能代替许可或转让证明。</p>'+body)
  }
  function breakdown(x){
    const r=x.rubric,ex=r.estimate,c=x.external,records=x.progress.rows||[],labels={support:'有佐证',conflict:'有出入',check:'需核对'}
    const item=(label,html)=>'<section class="wp-proof-row"><b>'+h(label)+'</b>'+html+'</section>'
    const score=r.items.map(it=>item(it.label+'　'+(it.points??'待核')+' / '+it.weight,(it.raw==null?'':'<small>'+h(it.raw)+' / 10 × '+it.weight+' = '+it.points+' 分</small>')+'<p>'+h(it.reason)+'</p>'+proof(it))).join('')
    const flags=r.gates.map(g=>item((g.value===true?'有依据':g.value===false?'不符合':'待补证')+'　'+g.label,'<p>'+h(g.reason)+'</p>'+proof(g))).join('')
    const compare=(c.matches||[]).map(a=>item(labels[a.signal]+'　'+a.title,'<p>'+h(a.detail)+'</p><small>'+h(a.reason)+'</small> '+button('evidence','查阅核对依据 ↗','link',attr('id',a.ref)))).join('')
    const distribute=x.flow.map(t=>item(t.stage+'　'+t.name+'　'+t.ready.length+' / '+(t.ready.length+t.missing.length),'<p>已找到　'+h(t.ready.join('、')||'—')+'</p><p>待确认　'+h(t.missing.join('、')||'—')+'</p>',t.stage===p.stage)).join('')
    const rows=records.map(a=>'<div class="wp-detail"><small>'+h(a.label)+'</small><div>'+h(a.value)+'<br>'+ref(a)+'</div></div>').join('')
    return (r.track?fold('初筛依据 · '+r.track+' 轨'+(r.trackInferred?'（推测）':'')+'　'+r.eligibility,
      '<p>按 V'+h(r.version)+' 核对。'+h(r.reason)+'</p>'+flags+'<h3>各项得分</h3><small>'+h(ex.method)+'</small>'+score+
      (staff()?'<p>独立意见 '+r.panel.count+' / 3　'+h(r.panel.reason)+'</p>':'')):fold('核对申请轨道',h(r.reason)))+
      links(x)+(compare?fold('底档核对 · '+c.matches.length+' 条',h(c.summary)+compare):c.summary?fold('主体核对',h(c.summary)):'')+
      fold('五阶段材料进度','<p>各项按有依据的材料计数。阶段推进和验收由中心确认。</p>'+distribute)+
      (rows?fold('跟进与阶段报告 · '+records.length+' 项',h(x.progress.summary)+rows):'')+
      (x.groups.length?fold('材料分类 · '+x.groups.length+' 份',x.groups.map(g=>'<div class="wp-detail"><small>'+h(g.category)+'</small><div>'+ref({id:g.id,name:files.find(f=>f.id===g.id)?.name})+'<small>'+(g.reference?'仅参考，不计分':g.pages?'已读 '+g.pages+' 页 / 片段':'文字待核')+'</small></div></div>').join('')):'')+
      (x.risks.length?fold('风险与缺口 · '+x.risks.length,x.risks.map(s=>'<p>'+h(s)+'</p>').join('')):'')
  }
  function mount(){
    const box=$('#paperwork'),project=p,section=tab
    if(!box||owner())return
    box.innerHTML='<div class="opening" role="status"><progress></progress> 正在核对原件和阶段进度</div>'
    load().then(x=>{
      if(project!==p||!box.isConnected||$('#new'))return
      const r=x.rubric
      if($('#teamRelations'))$('#teamRelations').innerHTML=links(x)
      if(staff()&&section==='overview')return ReviewDesk.mount(box,x)
      const memo=section==='capital'?x.drafts.finance:section==='review'?x.drafts.note:''
      const active=!closed()&&p.status!=='returned'
      const manage=staff()&&p.expertId&&!p.grade
      const start=staff()&&p.grade
      const canVote=active&&x.role&&r.track&&!r.trackInferred&&!['不通过','不适用'].includes(r.eligibility)
      const action=section==='report'?button('paperExport',ico('download')+' 导出报告','primary'):!active?'':section==='capital'?button('financeMemo','核对并保存意见','primary'):section!=='review'?button('reviewTab',p.grade?'查看复核':'核对意见','primary'):start?button('advance',p.stage===5?'确认办结':'进入'+stages[p.stage],'primary'):manage?button('assign','查看分工','primary'):p.advisory?button('note','确认专项意见','primary'):button('decide','核对并提交','primary')
      const concern=x.risks[0]
      const status=section==='capital'?'资金与市场':section==='report'?'项目评估报告':p.grade?'已复核 · '+grades[p.grade]:x.action
      box.innerHTML='<section class="paper wp-sheet"><div class="row"><div><h2>'+h(status)+'</h2><small>'+h(section==='report'?x.summary:x.summary)+'</small></div>'+action+'</div>'+
       (section!=='report'?Exhibits.scoreband(r):'')+
       (section==='report'?'<div data-analysis></div><h3>五阶段材料覆盖</h3><div class="progress-group">'+x.flow.map(t=>'<div class="step-bar"><span>'+h(t.name)+'</span><progress value="'+(t.percent||0)+'" max="100" aria-label="'+h(t.name)+'"></progress><b>'+t.ready.length+' / '+(t.ready.length+t.missing.length)+'</b></div>').join('')+'</div>':'')+
       (section==='overview'&&p.next?'<p class="route-next">'+h(p.next)+'</p>':'')+
       (concern&&section!=='capital'&&section!=='report'?'<p class="wp-note">'+h(concern)+'</p>':'')+(memo?fold(section==='capital'?'资金与市场分析':'查看拟定意见','<p>'+h(memo)+'</p>',section==='capital'):'')+
       (section==='review'&&canVote?button('ballot',x.mine?'查看我的独立评分':'核对'+h(x.role)+'评分建议','link'):'')+
       (section==='review'||section==='report'?breakdown(x):fold('查看评分、底档与阶段明细',breakdown(x)))+
       '</section>'
      if(section==='report')Exhibits.render(box.querySelector('[data-analysis]'),Exhibits.report(x),ref)
    }).catch(e=>{if(box.isConnected)box.innerHTML='<p class="notice">'+h(e.message)+' '+button('retryPaper','重试')+'</p>'})
  }
  function exportRows(x=current()){
    if(!x)return []
    const a=x.rubric
    const group=(title,lines)=>({title,rows:lines.filter(Boolean).map(text=>({text}))})
    return [group('分轨初筛 · V'+a.version,[a.displayScore?a.displayScore.label+' '+a.displayScore.value+'　'+a.displayScore.note:'',x.summary,a.reason,...a.gates.map(g=>g.label+'　'+(g.value===true?'有依据':g.value===false?'不符合':'待补证')+'　'+g.reason),...a.items.map(i=>i.label+'　'+(i.points??'待核')+' / '+i.weight+'　'+i.reason)]),
      group('阶段材料与进展',[...x.flow.map(i=>i.name+'　已见 '+i.ready.length+' 项　待核 '+(i.missing.join('、')||'—')),...x.progress.rows.map(i=>i.label+'　'+i.value+'　· '+i.name+' '+i.page)]),
      group('复核底稿',[x.drafts.review,...(x.relationships||[]).map(a=>a.from+'　'+a.relation+'　'+a.to),...(x.external.matches||[]).map(e=>e.title+'　'+e.detail+'　'+e.reason)])]
  }
  async function evidence(refId){
    const proj=p,blob=await api('projects/evidence',{id:p.id,version:p.version,ref:refId},true)
    if(p!==proj)return
    if((await blob.slice(0,5).text())==='%PDF-'){
      const url=URL.createObjectURL(new Blob([blob],{type:'application/pdf'}))
      popup('专利公开原件','<a download="publication.pdf" href="'+url+'">下载核对原件 PDF ↓</a>')
      setTimeout(()=>URL.revokeObjectURL(url),60000)
    }else popup('本项目核对摘录','<p class="pre">'+h(await blob.text())+'</p>')
  }
  function ballot(x){
    const rows=x.rubric.items
    formPopup(x.role+'评审 · 独立意见','ballot','<p>有依据的维度已预填，可改动。每项满分 10 分，最小间隔 0.5 分。</p><div class="grid">'+rows.map(i=>field(h(i.label)+' · '+i.weight+'%',i.key,x.mine?.scores[i.key]??i.raw??'','number','step="0.5" min="0" max="10" required')).join('')+'</div>'+
      field('本次评审依据','note',x.mine?.note||x.drafts.note,'area','required maxlength="4000"')+'<label class="tick"><input type="checkbox" name="independent" required>我已独立复核，确认无利益冲突。</label>','确认评分')
  }
  function switchDesk(next){
    desk=next
    shell()
    topic='all';search=''
    $('#find').value=search;$('#topic').value=topic
    renderList()
  }
  function nav(){
    return [['home','项目'],['queue','待评审'],['reports','阶段报表']].map(([key,label])=>button('desk',label,desk===key?'selected':'',attr('id',key))).join('')
  }
  function listing(list){
    const report=desk==='reports',board=desk==='home'
    $('.title h1').textContent=board?'项目进度':report?'阶段报表':'待评审'
    $('#queue').hidden=!board;$('#topic').hidden=!board
    main.querySelector('.wide').classList.toggle('registry-mode',!board)
    if(board)return false
    const rows=list.filter(a=>report||(['active','submitted'].includes(a.status)&&!a.grade)).sort(byTask)
    $('#total').textContent=rows.length+' 个项目'
    $('#list').innerHTML='<div class="paper wp-list">'+(rows.map(a=>'<button class="wp-record" data-a="open" '+attr('id',a.id)+' '+attr('tab',report?'report':'review')+'><div><strong>'+h(a.title)+'</strong><small>'+h(a.org||a.owner)+'</small></div><span>'+h(a.stageName)+'</span><span>'+h(report?'技术 '+reports[a.tech]+' · 市场 '+reports[a.market]:a.expertId?'专家复核中':'等待中心核对')+'</span><span>'+h(report?'查看报表':'核对意见')+' '+ico('arrow')+'</span></button>').join('')||'<p class="empty">当前没有匹配项目</p>')+'</div>'
    return true
  }
  function teamChecks(){
    if(u.role==='expert'||!p.revision)return ''
    return '<div class="wp-checks">'+Object.entries(categoryLabel).map(([k,v])=>{
      const t=permits.find(a=>a.rev===p.revision&&a.category===k)
      const label=t?.method==='manual'&&k==='education'?'学历当面核对':v
      return '<div><b>'+h(label)+'</b><small>'+h(permitStates[t?.state]||(k==='education'?'未发起':p.simulated?'模拟已授权 · 未实查':'仅模拟 · 未实查'))+'</small></div>'
    }).join('')+'</div>'
  }
  return {clear,seed,load,current,mount,exportRows,ballot,evidence,nav,switchDesk,listing,teamChecks}
})()
