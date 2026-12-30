/* Session-only review scenarios. Keep business text and actor names out of storage. */
(() => {
  'use strict';
  const listeners=new WeakMap();
  let serial=0;
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const tr=(zh,en)=>'<span class="mb-cn">'+zh+'</span><span class="mb-en">'+en+'</span>';
  const sum=a=>a.reduce((total,n)=>total+n,0);
  const valid=(n,max=100)=>Number.isFinite(n)&&n>=0&&n<=max;
  const urlFor=raw=>{
    try{
      const url=new URL(raw);
      if(/^https?:$/.test(url.protocol)&&!url.username&&!url.password)return url.href;
    }catch{}
    return '';
  };
  // Compact namespace only. Access control remains the responsibility of the host.
  function token(text){
    let a=2166136261,b=1234567;
    for(let i=0;i<text.length;i++){
      const n=text.charCodeAt(i);
      a=Math.imul(a^n,16777619);
      b=Math.imul(b^n,2246822519);
    }
    return (a>>>0).toString(36)+'-'+(b>>>0).toString(36);
  }
  function mount(el,model,changed,actor){
    const dims=model.dimensions,groups=model.groups,items=groups.flatMap(g=>g.items);
    const id=String((typeof actor==='object'?actor?.id:actor)??'').trim();
    const version=token(JSON.stringify([dims.map(d=>[d.label,d.weight]),model.thresholds,items.map(i=>[i.id,i.factor,i.editable])]));
    const key=id?'moyan.bench.v1.'+token(id)+'.'+version:'';
    const root=document.createElement('details');
    root.className='mb-bench';
    const detached='mb-detached-'+(++serial);
    const fields=' form="'+detached+'" autocomplete="off"';
    const benchMap=()=>({weights:dims.map(d=>Number(d.weight)),thresholds:{A:Number(model.thresholds.A),B:Number(model.thresholds.B)},factors:items.map(i=>Number(i.factor))});
    let state=benchMap(),persistent=!!key;
    function restore(saved){
      const next=benchMap();
      if(saved?.weights?.length===dims.length&&Array.isArray(saved.weights)&&saved.weights.every(n=>valid(n))&&sum(saved.weights)>0)next.weights=saved.weights.slice();
      const t=saved?.thresholds;
      if(valid(t?.A)&&valid(t?.B)&&t.A>t.B)next.thresholds={A:t.A,B:t.B};
      items.forEach((item,i)=>{
        if(item.editable===true&&valid(saved?.factors?.[i],1))next.factors[i]=saved.factors[i];
      });
      return next;
    }
    if(key)try{state=restore(JSON.parse(sessionStorage.getItem(key)))}catch{persistent=false}
    const field=(kind,index,label,value,max=100)=>'<label class="mb-number">'+label+'<input type="number" min="0" max="'+max+'" step="any" data-kind="'+kind+'" data-index="'+index+'" value="'+esc(value)+'"'+fields+'></label>';
    const heading=(title,tail='')=>'<summary><b>'+title+'</b><small>'+tail+'</small></summary>';
    const thresholds=tr('评级阈值','Rating thresholds');
    let pos=0;
    root.innerHTML=heading(tr('评分标准与情景参数','Scoring criteria & scenarios'),'<span data-summary></span>')+
      '<div class="mb-content"><p>'+tr('权重、阈值与系数仅用于情景模拟，并非官方公布的数值。调整不会改动原始资料。','Weights, cutoffs and factors illustrate a scenario. They are not official figures from the references. Source material stays unchanged.')+'</p>'+
      '<div class="mb-tools"><label>'+tr('查找标准或依据','Find criteria or sources')+'<input type="search" data-find'+fields+'></label><button type="button" data-reset>'+tr('恢复默认','Reset defaults')+'</button></div>'+
      '<small data-message role="status"></small>'+
      '<details data-block="t">'+heading(thresholds,'0–100')+'<div class="mb-pair">'+['A','B'].map(k=>field('thresholds',k,k+' ≥',state.thresholds[k])).join('')+'</div><p data-cut></p></details>'+
      '<details data-block="w">'+heading(tr('维度权重与五档标准','Weights & five scoring bands'),tr('归一化','Normalized')+' 100%')+
      '<p>'+tr('调整原始权重，右侧显示其占总权重的比例。展开每项查看五档标准。','Set the raw weight. The percentage shows its share of the total. Expand a criterion to see all five bands.')+'</p>'+
      dims.map((d,i)=>'<div data-dim class="mb-dim"><div class="mb-pair">'+field('weights',i,esc(d.label),state.weights[i])+'<strong data-share></strong></div><details>'+heading(tr('五档标准','Five bands'))+'<ol>'+d.bands.map(s=>'<li>'+esc(s)+'</li>').join('')+'</ol></details></div>').join('')+'</details>'+
      groups.map(g=>{
        const url=urlFor(g.url);
        const source=esc(g.source)||tr('查阅依据','Reference');
        return '<details data-block="g">'+heading(esc(g.title),String(g.items.length))+
          '<div class="mb-source">'+(url?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">'+source+' ↗</a>':source)+'</div>'+
          g.items.map(item=>{
            const i=pos++;
            return '<div class="mb-item" data-item>'+(item.editable===true?field('factors',i,esc(item.label),state.factors[i],1):
              '<div class="mb-pair"><b>'+esc(item.label)+'</b><small>'+tr('固定','Fixed')+' · '+esc(item.factor)+'</small></div>')+
              (item.note?'<p>'+esc(item.note)+'</p>':'')+'</div>';
          }).join('')+'</details>';
      }).join('')+'<p data-empty hidden>'+tr('没有匹配项，请更换关键词。','No matches. Try a different term.')+'</p></div>';
    const $=selector=>root.querySelector(selector);
    const all=selector=>Array.from(root.querySelectorAll(selector));
    const inputs=all('[data-kind]'),shares=all('[data-share]'),blocks=all('[data-block]');
    const notice=$('[data-message]');
    const hint=()=>persistent?tr('仅本账号当前会话有效，系数范围 0–1。','Current account and session only. Factors range from 0 to 1.'):tr('仅当前面板有效，系数范围 0–1。','This panel only. Factors range from 0 to 1.');
    function paint(updateFields=false){
      if(updateFields)inputs.forEach(input=>{
        input.value=state[input.dataset.kind][input.dataset.index];
        input.removeAttribute('aria-invalid');
      });
      const total=sum(state.weights);
      const tenths=state.weights.map(n=>n/total*1000);
      const normalized=tenths.map(Math.floor);
      const rank=tenths.map((v,i)=>i).sort((i,j)=>(tenths[j]-normalized[j])-(tenths[i]-normalized[i]));
      for(let i=0;i<1000-sum(normalized);i++)normalized[rank[i]]++;
      shares.forEach((node,i)=>node.textContent=(normalized[i]/10).toFixed(1)+'%');
      const {A,B}=state.thresholds;
      $('[data-summary]').textContent='A ≥ '+A+' · B ≥ '+B;
      $('[data-cut]').innerHTML='A ≥ '+A+'　B ('+B+' ≤ '+tr('分数','score')+' &lt; '+A+')　C &lt; '+B;
      notice.innerHTML=hint();
    }
    function notify(){
      changed?.({weights:state.weights.slice(),thresholds:{...state.thresholds},factors:Object.fromEntries(items.map((item,i)=>[item.id,state.factors[i]]))});
    }
    listeners.set(root,{key,accept(snapshot){
      state=restore(snapshot);paint(true);notify();
    }});
    function commit(reset=false){
      if(key)try{
        if(reset)sessionStorage.removeItem(key);
        else sessionStorage.setItem(key,JSON.stringify(state));
        persistent=true;
      }catch{persistent=false}
      paint(reset);
      const snapshot=state;
      if(key)document.querySelectorAll('.mb-bench').forEach(other=>{
        const listener=listeners.get(other);
        if(other!==root&&listener?.key===key)listener.accept(snapshot);
      });
      notify();
    }
    function edit(input){
      const {kind,index}=input.dataset,n=input.valueAsNumber;
      if(!inputs.includes(input))return;
      if(kind==='factors'&&items[index]?.editable!==true)return;
      if(kind==='thresholds'&&!['A','B'].includes(index))return;
      if(kind==='weights'&&!dims[index])return;
      if(!['weights','factors','thresholds'].includes(kind))return;
      let ok=valid(n,kind==='factors'?1:100);
      if(kind==='thresholds')ok=ok&&(index==='A'?n>state.thresholds.B:n<state.thresholds.A);
      if(kind==='weights')ok=ok&&(n>0||state.weights.some((v,i)=>i!==Number(index)&&v>0));
      if(!ok){
        input.setAttribute('aria-invalid','true');
        notice.innerHTML=kind==='thresholds'?tr('需满足 0 ≤ B < A ≤ 100。','Use 0 ≤ B < A ≤ 100.'):kind==='weights'?tr('权重为 0–100，至少一项大于零。','Use 0–100 with at least one positive weight.'):tr('系数须在 0 到 1 之间。','Use a value between 0 and 1.');
        return;
      }
      input.removeAttribute('aria-invalid');
      if(state[kind][index]===n){notice.innerHTML=hint();return}
      state[kind][index]=n;
      commit();
    }
    let beforeSearch;
    function filter(){
      const term=$('[data-find]').value.toLowerCase().trim();
      const has=arg=>String(arg??'').toLowerCase().includes(term);
      if(term&&!beforeSearch)beforeSearch=all('details').map(node=>[node,node.open]);
      const matchT=has('评级 阈值 分数 threshold rating A B C');
      blocks[0].hidden=!matchT;
      const hitW=has('权重 五档 维度 标准 weight score bands');
      const rows=all('[data-dim]');
      rows.forEach((row,i)=>{
        const d=dims[i];
        row.hidden=!(hitW||has(d.label)||d.bands.some(has));
        if(term&&!row.hidden)row.querySelector('details').open=true;
      });
      blocks[1].hidden=rows.every(row=>row.hidden);
      groups.forEach((g,i)=>{
        const block=blocks[i+2],hit=has(g.title)||has(g.source)||has(g.url);
        const children=Array.from(block.querySelectorAll('[data-item]'));
        children.forEach((row,j)=>row.hidden=!(hit||has(g.items[j].label)||has(g.items[j].note)));
        block.hidden=!hit&&children.every(row=>row.hidden);
      });
      if(term)blocks.forEach(node=>node.open=!node.hidden);
      else if(beforeSearch){beforeSearch.forEach(([node,open])=>node.open=open);beforeSearch=null}
      $('[data-empty]').hidden=blocks.some(node=>!node.hidden);
    }
    root.addEventListener('input',e=>{
      if(e.target.matches('[data-find]'))filter();
      else if(e.target.matches('[data-kind]'))edit(e.target);
    });
    root.addEventListener('change',e=>{
      if(e.target.matches('[data-kind]'))edit(e.target);
    });
    root.addEventListener('focusout',e=>{
      const input=e.target;
      if(input.matches('[data-kind][aria-invalid]')){
        input.value=state[input.dataset.kind][input.dataset.index];
        input.removeAttribute('aria-invalid');
        notice.innerHTML=tr('无效输入未采用，已保留上次有效值。','Invalid input ignored. Last valid value retained.');
      }
    });
    root.addEventListener('keydown',e=>{
      if(e.key==='Enter'&&e.target.matches('input')&&!e.isComposing){e.preventDefault();e.stopPropagation()}
    });
    $('[data-reset]').addEventListener('click',()=>{
      state=benchMap();$('[data-find]').value='';filter();commit(true);
      notice.innerHTML=tr('已恢复默认值。','Defaults restored. ')+hint();
    });
    el.replaceChildren(root);
    paint();notify();
  }
  window.MoyanBench={mount};
})();
