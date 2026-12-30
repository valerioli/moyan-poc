const {chromium}=require('@playwright/test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const account=JSON.parse(fs.readFileSync(path.join(process.env.MOYAN_PRIVATE_DIR,'accounts.json'),'utf8'))
const root='http://127.0.0.1:18797'
async function run(){
 const b=await chromium.launch({executablePath:process.env.BROWSER_EXE})
 const dir=process.env.PORTAL_TEST_DIR
 const errors=[]
 const snap=async(p,file)=>{
   await p.waitForTimeout(300)
   if(dir)await p.screenshot({path:path.join(dir,file+'.png')})
   const excess=await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth)
   assert(excess<=1,file+' horizontal overflow '+excess)
 }
 try{
 const login=async(key)=>{
   const p=await b.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});p.setDefaultTimeout(17000)
   p.on('pageerror',e=>errors.push(e.message.slice(0,120)))
   p.on('response',r=>{if(r.status()>=400&&r.url().includes('/api/'))console.log(r.status(),new URL(r.url()).pathname)})
   await p.goto(root+'/#experience')
   for(const k of ['account','password'])await p.locator('#auth [name='+k+']').fill(account[key][k])
   await p.locator('#auth .primary').click()
   await p.locator('#list').waitFor()
   return p
 }
 const applicant=await login('applicant')
 await applicant.locator('[data-a=create]').first().click();await applicant.locator('#edit').waitFor()
 const sample='项目名称：锂电隔膜验证项目（模拟）\n技术领域：锂电隔膜\n项目简介：锂电隔膜，国内目标细分市场年需求量 1000 万平方米，产品单价 5 元/平方米。\n可达客户 20 家，单客户年采购量 10 万平方米，预计可获份额 15%，本项目可交付年产能 25 万平方米。'
 const file=await applicant.evaluate(async text=>{const blob=await ScreenPDF.create({title:'模拟 BP',subtitle:'Moyan',sections:[{title:'项目',rows:text.split('\n').map(text=>({text}))}]});return Array.from(new Uint8Array(await blob.arrayBuffer()))},sample)
 if(dir)fs.writeFileSync(path.join(dir,'sample.pdf'),Buffer.from(file))
 const getResult=applicant.waitForResponse(r=>r.url().endsWith('/projects/screen'),{timeout:45000})
 await applicant.locator('#upload').setInputFiles({name:'sample.pdf',mimeType:'application/pdf',buffer:Buffer.from(file)})
 const outcome=await getResult
 const result=await outcome.json()
 if(!outcome.ok())throw Error('screen '+outcome.status()+' '+result.error)
 console.log('BP parsed',file.length,result.domain,result.coverage,result.libraryCount,result.market.tam,result.market.sam,result.market.som)
 await applicant.locator('#screening .dd-intake > summary').click()
 await applicant.locator('#screening .sc-result').waitFor()
 if(result.market.tam===null)throw Error('not extracted');
 for(const width of [320,390,430,1280]){
  await applicant.setViewportSize({width,height:width===1280?760:810})
  await applicant.locator('.sc-result').scrollIntoViewIfNeeded();await snap(applicant,'review-'+width)
  const d=applicant.waitForEvent('download')
  await applicant.locator('[data-download]').click()
  const pdf=await d
  if(dir&&width===390)await pdf.saveAs(path.join(dir,'screening.pdf'))
  assert(fs.statSync(await pdf.path()).size>1200)
 }
 const field=await applicant.locator('[name=marketPlan]').inputValue()
 console.log('autofill',field.length)
 assert.equal(result.domain,'battery')
 assert.equal(result.market.tam,50000000)
 assert.equal(result.market.sam,10000000)
 assert.equal(result.market.som,1250000)
 assert(field.includes('TAM'))
 assert(result.dims[3].quote.includes('25'))
 assert(!result.dims.some(d=>d.quote?.includes('/ 共')))
 for(const w of [320,390,430]){
  await applicant.setViewportSize({width:w,height:760})
  await applicant.locator('#assistant').tap();await applicant.locator('#ask').waitFor()
  assert(await applicant.locator('dialog').evaluate(d=>!d.matches(':modal')&&d.getBoundingClientRect().height<innerHeight*.8))
  if(w===390)await snap(applicant,'ask-phone')
  await applicant.setViewportSize({width:w,height:380})
  await snap(applicant,'keyboard-'+w)
  assert(await applicant.locator('#ask input').evaluate(el=>el.getBoundingClientRect().bottom <= innerHeight))
  await applicant.keyboard.press('Escape')
 }
 const center=await login('staff')
 await snap(center,'board-phone')
 await center.locator('[data-a=desk][data-id=queue]').click()
 await center.locator('.wp-record').first().waitFor()
 await center.locator('[data-a=desk][data-id=reports]').click()
 await center.locator('.wp-record').first().waitFor()
 await center.locator('[data-a=desk][data-id=home]').click()
 await center.route('**/api/projects/get',async route=>{await new Promise(r=>setTimeout(r,750));await route.continue()})
 await center.locator('.card').first().click()
 await center.locator('[data-fast-open]').waitFor({timeout:500})
 await center.locator('#serviceNodes').waitFor()
 await center.locator('.wp-sheet').waitFor()
 await snap(center,'center-overview')
 for(const width of [320,430,820,1280]){
  await center.setViewportSize({width,height:width>800?760:800})
  await snap(center,'project-'+width)
  assert(await center.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'horizontal overflow '+width)
 }
 await center.setViewportSize({width:390,height:844})
 await center.locator('[data-a=tab][data-key=review]').click()
 await center.locator('#leads').waitFor()
 await snap(center,'center-review')
 assert.deepEqual(errors,[])
 console.log('Screening, annotated PDF, keyboard, service nodes and follow-up page OK')
 }finally{await b.close()}
}
run().catch(e=>{console.error(e.message.slice(0,360));process.exitCode=1})
