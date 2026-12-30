/* Service tasks are project-specific. They never advance the five approval stages. */
(() => {
  'use strict';
  const templates = {
    diligence:['尽职调查','Due diligence'],registration:['注册公司','Company registration'],
    sample:['小试','Lab trial'],testing:['检测','Testing'],pilot:['中试','Pilot run'],
    industrial:['产业化','Scale-up'],demo:['Demo 验证','Demo validation'],contest:['参赛','Competition']
  };
  const errors={
    '请检查节点字段长度和格式':'Check field lengths and formatting.',
    '每个项目最多设置 32 个服务节点':'A project can have up to 32 service tasks.',
    '请检查服务节点内容':'Check the service tasks.',
    '节点来源无效或重复，请重新载入':'Invalid or duplicate task. Reopen the project.',
    '请检查服务节点名称和状态':'Check task names and status.',
    '请填写有效的节点日期':'Choose a valid due date.',
    '仅中心可编辑在办项目的服务节点':'Only center staff can edit tasks on open projects.',
    '项目已有更新，请重新载入后再保存':'This project changed. Reopen before editing.',
    '没有访问权限':'Access denied.'
  };
  const en=()=>document.documentElement.lang==='en';
  const h=v=>String(v??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const tr=(zh,eng)=>en()?eng:zh;
  const pair=(zh,eng)=>'<span class="ms-zh">'+h(zh)+'</span><span class="ms-en">'+h(eng)+'</span>';
  const day=()=>new Date(Date.now()+28800000).toISOString().slice(0,10);
  const closed=p=>['completed','stopped'].includes(p.status);
  const title=(name,key)=>Object.hasOwn(templates,key)&&templates[key][0]===name?pair(...templates[key]):h(name);
  const icon=name=>'<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+({
    up:'M4 12 10 6l6 6',down:'M4 8l6 6 6-6',remove:'M4 5h12M8 5V3h4v2M6 6l1 11h6l1-11',
    done:'m3 10 4 4 10-10',add:'M10 3v14M3 10h14',edit:'m3 13 10-10 4 4-10 10H3v-4ZM11 5l4 4'
  })[name]+'"/></svg>';

  // Render only the aggregate supplied by the already scoped project response.
  function badge(p) {
    const a=p?.milestones;
    if(!a?.total)return '';
    const next=!closed(p)&&a.next;
    return '<span data-no-i18n class="ms-badge"><span class="ms-stat">'+pair('服务','Tasks')+' '+
      Number(a.done)+'/'+Number(a.total)+'</span>'+
      (next?'<span class="ms-next">'+title(next,a.key)+'</span>':'')+
      (a.late&&!closed(p)?'<span class="ms-late">'+pair('有逾期','Overdue')+'</span>':'')+'</span>';
  }
  let active;
  function canLeave(){
    if(!active?.root.isConnected)return true;
    if(active.saving)return false;
    return !active.dirty||window.confirm(tr('服务节点尚未保存，放弃这些调整？','Discard unsaved service tasks?'));
  }
  window.addEventListener('beforeunload',e=>{
    if(active?.root.isConnected&&(active.dirty||active.saving)){e.preventDefault();e.returnValue='';}
  });

  async function mount(el,p,canEdit,api) {
    if(!el||!p)return;
    const state=active={root:el,saving:false,dirty:false};
    el.dataset.noI18n='';
    const valid=()=>el.isConnected&&state===active;
    const id=p.id;
    let saved=[], draft=null, editable=false, version=p.version, stale=false;
    const btn=(id,zh,eng,style='',extra='')=>'<button type="button" data-ms="'+id+'" class="'+style+'" '+extra+'>'+pair(zh,eng)+'</button>';
    const err=ex=>pair(ex.message,errors[ex.message]||window.I18n?.t(ex.message)||'Please try again.');
    const canWrite=()=>editable&&!closed(p)&&canEdit&&!stale;
    const itemIndex=list=>closed(p)?-1:list.findIndex(n=>!n.done);
    function readView(justSaved=false){
      state.dirty=false;
      draft=null;
      const at=itemIndex(saved), done=saved.filter(n=>n.done).length;
      const heading='<div class="ms-heading"><h2>'+pair('服务节点','Service tasks')+'</h2>'+
        (saved.length?'<span class="ms-ratio">'+done+' / '+saved.length+' '+pair('完成','done')+'</span>':'')+
        (canWrite()?'<button type="button" data-ms="edit" class="ms-text">'+icon(saved.length?'edit':'add')+
          (saved.length?pair('调整节点','Edit tasks'):pair('设置节点','Plan tasks'))+'</button>':'')+'</div>';
      const status=stale?'<p class="ms-late">'+pair('项目有更新，请重新打开后再操作。','Project updated. Reopen before editing.')+'</p>':
        justSaved?'<p class="ms-good" role="status">'+pair('已更新，项目方可以查看。','Saved and visible to the applicant.')+'</p>':'';
      if(!saved.length){
        el.innerHTML='<section class="paper ms-root">'+heading+status+'<p class="ms-sub">'+
          (canWrite()?pair('按本项目的实际需要，安排小试、检测或中试等服务。','Plan the lab trials, testing and pilot services this project needs.'):
            closed(p)?pair('本项目未设置服务节点。','This project had no service tasks.'):pair('中心安排服务后，可在这里查看进度。','Scheduled services will appear here.'))+'</p></section>';
        return;
      }
      const row=(n,i)=>{
        const current=i===at, overdue=!closed(p)&&!n.done&&n.due&&n.due<day();
        const time=n.done&&n.doneAt?n.doneAt.slice(0,10):n.due;
        return '<li class="ms-line '+(n.done?'ms-done':current?'ms-current':'')+'"'+(current?' aria-current="step"':'')+'>'+
          '<span class="ms-icon">'+(n.done?icon('done'):i+1)+'</span><div class="ms-body">'+
          '<div class="ms-name"><strong>'+title(n.title,n.key)+'</strong>'+
          (n.done?pair('已完成','Done'):current?pair('下一项','Next'):closed(p)?pair('未完成','Incomplete'):pair('待办','Pending'))+
          '</div>'+(n.note?'<p>'+h(n.note)+'</p>':'')+'</div>'+
          '<div class="ms-meta">'+(n.owner?'<span>'+h(n.owner)+'</span>':'')+
          (time?'<time datetime="'+h(time)+'" class="'+(overdue?'ms-late':'')+'">'+
            (n.done?pair('完成','Done'):overdue?pair('逾期','Overdue'):pair('截止','Due'))+' '+h(time)+'</time>':'')+
          '</div></li>';
      };
      const focus=at<0?saved.length-1:at;
      const current=saved[focus];
      const remaining=saved.map((n,i)=>i===focus?'':row(n,i)).join('');
      el.innerHTML='<section class="paper ms-root">'+heading+status+
        '<progress value="'+done+'" max="'+saved.length+'" aria-label="'+tr('已完成服务节点','Service tasks completed')+'"></progress>'+
        '<ol>'+row(current,focus)+'</ol>'+
        (saved.length>1?'<details><summary>'+pair('其余节点','Other tasks')+' · '+(saved.length-1)+'</summary><ol>'+remaining+'</ol></details>':'')+
        '</section>';
    }
    function moveButton(key,i,zh,eng,disabled=false){
      const name=tr(zh,eng)+' '+(i+1);
      return '<button type="button" class="ms-control" data-ms="'+key+'" title="'+name+'" aria-label="'+name+'"'+(disabled?' disabled':'')+'>'+icon(key)+'</button>';
    }
    function field(n,key,zh,eng,len){
      return '<label>'+pair(zh,eng)+'<input data-field="'+key+'" type="'+(key==='due'?'date':'text')+'" maxlength="'+len+
        '" value="'+h(n[key])+'"'+(key==='title'?' required':'')+'></label>';
    }
    function editor(focus=-1,target='title'){
      const full=draft.length>=32;
      el.innerHTML='<section class="paper ms-root ms-edit"><div class="ms-heading"><h2>'+pair('安排服务节点','Plan service tasks')+'</h2>'+
        '<span class="ms-ratio">'+draft.filter(a=>a.done).length+' / '+draft.length+' '+pair('完成','done')+'</span></div>'+
        '<p class="ms-sub">'+pair('首个未完成节点为下一项。保存后项目方可见，不改变五阶段进度。','The first unfinished task is next. Saved tasks are visible to the applicant and do not move the project to a new stage.')+'</p>'+
        '<ol>'+draft.map((n,i)=>'<li data-pos="'+i+'"><div class="ms-entry"><span class="ms-index">'+(i+1)+'</span>'+
          field(n,'title','节点名称','Task',80)+field(n,'owner','负责人','Owner',50)+field(n,'due','计划完成日','Due date',10)+
          '<label class="ms-check"><input data-field="done" type="checkbox" '+(n.done?'checked':'')+'>'+pair('完成','Done')+'</label>'+
          '<div class="ms-buttons">'+moveButton('up',i,'上移','Move up',!i)+moveButton('down',i,'下移','Move down',i===draft.length-1)+moveButton('remove',i,'移除','Remove')+'</div></div>'+
          '<details '+(n.note?'open':'')+'><summary>'+pair('给项目方的说明','Note for applicant')+'</summary>'+
          field(n,'note','说明（可选）','Note (optional)',240)+'</details></li>').join('')+'</ol>'+
          '<div class="ms-add"><label>'+pair('添加服务','Add a service')+'<select data-template '+(full?'disabled':'')+'>'+
            Object.entries(templates).map(([k,t])=>'<option value="'+k+'">'+tr(...t)+'</option>').join('')+
            '<option value="">'+tr('自定义','Custom')+'</option></select></label>'+
          btn('add','添加','Add','',full?'disabled':'')+btn('blank','自定义','Custom','ms-text',full?'disabled':'')+'</div>'+
          '<p role="alert" class="ms-late" hidden></p>'+
          '<div class="ms-actions">'+btn('cancel','取消','Cancel')+btn('save','保存节点','Save tasks','primary')+'</div></section>';
      const control=el.querySelector('[data-pos="'+focus+'"] [data-field="'+target+'"]');
      if(control){control.focus();if(control.type==='text')control.select();}
    }
    function dirty(){state.dirty=JSON.stringify(saved)!==JSON.stringify(draft);}
    function alertError(markup){
      const box=el.querySelector('[role=alert]');
      if(!box)return;
      box.hidden=false;
      box.innerHTML=markup;
      box.scrollIntoView({block:'nearest'});
    }
    async function load(){
      el.innerHTML='<p class="ms-sub" role="status">'+pair('正在读取服务节点…','Loading service tasks…')+'</p>';
      try{
        const r=p.initialNodes||await api('projects/nodes',{id});
        delete p.initialNodes;
        if(!valid())return;
        stale=r.version!==p.version;
        editable=r.editable;
        version=r.version;
        saved=r.nodes;
        readView();
      }catch(ex){
        if(valid())el.innerHTML='<div class="ms-root ms-late" role="alert">'+err(ex)+' '+btn('reload','重试','Retry')+'</div>';
      }
    }
    async function save(){
      if(!canWrite()||!draft||state.saving)return;
      for(const input of el.querySelectorAll('[data-field]')){
        if(!input.reportValidity())return;
        if(input.dataset.field==='title'&&!input.value.trim()){
          alertError(pair('请补全节点名称。','Enter a name for each task.'));input.focus();return;
        }
      }
      if(saved.length&&!draft.length&&!window.confirm(tr('清空本项目的所有服务节点？','Clear all service tasks for this project?')))return;
      state.saving=true;
      const panel=el.querySelector('.ms-edit');
      panel.inert=true;panel.setAttribute('aria-busy','true');
      try{
        const r=await api('projects/nodes',{id,version,nodes:draft});
        if(!valid())return;
        version=r.version;saved=r.nodes;
        Object.assign(p,{version,updatedAt:r.updatedAt,milestones:r.summary});
        if(r.event&&p.events)p.events.push(r.event);
        readView(true);
        const prior=document.querySelector('.project .ms-badge');
        if(prior)prior.outerHTML=badge(p);
        el.dispatchEvent(new CustomEvent('milestones:saved',{bubbles:true,detail:{id,version}}));
      }catch(ex){if(valid())alertError(err(ex));}
      finally{state.saving=false;panel.inert=false;panel.removeAttribute('aria-busy');}
    }
    el.oninput=event=>{
      const t=event.target;
      if(!draft||!t.dataset.field||state.saving)return;
      const n=draft[Number(t.closest('[data-pos]').dataset.pos)];
      const key=t.dataset.field;
      n[key]=key==='done'?t.checked:t.value;
      if(key==='title'&&templates[n.key]?.[0]!==t.value)n.key='';
      if(key==='done')el.querySelector('.ms-ratio').firstChild.data=draft.filter(a=>a.done).length+' / '+draft.length+' ';
      dirty();
    };
    el.onclick=event=>{
      const b=event.target.closest('[data-ms]');
      if(!b||!valid()||state.saving)return;
      const act=b.dataset.ms;
      if(act==='reload')return void load();
      if(!canWrite())return;
      if(act==='edit'){
        draft=saved.map(n=>({...n}));editor();return;
      }
      if(!draft)return;
      if(act==='cancel'){if(canLeave())readView();return;}
      if(act==='save')return void save();
      let i=Number(b.closest('[data-pos]')?.dataset.pos);
      if(act==='add'||act==='blank'){
        if(draft.length>=32)return;
        const key=act==='blank'?'':el.querySelector('[data-template]').value;
        draft.push({key,title:templates[key]?.[0]||'',owner:'',note:'',due:'',done:false});
        i=draft.length-1;
      }else if(act==='remove'){
        draft.splice(i,1);i=Math.min(i,draft.length-1);
      }else if(act==='up'||act==='down'){
        const j=i+(act==='up'?-1:1);
        if(!draft[j])return;
        [draft[i],draft[j]]=[draft[j],draft[i]];i=j;
      }else return;
      dirty();editor(i);
    };
    return load();
  }

  // Keep an in-progress form intact while switching the language.
  new MutationObserver(()=>{
    if(!active?.root.isConnected)return;
    const el=active.root;
    for(const opt of el.querySelectorAll('[data-template] option')){
      opt.textContent=opt.value?tr(...templates[opt.value]):tr('自定义','Custom');
    }
    const controls={up:['上移','Move up'],down:['下移','Move down'],remove:['移除','Remove']};
    for(const b of el.querySelectorAll('.ms-control')){
      const label=tr(...controls[b.dataset.ms])+' '+(Number(b.closest('[data-pos]').dataset.pos)+1);
      b.title=label;b.setAttribute('aria-label',label);
    }
  }).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
  window.MoyanNodes=Object.freeze({mount,badge,canLeave});
})();