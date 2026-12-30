/* Staff-only research alerts. All notification history and read state live on the server. */
window.ResearchInbox=(()=>{
  'use strict';
  let state=null;
  const pending=x=>x.phase==='queued'||x.phase==='running';
  const failed=x=>['failed','error','interrupted','cancelled'].includes(x.phase);
  const label=x=>pending(x)?(x.phase==='queued'?'排队中':'深研中'):failed(x)?'深研中断':x.phase==='partial'?'部分完成':'深研完成';
  const pct=x=>Math.max(0,Math.min(100,Math.round(Number(x.notice?.pct)||0)));
  const count=x=>Math.max(0,Number(x.notice?.captured)||0);
  const actor=()=>typeof u!=='undefined' && u?.role==='staff' && !(typeof invalidated!=='undefined'&&invalidated) ? u.id : null;
  const live=s=>s===state && !!s && actor()===s.actor;
  const glyph=(d)=>'<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+d+'"/></svg>';
  const bell=glyph('M5 9a7 7 0 0 1 14 0c0 6 2 6 2 8H3c0-2 2-2 2-8M10 20a2.4 2.4 0 0 0 4 0');
  const close=glyph('M6 6l12 12M6 18L18 6');
  const arrow=glyph('M4 12h16m-6-6 6 6-6 6');
  const envelope=glyph('M3 5h18v14H3zM3 6l9 7 9-7');
  const button=(op,content,name)=>'<button type="button" data-ri="'+op+'" aria-label="'+name+'" title="'+name+'">'+content+'</button>';
  const set=(el,txt)=>{if(el.textContent!==txt)el.textContent=txt};
  const noticeText=x=>x.summary||x.notice?.message||'';
  const updated=x=>x.updated?stamp(Number(x.updated)):'';

  function restoreTitle(s){
    if(s.title && document.title===s.title)document.title=s.base;
    s.title='';
  }
  function clear(){
    const s=state;
    if(!s)return;
    state=null;
    clearTimeout(s.timer);
    s.events.abort();
    s.cancelJump?.();
    s.mailSeq++;
    s.bell?.remove();
    s.box.remove();
    s.pill.remove();
    s.alerts.forEach(n=>n.close());
    restoreTitle(s);
  }
  async function permission(){
    const s=state;
    if(!live(s))return 'unavailable';
    if(!window.isSecureContext||!('Notification' in window)||typeof Notification.requestPermission!=='function'){
      say('此浏览器或连接不支持桌面通知。消息仍会保存在收件箱。');
      return 'unavailable';
    }
    try{
      const result=Notification.permission==='default'?await Notification.requestPermission():Notification.permission;
      if(live(s))say(result==='granted'?'桌面通知已开启。请保留一个工作台标签页。':
        result==='denied'?'通知已被浏览器阻止，可在网站权限中重新开启。':'未开启桌面通知。消息仍会保存在收件箱。');
      return result;
    }catch{
      if(live(s))say('此设备暂时无法开启桌面通知。消息仍会保存在收件箱。');
      return 'unavailable';
    }
  }
  function announce(s,x){
    if(!x.notify||x.read||pending(x)||s.sent.has(x.job))return;
    s.sent.add(x.job);
    if(!('Notification' in window)||Notification.permission!=='granted')return;
    try{
      const n=new Notification('膜研 · '+label(x),{
        body:x.title,tag:'moyan-research-'+s.actor+'-'+x.job,icon:'/mark.svg'
      });
      s.alerts.set(x.job,n);
      n.onclick=()=>{
        n.close();
        if(!live(s))return;
        window.focus();
        jump(s,x.job);
      };
      n.onclose=()=>s.alerts.delete(x.job);
    }catch{/* Some mobile browsers expose Notification but require a service worker. */}
  }
  function hideMail(s){
    s.mailSeq++;
    s.preview.hidden=true;
    s.preview.querySelector('pre').textContent='';
    s.list.hidden=false;
    s.back.hidden=true;
    s.heading.textContent='深研收件箱';
    s.mailJob=null;
  }
  function show(s,open,returnFocus=false){
    s.box.hidden=!open;
    s.bell?.setAttribute('aria-expanded',String(open));
    if(open){
      s.list.scrollTop=0;
      refresh();
    }else hideMail(s);
    if(returnFocus)s.bell?.focus({preventScroll:true});
  }
  async function preview(s,job){
    const x=s.items.find(x=>x.job===job);
    if(!x?.mail)return;
    const seq=++s.mailSeq;
    s.mailJob=job;
    s.list.hidden=true;
    s.back.hidden=false;
    s.preview.hidden=false;
    s.heading.textContent='通知邮件原件';
    const pre=s.preview.querySelector('pre');
    pre.textContent='正在读取原件…';
    s.preview.querySelector('strong').textContent=x.title;
    s.preview.querySelector('small').textContent=x.mail;
    s.back.focus({preventScroll:true});
    try{
      const result=await api('projects/deepmail',{job});
      if(live(s)&&seq===s.mailSeq){
        pre.textContent=result.text||'邮件原件暂时不可用。';
        pre.scrollTop=0;
        if(result.text)mark(s,job);
      }
    }catch{
      if(live(s)&&seq===s.mailSeq)pre.textContent='邮件原件暂时无法读取，请返回后重试。';
    }
  }
  async function mark(s,job){
    const x=s.items.find(x=>x.job===job);
    if(!live(s)||!x||x.read||pending(x)||s.reading.has(job))return;
    s.reading.add(job);
    try{
      await api('projects/deepread',{job});
      if(!live(s))return;
      s.readSeq++;
      s.items.forEach(x=>{if(x.job===job)x.read=true});
      render(s);
    }catch{
      if(live(s))say('已打开内容，未读状态暂未更新。');
    }finally{s.reading.delete(job)}
  }
  function progress(s,id){
    // The review desk can arrive after the project shell. Never click into a different project.
    const found=()=>{
      if(!live(s)||p?.id!==id)return true;
      if(document.querySelector('main .rv-monitor'))return true;
      const b=document.querySelector('main [data-rv="progress"]');
      if(!b)return false;
      b.click();return true;
    };
    if(found())return;
    const watcher=new MutationObserver(()=>{if(found())stop()});
    const timer=setTimeout(()=>stop(),5000);
    const stop=()=>{
      clearTimeout(timer);
      watcher.disconnect();
      document.removeEventListener('pointerdown',stop);
      if(s.cancelJump===stop)s.cancelJump=null;
    };
    s.cancelJump=stop;
    watcher.observe(document.querySelector('main'),{childList:true,subtree:true});
    document.addEventListener('pointerdown',stop,{once:true,signal:s.events.signal});
  }
  async function jump(s,job){
    const x=s.items.find(x=>x.job===job);
    if(!live(s)||!x||s.jumping||!safeLeave())return;
    s.jumping=true;
    s.cancelJump?.();
    show(s,false);
    try{
      await openProject(x.id,'overview');
      if(!live(s)||p?.id!==x.id)return;
      progress(s,x.id);
      mark(s,job);
    }catch{
      if(live(s))say('暂时无法打开项目，请检查权限或稍后重试。');
    }finally{s.jumping=false}
  }
  function record(x){
    const row=document.createElement('li');
    row.dataset.job=x.job;
    row.innerHTML='<div class="ri-line"><b></b><time></time></div>'+
      '<button type="button" data-ri="open"><span></span>'+arrow+'</button><p></p>'+
      '<div class="ri-post"><small></small>'+button('mail',envelope+'预览原件','预览邮件原件')+'</div>';
    return row;
  }
  function updateRow(row,x){
    row.dataset.status=pending(x)?'active':failed(x)||x.phase==='partial'?'warning':'ready';
    row.classList.toggle('ri-unread',!x.read&&!pending(x));
    set(row.querySelector('b'),label(x)+(pending(x)?' · '+pct(x)+'%':''));
    set(row.querySelector('time'),updated(x));
    set(row.querySelector('[data-ri="open"] span'),x.title);
    const note=pending(x)?'已归档 '+count(x)+' 份资料'+(x.notice?.message?' · '+x.notice.message:''):noticeText(x);
    set(row.querySelector('p'),note);
    row.querySelector('p').hidden=!note;
    row.querySelector('.ri-post').hidden=!x.mail;
    set(row.querySelector('small'),x.mail||'');
  }
  function render(s){
    if(!live(s))return;
    const active=s.items.filter(pending);
    const unread=s.items.filter(x=>!x.read&&!pending(x));
    const head=unread.find(x=>x.notify);
    if(head){
      if(!s.title||document.title!==s.title)s.base=document.title;
      s.title=(failed(head)?'⚠️ ':head.phase==='partial'?'◐ ':'✅ ')+'['+label(head)+'] '+head.title;
      if(document.title!==s.title)document.title=s.title;
    }else restoreTitle(s);
    s.alerts.forEach((n,job)=>{if(!unread.some(x=>x.job===job)){n.close();s.alerts.delete(job)}});
    if(s.mailJob&&!s.items.some(x=>x.job===s.mailJob&&x.mail))hideMail(s);
    const title='深研收件箱'+(unread.length?'，'+unread.length+' 条未读':'');
    s.bell.setAttribute('aria-label',title);
    s.bell.title=title;
    const badge=s.bell.querySelector('b');
    badge.hidden=!unread.length;
    set(badge,unread.length>99?'99+':String(unread.length));
    set(s.total,unread.length?'未读 '+unread.length:active.length?active.length+' 项进行中':'');
    const task=active.find(x=>!(typeof p!=='undefined'&&p?.id===x.id&&document.querySelector('main .rv-monitor')));
    s.pill.hidden=!task;
    if(task){
      s.pill.dataset.job=task.job;
      s.pill.title='查看进度 · '+task.title;
      set(s.pill.querySelector('strong'),task.title);
      set(s.pill.querySelector('b'),label(task)+' '+pct(task)+'%');
      set(s.pill.querySelector('small'),(s.offline?'连接中断 · 上次':'已归档')+' '+count(task)+' 份资料'+(active.length>1?' · 共 '+active.length+' 项':''));
    }
    // Update in place so polling never resets keyboard focus or the reader's scroll.
    const existing=new Map(Array.from(s.list.children).map(el=>[el.dataset.job,el]));
    const before=s.list.firstElementChild;
    for(const x of s.items){
      const row=existing.get(x.job)||record(x);
      existing.delete(x.job);
      updateRow(row,x);
      if(!row.isConnected)s.list.insertBefore(row,before);
    }
    existing.forEach(el=>el.remove());
    s.status.hidden=!!s.items.length&&!s.offline;
    set(s.status,s.offline?'暂时无法同步，恢复连接后会自动重试。':s.loaded?'还没有深研消息。':'正在同步…');
  }
  async function poll(s){
    if(!live(s)){if(s===state)clear();return}
    if(s.busy){s.again=true;return}
    clearTimeout(s.timer);
    s.busy=true;
    const seq=s.readSeq;
    try{
      const {items}=await api('projects/deepinbox');
      if(!live(s))return;
      if(seq!==s.readSeq){s.again=true;return}
      if(!Array.isArray(items))throw Error();
      const before=new Map(s.items.map(x=>[x.job,x.phase]));
      s.items=items.filter(x=>x?.job&&x.id).sort((a,b)=>b.updated-a.updated);
      if(s.loaded){
        for(const x of s.items){
          if(before.get(x.job)!==x.phase)announce(s,x);
        }
      }
      s.loaded=true;s.offline=false;render(s);
    }catch(ex){
      if(live(s)){
        if(!ex?.transient)s.items=[];
        s.offline=true;render(s);
      }
    }finally{
      s.busy=false;
      if(live(s)){
        const delay=s.again?0:s.offline?10000:s.items.some(pending)?2500:!s.box.hidden?10000:20000;
        s.again=false;
        s.timer=setTimeout(()=>poll(s),delay);
      }else if(s===state)clear();
    }
  }
  function refresh(){if(live(state))poll(state)}
  function create(id){
    const s={actor:id,events:new AbortController(),alerts:new Map(),sent:new Set(),reading:new Set(),
      base:document.title,title:'',items:[],mailSeq:0,readSeq:0,loaded:false,offline:false};
    const signal=s.events.signal;
    const box=document.createElement('section');
    box.id='ri-inbox';box.hidden=true;box.setAttribute('aria-label','深研收件箱');
    box.innerHTML='<div class="ri-head">'+button('back','返回','返回收件箱')+'<strong>深研收件箱</strong><span></span>'+button('close',close,'关闭收件箱')+'</div>'+
      '<div class="ri-status" role="status">正在同步…</div><ul></ul>'+
      '<div class="ri-preview" hidden><strong></strong><small></small><pre tabindex="0" aria-label="邮件原件纯文本"></pre></div>';
    Object.assign(s,{box,heading:box.querySelector('strong'),total:box.querySelector('.ri-head span'),list:box.querySelector('ul'),
      status:box.querySelector('.ri-status'),preview:box.querySelector('.ri-preview'),back:box.querySelector('[data-ri="back"]')});
    s.back.hidden=true;
    const pill=document.createElement('button');
    pill.type='button';pill.id='ri-running';pill.hidden=true;
    pill.innerHTML='<i aria-hidden="true"></i><span><strong></strong><small></small></span><b></b>';
    pill.onclick=()=>jump(s,pill.dataset.job);
    s.pill=pill;
    document.body.append(box,pill);
    box.onclick=e=>{
      const b=e.target.closest('[data-ri]');
      if(!b||!live(s))return;
      const job=b.closest('li')?.dataset.job;
      if(b.dataset.ri==='close')show(s,false,true);
      if(b.dataset.ri==='back'){
        const prev=s.mailJob;
        hideMail(s);
        Array.from(s.list.children).find(el=>el.dataset.job===prev)?.querySelector('[data-ri="mail"]')?.focus({preventScroll:true});
      }
      if(b.dataset.ri==='open')jump(s,job);
      if(b.dataset.ri==='mail')preview(s,job);
    };
    document.addEventListener('pointerdown',e=>{
      if(!box.hidden&&!box.contains(e.target)&&!s.bell?.contains(e.target))show(s,false);
    },{signal,capture:true});
    document.addEventListener('keydown',e=>{
      if(e.key==='Escape'&&!box.hidden){
        e.preventDefault();e.stopPropagation();
        if(s.mailJob)s.back.click();else show(s,false,true);
      }
    },{signal,capture:true});
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()},{signal});
    window.addEventListener('pagehide',clear,{signal});
    return s;
  }
  function mount(){
    const id=actor(),slot=document.querySelector('body > header .account');
    if(!id||!slot){clear();return}
    if(state&&state.actor!==id)clear();
    const fresh=!state;
    const s=state||(state=create(id));
    if(!s.bell?.isConnected){
      const b=document.createElement('button');
      b.type='button';b.id='ri-bell';b.setAttribute('aria-controls',s.box.id);
      b.setAttribute('aria-expanded',String(!s.box.hidden));
      b.innerHTML=bell+'<b hidden></b>';
      b.onclick=e=>{
        if(!live(s))return;
        show(s,s.box.hidden);
        if(!s.box.hidden&&!e.detail)s.box.querySelector('[data-ri="close"]').focus({preventScroll:true});
      };
      s.bell=b;slot.prepend(b);
    }
    render(s);
    if(fresh)refresh();
  }
  return {mount,clear,permission,refresh};
})();
