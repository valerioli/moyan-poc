const {chromium}=require('@playwright/test'),assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs')
const acct=JSON.parse(fs.readFileSync(path.join(process.env.MOYAN_PRIVATE_DIR,'accounts.json'),'utf8')).applicant
const root='http://127.0.0.1:18798'
async function test(){
 const b=await chromium.launch({executablePath:process.env.BROWSER_EXE})
 try {
 const dir=process.env.PORTAL_TEST_DIR
 const p=await b.newPage({viewport:{width:390,height:810},isMobile:true,hasTouch:true})
 const errors=[]
 p.on('pageerror',e=>errors.push(e.name))
 p.setDefaultTimeout(30000)
 await p.route('**/*',r=>r.request().url().startsWith(root+'/')?r.continue():r.abort())
 await p.route('**/portal.js',async route=>{
   const result=await route.fetch()
   const body=await result.text()
   await route.fulfill({response:result,body:body.replace("const publicTrial=location.hostname==='membrane.cvunicorn.com';","const publicTrial=true;")})
 })
 await p.goto(root+'/#experience')
 for(const name of ['account','password'])await p.locator('#auth [name='+name+']').fill(acct[name])
 await p.locator('#auth .primary').click()
 await p.locator('[data-a=create]').first().click()
 await p.locator('#edit').waitFor()
 await p.evaluate(()=>{window.trace=[];new MutationObserver(()=>{
  const bar=document.querySelector('.tr-track')
  if(!bar)return
  const last=window.trace.at(-1),value=Number(bar.getAttribute('aria-valuenow'))
  if(last!==value)window.trace.push(value)
 }).observe(document.querySelector('#progress'),{attributes:true,subtree:true,childList:true})})
 if(process.env.MOYAN_INTAKE_DOCX){
   const file=p.locator('#upload')
   await file.setInputFiles(process.env.MOYAN_INTAKE_DOCX)
   await p.waitForFunction(()=>window.trace.at(-1)===100,null,{timeout:85000})
   await p.locator('#progress').waitFor({state:'hidden'})
   const checked=await p.evaluate(async()=>{
     const f=document.querySelector('#edit')
     const gaps=MoyanRegistration.update(f)
     const orig=Library.registration(docSources())
     const actual=readDraft()
     const pairs=Object.entries(orig.values)
     const count=pairs.filter(([k,v])=>String(actual.registration[k]??actual[k])===v).length
     return {extracted:pairs.length,consistent:count,missing:gaps.map(n=>n.name),confirmed:actual.registration.confirmed}
   })
   console.log('Local form check',checked)
   assert.equal(checked.extracted,24)
   assert.equal(checked.consistent,24)
   assert.deepEqual(checked.missing,[])
   assert.equal(checked.confirmed,false)
   await p.locator('#edit .foot .primary').click()
   await p.locator('#action [type=checkbox]').waitFor()
   assert.equal(await p.locator('#action [type=checkbox]').isChecked(),false)
   console.log('Confirmation remained manual')
   if(process.env.MOYAN_EVIDENCE_ROOT){
     const credentials=JSON.parse(fs.readFileSync(path.join(process.env.MOYAN_PRIVATE_DIR,'accounts.json'),'utf8')).staff
     const project=await p.evaluate(()=>p.id)
     await p.locator('#action [type=checkbox]').check()
     await p.locator('#action .primary').click()
     await p.locator('[data-key=overview]').waitFor()
     const admin=await b.newPage({viewport:{width:1280,height:800}})
     await admin.route('**/*',r=>r.request().url().startsWith(root+'/')?r.continue():r.abort())
     await admin.goto(root+'/#experience')
     for(const name of ['account','password'])await admin.locator('#auth [name='+name+']').fill(credentials[name])
     await admin.locator('#auth .primary').click()
     await admin.locator('.card[data-id="'+project+'"]').click()
     await admin.locator('.wp-sheet').waitFor()
     const results=await admin.evaluate(async()=>{
       const paper=await Workpaper.load()
       const project=window.document.querySelector('.wp-sheet')
       const item=paper.external.relationships.find(x=>x.ref)
       const blob=await api('projects/evidence',{id:p.id,version:p.version,ref:item.ref},true)
       return {track:paper.rubric.track,items:paper.rubric.items.length,stages:paper.flow.length,
         evidence:paper.external.matches.length,relations:paper.relationships.length,review:paper.drafts.review.length,
         loaded:!!project&&blob.size>0,decision:p.grade||null}
     })
     console.log('Original to internal report',results)
     assert(results.loaded&&results.stages===5&&results.items>=5&&results.evidence>0&&results.relations>0&&!results.decision)
   }
   return
 }
 const sample=process.env.MOYAN_TEST_PDF
 const name=sample?path.basename(sample):'large-sample.pdf'
 const file=p.locator('#upload')
 let n=0,peak=0,retry=false
 await p.route('**/api/files/add',async route=>{
   const size=route.request().postDataBuffer().length
   n++;peak=Math.max(size,peak)
   if(!sample&&n===3){
     retry=true
     const response=await route.fetch()
     assert(response.ok())
     await response.dispose()
     await route.fulfill({status:503,json:{error:'Transient'}})
   }else await route.continue()
 })
 if(sample)await file.setInputFiles(sample)
 else{
   const bytes=20*1024**2
   const value=await p.evaluate(async()=>[...new Uint8Array(await (await ScreenPDF.create({title:'Trial',sections:[{title:'Project',rows:[{text:'Project name: Synthetic membrane test'}]}]})).arrayBuffer())])
   const pdf=Buffer.from(value),idx=pdf.lastIndexOf('startxref')
   assert(idx>0)
   const buffer=Buffer.concat([pdf.subarray(0,idx),Buffer.alloc(bytes-pdf.length,32),pdf.subarray(idx)])
   await file.setInputFiles({name,mimeType:'application/pdf',buffer})
 }
 const shot=async label=>{
  if(dir)await p.screenshot({path:path.join(dir,label+'.png')})
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
 }
 await p.locator('.tr-track').waitFor()
 if(sample){
   await p.waitForFunction(()=>document.querySelector('.tr-detail')?.innerText.includes('本页文字')||window.trace.at(-1)>=70,null,{timeout:90000})
   await p.locator('#progress').scrollIntoViewIfNeeded()
   await shot('ocr-progress')
 }else{
   await p.waitForFunction(()=>window.trace.some(x=>x>=75))
   await p.locator('#progress').scrollIntoViewIfNeeded()
   await shot('part-progress')
 }
 await p.locator('#progress').waitFor({state:'hidden',timeout:480000})
 const vals=await p.evaluate(()=>window.trace)
 console.log('transfer',n,peak,'progress distinct steps',vals.length,'end',vals.at(-1))
 assert.equal(vals.at(-1),100)
 assert(vals.every((x,i)=>!i||x>=vals[i-1]))
 assert(peak<4050000)
 if(!sample){assert.equal(n,11);assert(retry)}
 if(await p.locator('dialog').isVisible())await p.keyboard.press('Escape')
 const stats=await p.evaluate(async()=>{
   const data=await rawFile(files[0])
   return {bytes:data.size,verified:true,pages:(await api('files/pages',{id:p.id,fid:files[0].id})).pages.length}
 })
 console.log('Reassembled and verified',stats)
 assert.equal(stats.bytes,sample?fs.statSync(sample).size:20*1024**2)
 if(!sample){
  await p.evaluate(async()=>{
   const fake=new File([new Uint8Array(20*1024**2+1)],'oversize.pdf')
   const box=document.createElement('div')
   try{await MoyanTransfer.upload(box,fake,0,1,{});throw Error('Accepted oversized file')}catch(e){if(!e.message.includes('20 MB')||box.childNodes.length)throw e}
  })
 }
 assert.deepEqual(errors,[])
 }finally{await b.close()}
}
test().catch(e=>{console.error(e.name,e.message.slice(0,195),e.stack?.split('\n').filter(row=>row.includes('transfer.cjs')).slice(0,2));process.exitCode=1})
