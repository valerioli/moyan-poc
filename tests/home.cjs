const {chromium}=require('@playwright/test'), assert=require('node:assert/strict'), path=require('node:path'),fs=require('node:fs')
const url=process.env.MOYAN_URL||'http://127.0.0.1:18796/'
const wide={width:1280,height:760}
async function main(){
 const b=await chromium.launch(process.env.BROWSER_EXE?{executablePath:process.env.BROWSER_EXE}:{})
 try{
 const p=await b.newPage({viewport:wide,isMobile:true,hasTouch:true});p.setDefaultTimeout(30000)
 const errors=[];p.on('pageerror',err=>errors.push(err.message.slice(0,110)))
 const hit=key=>p.locator('[data-pf='+key+']').first().click()
 const snap=async name=>{await p.waitForTimeout(580)
   const over=await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth)
   assert(over<=1,'overflow '+name+' '+over)
   if(process.env.PORTAL_TEST_DIR)await p.screenshot({path:path.resolve(process.env.PORTAL_TEST_DIR,name+'.png')})
 }
 await p.goto(url);await p.locator('.pf-rows').waitFor()
 for(const w of [1280,320,390,430]){
   await p.setViewportSize({width:w,height:w===320?670:w===1280?760:844})
   await snap('start-'+w)
   await p.evaluate(()=>scrollTo(0,150));await snap('scroll-'+w);await p.evaluate(()=>scrollTo(0,0))
   await hit('language');await snap('english-'+w)
   assert(await p.evaluate(()=>Math.abs(document.querySelector('.pf-brand').getBoundingClientRect().y-document.querySelector('.pf-signup').getBoundingClientRect().y)<20),'Nav wrapped at '+w)
   if(w===320){
    await hit('open');await p.locator('.pf-article').waitFor();await snap('project-en-'+w)
    await hit('index');await p.evaluate(()=>scrollTo(0,0))
   }
   await hit('language')
   if(w===390){
    await hit('open');await p.locator('.pf-article').waitFor();await snap('project-zh-'+w)
    await hit('index');await p.evaluate(()=>scrollTo(0,0))
   }
   await hit('register')
   assert.equal(await p.locator('#auth').getAttribute('data-mode'),'register')
   await p.locator('[data-a=send]').click()
   assert(await p.locator('#consentProblem').isVisible())
   await p.locator('[data-a=login]').click()
   assert.equal(await p.locator('#auth').getAttribute('data-mode'),'phone')
   await p.locator('[data-a=send]').click()
   assert.equal(await p.locator('#auth input[type=checkbox]').count(),1)
   await snap('signin-'+w)
   await p.locator('[data-a=staff]').click();assert.equal(await p.locator('#auth h1').innerText(),'登录')
   const current=p.locator('#auth [autocomplete=current-password]')
   assert(await current.evaluate(el=>el.required && el.minLength<1),'Existing passwords are verified by the server')
   await p.locator('[data-a=showcase]').click()
   await p.locator('.pf-rows').waitFor()
 }
 await p.emulateMedia({reducedMotion:'reduce'})
 await p.waitForTimeout(450)
 const read=()=>p.evaluate(()=>document.querySelector('#mfCanvas').toDataURL())
 const still=await read()
 await p.evaluate(()=>scrollTo(0,100))
 await p.waitForTimeout(370)
 assert(still===await read(),'Reduced motion must stay still')
 await p.evaluate(()=>scrollTo(0,0))
 await p.emulateMedia({reducedMotion:'no-preference'})
 await p.waitForTimeout(600)
 assert(still!==await read(),'Animation did not resume')
 await hit('help');await p.locator('#ask').waitFor();await snap('chat-mobile');await p.keyboard.press('Escape')
 assert.deepEqual(errors,[]);console.log('Passed: desktop, mobile, EN, CN, consent, sign-in and chat')
 }finally{await b.close()}
}
main().catch(e=>{console.error(e.message.slice(0,300));process.exitCode=1})
