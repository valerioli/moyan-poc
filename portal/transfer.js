'use strict'
window.MoyanTransfer=(()=>{
 const MB=1024*1024,PART=2*MB
 const hex=a=>Array.from(new Uint8Array(a),x=>x.toString(16).padStart(2,'0')).join('')
 const digest=async a=>hex(await crypto.subtle.digest('SHA-256',a))
 const size=n=>n<MB?Math.ceil(n/1024)+' KB':(n/MB).toFixed(1)+' MB'
 function encode(b){
   const pieces=[]
   for(let pos=0;pos<b.length;pos+=24576)pieces.push(btoa(String.fromCharCode(...b.subarray(pos,pos+24576))))
   return pieces.join('')
 }
 function meter(el,file,index,count){
   const stages=[ct('读取','Read'),ct('逐页识别','Extract'),ct('上传','Upload'),ct('保存','Save')]
   el.innerHTML='<div class="tr-top"><div><small>'+ct('文件 ','File ')+(index+1)+' / '+count+'　·　'+size(file.size)+'</small><b title="'+h(file.name)+'">'+h(file.name)+'</b></div><strong data-pct>0%</strong></div>'+
     '<div class="tr-track" role="progressbar" aria-label="'+ct('当前文件总进度','File progress')+'" aria-valuemin="0" aria-valuemax="100"><div></div></div>'+
     '<ol>'+stages.map(s=>'<li>'+s+'</li>').join('')+'</ol><div class="tr-detail"><span role="status"></span><span data-tally></span></div>'
   el.hidden=false
   let current=0
   function set(stage,fraction,desc,tally=''){
     const stops=[0,5,70,95,100]
     current=Math.max(current,Math.round(stops[stage]+Math.min(1,Math.max(0,fraction))*(stops[stage+1]-stops[stage])))
     el.querySelector('[data-pct]').textContent=current+'%'
     el.querySelector('.tr-track').setAttribute('aria-valuenow',String(current))
     el.querySelector('.tr-track div').style.width=current+'%'
     el.querySelector('[role=status]').textContent=desc
     el.querySelector('[data-tally]').textContent=tally
     el.querySelectorAll('li').forEach((li,n)=>li.className=n<stage||current===100?'tr-done':n===stage?'tr-now':'')
   }
   set(0,.2,ct('正在读取文件','Reading file'))
   return set
 }
 async function upload(el,file,index,count,meta){
   const limit=publicTrial?20:25
   if(file.size>limit*MB||!file.size)throw Error(ct('请选择非空文件，每件最多 '+limit+' MB。','Choose a non-empty file up to '+limit+' MB.'))
   const set=meter(el,file,index,count)
   await new Promise(r=>setTimeout(r,30))
   const server=!!conf.readers?.includes(file.name.split('.').pop().toLowerCase())
   if(server)set(0,1,ct('原件将在中心本机解析','The center will parse the original'),size(file.size))
   const r=server?{pages:[{page:1,status:'等待解析',text:''}]}:await Library.extract(file,({done,total,label})=>{
     const m=label?.match(/本机文字识别\s*(\d+)%/)
     const pageCount=Math.max(total||1,1)
     const isPDF=/\.pdf$/i.test(file.name)
     const partial=m?Number(m[1])/100:0
     const tally=isPDF?ct('第 '+Math.min(done+1,pageCount)+' / '+pageCount+' 页','Page '+Math.min(done+1,pageCount)+' / '+pageCount):''
     if(label==='正在准备文档'){set(0,.96,ct('检查文件格式','Checking file'));return}
     if(done>=pageCount){set(1,1,ct('已完成文字提取','Extracted text'),tally);return}
     set(1,(done+partial)/pageCount,m?ct('本页文字识别 '+m[1]+'%','Page OCR '+m[1]+'%'):ct('正在提取文字','Extracting text'),tally)
   })
   set(2,0,ct('正在核对文件','Checking file'),size(file.size))
   const split=file.size>PART&&file.size<=20*MB
   const total=split?Math.ceil(file.size/PART):1
   const transfer=split?hex(crypto.getRandomValues(new Uint8Array(16))):null
   const sha=split?await digest(await file.arrayBuffer()):null
   let res
   try{
     for(let part=0;part<total;part++){
       const start=split?part*PART:0, end=split?Math.min(start+PART,file.size):file.size
       const piece=file.slice(start,end)
       let data=piece
       if(split&&typeof CompressionStream==='function'){
         const packed=await new Response(piece.stream().pipeThrough(new CompressionStream('gzip'))).blob()
         if(packed.size<piece.size*.96)data=packed
       }
       const bytes=encode(new Uint8Array(await data.arrayBuffer()))
       const message={...meta,name:file.name,bytes,extract:server,...(split?{transfer,part,total,digest:sha,size:file.size,gzip:data!==piece}:{}),...(part===0?{pages:r.pages}:{})}
       const tally=(part+1)+' / '+total+ct(' 块',' blocks')
       set(2,part/total,server&&part===total-1?ct('传送原件并提取文字与表格','Transferring and reading tables'):ct('上传中 · 已收 ','Uploading · received ')+(start?size(start):'0')+' / '+size(file.size),tally)
       for(let attempt=0;attempt<3;attempt++){
         try{res=await api('files/add',message);break}
         catch(e){
           if(!split||attempt===2||!e.transient)throw e
           set(2,part/total,ct('连接中断，正在重传当前块','Retrying this block'),tally)
           await new Promise(r=>setTimeout(r,850))
         }
       }
       if(part<total-1&&(!res.received||res.part!==part))throw Error(ct('分块回执有误。','Invalid transfer acknowledgement.'))
     }
     if(!res?.id)throw Error(ct('中心尚未确认保存。','The center has not confirmed this file.'))
   }catch(e){
     if(split)await api('files/add',{id:meta.id,transfer,cancel:true}).catch(()=>{})
     throw e
   }
   set(3,.5,ct('原件已保存，正在更新项目','Saved. Updating project.'),size(file.size))
   if(server){
     r.pages=res.parsed||(await api('files/pages',{id:meta.id,fid:res.id})).pages
     if(!r.pages?.length)throw Error(ct('原件尚未解析','Not yet parsed'))
   }
   return {r,res,set}
 }
 async function download(project,f){
   const split=f.size>PART
   const parts=[]
   for(let i=0;i<(split?Math.ceil(f.size/PART):1);i++){
     const gzip=split&&typeof DecompressionStream==='function'
     let data
     for(let attempt=0;attempt<3;attempt++){
       try{data=await api('files/open',{id:project,fid:f.id,...(split?{part:i,gzip}:{})},true);break}
       catch(e){if(!e.transient||attempt===2||p?.id!==project)throw e}
     }
     if(p?.id!==project)throw Error(ct('项目已切换','The project changed.'))
     if(gzip&&data.size<Math.min(PART,f.size-i*PART)){
       data=await new Response(data.stream().pipeThrough(new DecompressionStream('gzip'))).blob()
     }
     if(split&&data.size!==Math.min(PART,f.size-i*PART))throw Error(ct('原件下载不完整。','Incomplete download.'))
     parts.push(data)
   }
   const file=new Blob(parts,{type:parts[0].type})
   if(await digest(await file.arrayBuffer())!==f.digest)throw Error(ct('原件校验不符','File integrity check failed.'))
   return file
 }
 return {upload,download}
})()
