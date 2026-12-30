'use strict';
window.MoyanScreen=(()=>{
  let epoch=0;
  const tr=(zh,en)=>I18n.en()?en:zh;
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'}[c]));
  const domains={nf:['纳滤','Nanofiltration'],uf:['超滤','Ultrafiltration'],water:['水处理','Water'],battery:['电池材料','Battery materials'],gas:['气体分离','Gas separation'],hydrogen:['制氢','Hydrogen'],electronics:['电子材料','Electronics'],acoustic:['声学材料','Acoustics'],packaging:['包装材料','Packaging'],other:['待确认领域','Unclassified']};
  const money=v=>typeof v==='number'&&isFinite(v)?new Intl.NumberFormat(I18n.en()?'en-US':'zh-CN',{maximumFractionDigits:2}).format(v):'—';
  const link=(url,label)=>/^https:\/\/[^\s]+$/i.test(url||'')?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">'+esc(label)+' ↗</a>':esc(label);
  const original=row=>row.id?'<button type="button" class="link" data-a="source" data-id="'+esc(row.id)+'" data-num="'+Number(row.page)+'">'+tr('第 '+row.page+' 页','p. '+row.page)+' ↗</button>':'';
  const names=(row)=>tr(row.label,row.en);
  function brief(x){
    const m=x.market;
    return ['TAM','SAM','SOM'].map(k=>k+' '+money(m[k.toLowerCase()])).join('  /  ')+' '+(m.unit||'');
  }
  const claim=d=>d.points===2?tr('含量化线索','Quantitative clue'):d.points?tr('有自述','Claim'):tr('待核','Unknown');
  const metric=d=>names(d)+' · '+claim(d)+(d.quote?'  '+d.quote+tr('  · 第 '+d.page+' 页','  · p. '+d.page):'');
  const interpretation=x=>x.model.text||(x.coverage<3?tr('线索偏少，保留跟进。先找一项在明确条件下可复验的技术指标。','Keep on the list. Seek one reproducible result with test conditions.'):tr('先核对样品、对照组与测试条件，再对照外部性能指标。','Check the samples, control group and test conditions before comparing performance.'));
  function pageNote(x,n){
    if(n.empty)return tr('未识别正文，请查原件。','Unreadable. Check the original page.');
    return n.labels.length?n.labels.map(i=>names(x.dims[i])).join(' · ')+tr('。请核对口径和原始记录。','. Check definitions and records.'):tr('未定位到关键指标，建议人工浏览。','No key metric detected. Review manually.');
  }
  function exportData(x,project){
    const m=x.market;
    return {title:project.title||tr('项目初筛','Initial review'),subtitle:tr('膜研项目 · 初筛工作底稿 · 供复核','Moyan · Screening draft for review')+'  '+new Date().toISOString().slice(0,10),
      visual:Exhibits.screen(x),sections:[
      ...Workpaper.exportRows(),...DD.exportRows(x),
      {title:tr('申报材料摘录','Application extracts'),rows:x.diligence?[]:x.dims.map(d=>({text:metric(d)}))},
      {title:tr('市场测算','Market sizing'),rows:[{text:brief(x)},{text:m.basis},...m.steps.map(r=>({text:[r.label,r.value,r.source].filter(Boolean).join(' · '),url:r.url})),{text:m.caveat}]},
      {title:tr('逐页批注','Page notes'),rows:x.notes.map(n=>({text:n.name+' · p.'+n.page+'   '+pageNote(x,n)}))},
      {title:tr('公开资料与基准','Public benchmarks'),rows:x.refs.map(r=>({text:r.title+' · '+tr(r.fact,r.en)+' '+(I18n.en()?'':r.use),url:r.url}))},
      {title:tr('海外论文题录','Research leads'),rows:x.papers.items.map(r=>({text:r.title+' · '+r.year+' · '+r.source,url:r.url}))}
    ].filter(row=>row.rows.length)};
  }
  function display(box,x,project,fill){
    const m=x.market, theme=tr(...domains[x.domain]);
    const note=tr(m.caveat||'',m.caveatEn||m.caveat||'');
    const front=tr(m.basis||'',m.basisEn||m.basis||'');
    const steps=m.steps.map(r=>'<li><b>'+esc(r.label)+'</b> '+esc(r.value)+' · '+link(r.url,r.id&&r.page?r.source.replace(/\s*· 第 \d+ 页$/,''):r.source||tr('待核','Check'))+' '+original(r)+'</li>').join('');
    const version=x.papers.status==='live'?tr('本次检索','Fresh search'):x.papers.status==='cache'?tr('近期缓存','Cached'):tr('未取得新题录','No fresh results');
    const fileNote=x.omittedFiles||x.notes.length<x.total?'<p>'+tr('批注展示前 160 页。','Notes cover up to 160 pages.')+'</p>':'';
    box.dataset.noI18n='';
    box.innerHTML='<section class="sc-result"><div class="sc-top"><div><small>'+tr('初筛工作底稿','SCREENING DRAFT')+' / '+esc(theme)+'</small><h3>'+tr(x.coverage+' 项有线索，'+(8-x.coverage)+' 项待核',x.coverage+' of 8 areas covered')+'</h3></div><button data-download type="button">'+tr('导出批注 PDF','Download PDF')+' ↓</button></div>'+
    '<p data-ai>'+esc(interpretation(x))+'</p><div class="sc-kpis">'+['TAM','SAM','SOM'].map((k,i)=>'<div><small>'+k+' · '+tr(['总需求','可服务','可获得'][i],['Total','Serviceable','Obtainable'][i])+'</small><strong>'+money(m[k.toLowerCase()])+'</strong></div>').join('')+'</div>'+
    '<div class="sc-info">'+esc(front)+' '+esc(m.unit)+' · '+esc(note)+'</div>'+
    '<details><summary>'+tr('测算过程与假设','Calculation and assumptions')+'</summary><ol>'+steps+'</ol>'+(m.low!=null?'<p>'+tr('敏感性区间','Sensitivity range')+' '+money(m.low)+' – '+money(m.high)+' '+esc(m.unit)+'</p>':'')+'</details>'+
    '<details><summary>'+tr('按维度查看原文','See evidence by dimension')+'</summary>'+
    '<p>'+tr('以下摘录仅用于定位，请核对原页。','These excerpts help locate source pages.')+'</p>'+x.dims.map(d=>'<div class="sc-line"><b>'+esc(names(d))+'</b> · '+claim(d)+' '+original(d)+'<br>'+esc(d.quote)+'</div>').join('')+'</details>'+
    '<details><summary>'+tr('逐页批注','Page notes')+' · '+x.notes.length+'</summary>'+fileNote+x.notes.map(n=>'<div class="sc-line">'+esc(n.name)+' '+original(n)+'<br>'+esc(pageNote(x,n))+'</div>').join('')+'</details>'+
    '<details><summary>'+tr('行业基准与海外资料','Benchmarks and papers')+' · '+(x.refs.length+x.papers.items.length)+'</summary><p>'+tr('资料库','Library')+' '+x.libraryCount+' · '+version+' '+esc(x.papers.at)+'</p>'+
    x.papers.items.map(r=>'<div class="sc-line">'+link(r.url,r.title)+'<br>'+esc(r.year)+' · '+esc(r.source)+'</div>').join('')+x.refs.map(r=>'<div class="sc-line">'+link(r.url,r.title)+' · '+esc(r.year||'—')+'<p>'+esc(tr(r.fact,r.en))+'</p><small>'+esc(I18n.en()?'':r.use)+'</small></div>').join('')+'</details></section>';
    if(x.diligence){
      DD.mount(box,x,original,link)
      box.querySelector('.sc-top h3').textContent=tr('初筛尽调与分级建议','Screening and risks')
    }else{
      const fold=document.createElement('details')
      fold.className='paper dd-intake'
      fold.innerHTML='<summary>'+tr('已解析 '+x.total+' 页 · 核对提取内容和市场测算','Parsed '+x.total+' pages · Check figures and sources')+'</summary>'
      fold.append(box.querySelector('.sc-result'))
      box.append(fold)
      box.querySelector('.sc-top small').textContent=tr('申报资料预读','Application preview')
    }
    const chart=document.createElement('div');
    const start=box.querySelector('.dd-hero')||box.querySelector('.sc-top');
    start.after(chart);
    Exhibits.render(chart,Exhibits.screen(x),row=>esc(row.name||'')+' '+original(row));
    const model=box.querySelector('[data-ai]');
    const update=()=>{
      model.textContent=(x.model.state==='running'?tr('正在比对材料… ','Reviewing… '):x.model.text?tr('初筛意见 · ','Review · '):tr('材料预读 · ','Local review · '))+interpretation(x)
    };
    update();
    box.querySelector('[data-download]').onclick=async e=>{
      e.preventDefault();
      const b=e.currentTarget; b.disabled=true;const label=b.textContent;
      try{
        b.textContent=tr('正在排版…','Preparing PDF…');
        const blob=await ScreenPDF.create(exportData(x,project));
        if(!box.isConnected||p?.id!==project.id)return;
        if(document.querySelector('#new')){say('项目已更新，请查看最新版本后导出。');return}
        const url=URL.createObjectURL(blob),a=document.createElement('a');
        a.href=url;a.download='Moyan-'+project.id+'.pdf';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
      }catch(err){say(tr('生成失败，请重试','PDF generation failed'))}
      finally{b.disabled=false;b.textContent=label}
    };
    return update
  }
  function clear(){epoch++;const e=document.querySelector('#screening');if(e)e.replaceChildren()}
  async function load(project,first){
    const el=document.querySelector('#screening');if(!el)return;
    const version=++epoch;
    const valid=()=>version===epoch&&el.isConnected&&p?.id===project.id;
    el.innerHTML='<div class="sc-wait"><progress></progress>'+tr('正在核对 BP 页码、海外研究与市场口径…','Reviewing pages, international studies and market assumptions…')+'</div>';
    try{
      const data=await api('projects/screen',{id:project.id,first});
      if(!valid())return;
      if(data.projectVersion!=null&&data.projectVersion!==project.version)markProjectUpdated();
      const update=display(el,data,project,first);
      const field=document.querySelector('#edit [name="marketPlan"]');
      const previous=field?.value.trim()||'';
      const estimate=[tr('初筛估算，待核对','Preliminary estimates'),brief(data),data.market.basis,data.market.caveat].filter(Boolean).join('\n');
      const next=[previous,estimate].filter(Boolean).join('\n\n');
      if(first&&field&&!/\bTAM\b/i.test(previous)&&next.length<=4000&&data.market.tam!=null&&!busy&&!dirty&&!dialog.open){
        field.value=next;
        dirty=true;await save();if(valid())say(tr('市场估算已填入草稿，可修改。','Market estimates saved to the draft.'))
      }
      for(let n=0;valid()&&data.model.state==='running'&&n<6;n++){
        await new Promise(r=>setTimeout(r,3500));if(!valid())return;
        const res=await api('projects/screen',{id:project.id});if(!valid())return;
        data.model=res.model;update()
      }
    }catch(e){
      if(!valid())return;
      if(el.querySelector('.sc-result')){say(e.message);return}
      el.innerHTML='<div class="sc-wait">'+esc(e.message)+' <button type="button">'+tr('重新核对','Retry')+'</button></div>';
      el.querySelector('button').onclick=()=>load(project,false)
    }
  }
  return {load,clear};
})()
