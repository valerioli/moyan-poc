/* Shared chart data and geometry. Keep absent evidence distinct from a recorded zero. */
'use strict';
window.Exhibits=(()=>{
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const n=v=>v==null?'—':String(Number(Number(v).toFixed(2)));
 const pad=i=>String(i+1).padStart(2,'0');
 const short=['团队','技术','验证','工程','产权','客户','市场','经济'];
 const tags={innovation:'创新',feasibility:'可行性',market:'市场',team:'团队',need:'必要性',maturity:'成熟度',engineering:'工程化',customers:'客户',economics:'经济性',organization:'组织',compliance:'合规'};
 const cap=(r,m)=>r==null?null:Math.min(1,Math.max(0,r/m));
 const sourceName=e=>e?(e.name||'申报原件')+(e.page?' · 第 '+e.page+' 页':''):'';
 const lineName=(item)=>item.raw==null?'待核':item.note||n(item.raw)+' / '+item.max;
 const detailNote=stage=>stage?'内圈为申报表述，外圈为原件线索。空心点表示待核。':'内圈为文字线索，外圈为含数值的线索。空心点表示待核。';
 function profiles(axes,stage){
   return (axes||[]).map(a=>{
     const e=a.source;
     const outer=e&&(stage?!String(e.id).startsWith('form:'):/\d/.test(e.quote));
     return {label:a.label,tag:a.label,source:e,raw:e?(outer?2:1):null,max:2,note:!e?'待核':stage?(outer?'原件':'申报'):(outer?'含数值':'文字')};
   })
 }
 const scoringLegend='图形最小半径 10%，空心为待补。计分以表中原值为准。';
 function scoreband(r){
   const b=r?.displayScore;
   if(!b)return '';
   const pending=r.items.filter(d=>d.points==null);
   const supplement=b.gap?'<div class="ex-parts"><span>已有依据 <b>'+n(b.low)+'</b> 分</span><span>补证最多再得 <b>'+n(b.gap)+'</b> 分</span></div>':'<div class="ex-parts">'+esc(b.note)+'</div>';
   return '<section class="ex-total" aria-label="加权总分"><div class="ex-mark"><span>'+esc(b.label)+'</span><strong>'+n(b.low)+(b.gap?'–'+n(b.high):'')+'<small> / 100</small></strong></div>'+
     '<div class="ex-split">'+supplement+'<div class="ex-meter" aria-hidden="true"><i style="width:'+b.low+'%"></i><i style="width:'+b.gap+'%"></i></div></div></section>'+
     (pending.length&&b.gap?'<div class="ex-how">待补计分项　'+pending.map(row=>esc(row.label)+' '+n(row.weight)+' 分').join('　·　')+'<small>上限假设缺项补齐后均获满分，已有项保持不变，最终以合评为准。</small></div>':'')
 }
 function report(x){
   const r=x?.rubric;
   if(!r||r.items.length<3)return null;
   const items=r.items.map(d=>({...d,tag:tags[d.key],max:10,axes:profiles(d.profile,true)}));
   const open=items.filter(d=>d.raw==null);
   const biggest=items.filter(d=>d.raw!=null).sort((a,b)=>b.weight-b.points-(a.weight-a.points))[0];
   const finding=open.length?open[0].label+'等 '+open.length+' 项待核':biggest&&biggest.points<biggest.weight?'优先复核'+biggest.label:'各维度已有评分依据';
   return {items,type:'stage',flow:x.flow,title:'分轨初筛',unit:'单项评分',headline:open.length===1?open[0].label+'待核':finding,
     rubric:r,summary:r.displayScore?r.displayScore.label+' '+r.displayScore.value+'　'+r.displayScore.note:x.summary,action:x.action,caveat:r.reason,
     label:r.track+' 轨'+(r.trackInferred?'（待确认）':'')+'  /  V'+r.version+'  /  '+(r.score==null?'材料试算':'评委合评'),
     legend:scoringLegend};
 }
 function screen(x){
   const internal=!!x.diligence;
   const items=x.dims.map((d,i)=>{
     const a=x.diligence?.dimensions[i];
     const level=internal?a.level:d.points;
     return {label:a?.label||d.label,tag:short[i],weight:a?.weight,points:a?.points,raw:level,max:internal?4:2,
       note:internal?'':level===2?'含量化线索':level===1?'有自述':'待核',
       reason:internal?[a.reason,a.risk].filter(Boolean).join('。'):d.quote||'本版材料中未定位到明确表述。',hint:a?.action,
       axes:profiles(d.profile,false)};
   });
   const known=items.filter(i=>i.raw!=null).length, first=items.find(i=>i.raw===0)||items.find(i=>i.raw==null);
   return {items,type:internal?'dd':'intake',title:internal?'尽调分析':'材料预读',unit:internal?'证据等级':'线索',
    label:internal?'尽调底稿  /  材料预评':'申报材料  /  自动摘录',headline:first?'优先核对'+first.label:'八个维度均已找到线索',
    summary:'已定位 '+known+' / '+items.length+' 项'+(internal&&x.diligence.score!=null?' · 初筛参考 '+n(x.diligence.score)+' 分':''),
    action:first?.hint||'核对原件中的团队分工、样品批次和测试条件。',caveat:'材料线索仅说明原文有相关表述，仍需核对原页。',
    legend:internal?'按 0–4 级展示证据，空心点待核。尽调参考分与分轨初筛分开计算。':'内圈为文字自述，外圈有量化线索。空心点待核，不代表项目得分。'};
 }
 function geometry(rows){
   const point=(i,r)=>{const a=i*2*Math.PI/rows.length;return [Math.sin(a)*r,-Math.cos(a)*r]};
   const shapes=[],labels=[],vals=rows.map(d=>cap(d.raw,d.max));
   const add=(pts,color,width,fill)=>shapes.push({pts,color,width,fill});
   const poly=r=>[...rows.map((_,i)=>point(i,r)),point(0,r)];
   const total=rows[0].max===10?5:rows[0].max;
   for(let i=total;i>0;i--)add(poly(i/total),'#bfd0df',i===total?1.05:.68,i===total?'#f4f8fc':'');
   rows.forEach((d,i)=>{
     const [a,b]=point(i,1);
     add([[0,0],[a,b]],'#b7ccdf',.8);
     labels.push({x:a*1.13,y:b*1.18,text:d.tag,align:Math.abs(a)<.1?'center':a<0?'right':'left',missing:vals[i]==null});
   });
   const scored=rows[0].max===10;
   const pts=vals.map((v,i)=>point(i,scored?Math.max(.10,v??0):(v??1)));
   if(scored){
     const closed=[...pts,pts[0]];
     if(vals.some(v=>v!=null))add(closed,'transparent',0,'#1658ce20');
     vals.forEach((v,i)=>{
       const j=(i+1)%vals.length,missing=v==null||vals[j]==null;
       shapes.push({pts:[pts[i],pts[j]],color:missing?'#5e80ad':'#1658ce',width:missing?1.5:2.3,fill:'',dash:missing})
     })
   }else if(!vals.includes(null))add([...pts,pts[0]],'#1559ba',2.1,'#57c4de4d');
   else vals.forEach((v,i)=>{const j=(i+1)%vals.length;if(v!=null&&vals[j]!=null)add([pts[i],pts[j]],'#1559ba',2.1)});
   pts.forEach(([x,y],i)=>shapes.push({x,y,dot:true,fill:vals[i]==null?'#fff':'#1658ce',color:vals[i]==null?'#778da3':'#fff'}));
   return {shapes,labels}
 }
 function svg(rows){
   const {shapes,labels}=geometry(rows);
   const unit=94,xy=a=>(a*unit).toFixed(2);
   const alt=rows.map(row=>row.label+' '+lineName(row)).join('，');
   return `<svg viewBox="-175 -134 350 268" role="img" aria-label="${esc(alt)}">${shapes.map(s=>s.dot?
     `<circle cx="${xy(s.x)}" cy="${xy(s.y)}" r="4.2" fill="${s.fill}" stroke="${s.color}" stroke-width="1.6"/>`:
     `<polyline points="${s.pts.map(p=>p.map(xy).join(',')).join(' ')}" stroke="${s.color}" fill="${s.fill||'none'}" stroke-width="${s.width}" stroke-linejoin="round" ${s.dash?'stroke-dasharray="4 3"':''}/>`).join('')}
     ${labels.map(l=>`<text x="${xy(l.x)}" y="${xy(l.y)}" dy=".35em" font-size="14" font-weight="550" fill="${l.missing?'#526980':'#112d4b'}" text-anchor="${({left:'start',right:'end',center:'middle'})[l.align]}">${esc(l.text)}</text>`).join('')}</svg>`
 }
 function render(host,v,sourceLink){
   if(!v||!host)return;
   const root=document.createElement('section');
   root.className='exhibit';root.setAttribute('aria-label',v.title+'雷达图');
   const show=(index=-1)=>{
     const d=v.items[index],detail=!!d,rows=detail?d.axes:v.items;
     const name=detail?d.label+'　'+lineName(d):v.headline;
     const note=detail?detailNote(v.type==='stage'):v.legend;
     const left=`<figure>${svg(rows)}<figcaption>${esc(note)}</figcaption></figure>`;
     const head=`<div class="ex-kicker"><span>${esc(v.label)}</span>${detail?'<button type="button" data-ex="-1">← 总览</button>':''}</div><h3>${esc(name)}</h3>`;
     const table=detail?`<div class="ex-evidence"><p>${esc(d.reason)}</p>
      ${d.hint?'<p>'+esc(d.hint)+'</p>':''}${rows.map((q,j)=>q.source?`<details><summary>${esc(q.label)}<span>${esc(q.note)}　＋</span></summary><p>${esc(q.source.quote)}</p>${sourceLink(q.source)}</details>`:`<div>${esc(q.label)}<span>待核</span></div>`).join('')}</div>`:
      `<div class="ex-index"><div><span>选择维度查看依据</span><span>${esc(v.unit)}</span><span>${v.type==='intake'?'':'加权 / 满分'}</span></div>
      ${rows.map((q,i)=>`<button type="button" data-ex="${i}" ${!q.axes.length?'disabled':''}><span>${esc(q.label)}</span><span>${esc(lineName(q))}</span><span>${q.weight?n(q.points)+' / '+n(q.weight):''}　›</span></button>`).join('')}</div>`;
     const footer=detail?`<div class="ex-pager"><button type="button" data-ex="${(index+v.items.length-1)%v.items.length}">← 上一项</button><span>${index+1} / ${v.items.length}</span><button type="button" data-ex="${(index+1)%v.items.length}">下一项 →</button></div>`:`<p class="ex-step"><b>下一步</b>${esc(v.action)}</p>`;
     root.innerHTML=(detail||!v.rubric?.displayScore?head:scoreband(v.rubric))+'<div class="ex-body">'+left+table+'</div>'+footer;
   };
   root.addEventListener('click',e=>{
     const target=e.target.closest('button[data-ex]');if(!target)return;
     const idx=Number(target.dataset.ex),old=root.dataset.index??'0';
     show(idx);root.dataset.index=String(idx);
     root.querySelector('[data-ex="'+(idx<0?old:'-1')+'"]')?.focus({preventScroll:true});
     if(root.getBoundingClientRect().top<0)root.scrollIntoView({block:'start'});
   });
   host.replaceChildren(root);show();
 }
 return {report,screen,render,scoreband,scoringLegend,svg,geometry,n,pad,sourceName,lineName,detailNote};
})();
