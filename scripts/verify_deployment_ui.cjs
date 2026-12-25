// Local packaged same-origin HTTP only; this does not establish trusted HTTPS/device readiness.
const assert=require('node:assert/strict');
const fs=require('node:fs'),crypto=require('node:crypto');
const {openBrowser}=require('./browser_cdp.cjs');
const origin='http://127.0.0.1:8002';let checks=0;
function check(value,label){assert(value,label);checks++;}
(async()=>{
 check((await(await fetch(origin+'/api/test-auth')).json()).backend==='isolated-auth','isolated backend');
 for(const path of ['/requirements.txt','/docs/phase_4_7b2_explainable_recommendation.md','/healingpath/auth.py','/migrations/env.py','/tests/test_auth.py','/.git/config','/runtime/synthetic-probe.db','/.env.synthetic-probe','/backups/synthetic-probe.db','/assets/%252e%252e/requirements.txt','/assets/spots/resercher_photos/originals/kappa_bridge.jpg','/assets/researcher_photos/originals/kappa_bridge.jpg','/assets/researcher_photos/public/unreviewed.webp']){
  check((await fetch(origin+path)).status===404,'packaged private path '+path);
 }
 check((await fetch(origin+'/')).url===origin+'/index.html','packaged root redirects to public homepage');
 for(const name of ['localization.js','localization-messages.js','spot-display.js','index.html','homepage.js','spot-gallery.js','spot-images.js','researcher-photos.js','engagement-guidance.js','engagement-ui.js','product-ui.css','site-ui.js']){
  const response=await fetch(origin+'/'+name),bytes=Buffer.from(await response.arrayBuffer());
  check(response.status===200&&crypto.createHash('sha256').update(bytes).digest('hex')===crypto.createHash('sha256').update(fs.readFileSync(name)).digest('hex'),'packaged locale asset '+name);
 }
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 let errors=0,externalApi=0,apiRequests=0;
 b.listen(e=>{
  if(e.method==='Runtime.exceptionThrown')errors++;
  if(e.method==='Network.requestWillBeSent'&&e.params.request.url.includes('/api/')){
   apiRequests++;if(new URL(e.params.request.url).origin!==origin)externalApi++;
  }
 });
 // Only loopback has an existing development-port override. Real DNS hosts use location.origin.
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL=location.origin'});
 const run=s=>b.evaluate(s);
 try{
  await b.call('Page.navigate',{url:origin+'/login.html'});await b.wait('document.readyState==="complete"&&!!document.getElementById("demo-entry")');await b.click('#demo-entry');await b.wait('typeof authReady!=="undefined"&&authReady');
  check(await run('HealingPathAuth.apiBase===location.origin'),'same-origin API base');
  const localeCalls=apiRequests;await run('HealingPathI18n.setLocale("en")');
  check(await run('document.documentElement.lang==="en"'),'packaged English document');
  check(await run('document.getElementById("recommendation-button").textContent==="Find Places →"&&HealingPathI18n.untranslated().length===0'),'packaged English resources');
  check(apiRequests===localeCalls,'packaged locale switch makes no API requests');
  await run('HealingPathI18n.setLocale("ja")');check(await run('document.getElementById("recommendation-button").textContent==="スポットを探す →"'),'packaged switch back to Japanese');
  const {registerProfile}=require('./browser_auth_helpers.cjs');
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:120,transport_mode:'walk'});
  check(await run('authReady&&!HealingPathAuth.demo()'),'packaged real backend registration');
  const profile=await run('HealingPathAuth.request("/api/profile")');
  check(profile.green_pref===.55&&profile.water_pref===.6&&profile.open_pref===.65,'canonical profile');
  await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');
  check(await run('document.querySelectorAll(".recommendation-card").length===6'),'canonical Top 6');
  const before=apiRequests;
  await b.click('.recommendation-card summary');
  check(await run('document.querySelectorAll(".recommendation-card:first-child meter").length===10'),'five paired canonical bars');
  check(apiRequests===before,'no extra calls opening explanation');
  check(await run('document.querySelector(".explanation-travel").textContent.includes("Journey")'),'reference/live distinction');
  await b.click('.detail-button');await b.wait('cur===2');
  await run('goTo(3)');await b.wait('!document.getElementById("activity-panel").hidden');
  check(await run('!!document.getElementById("journey-locate")'),'packaged Journey');
  await run('startNewExperience()');await b.wait('activeExperience.get()===null');
  check(await run('document.querySelectorAll("#detail-mechanism meter").length===0'),'in-memory context cleared');
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>["healingPathMode","healingPathLocale"].includes(k))&&["ja","en"].includes(sessionStorage.getItem("healingPathLocale"))'),'only approved non-sensitive mode/locale flags');
  check(externalApi===0,'all application API requests same origin');
  check(errors===0,'no JavaScript exceptions');
  console.log('Packaged same-origin LOCAL HTTP: PASS ('+checks+' checks). HTTPS/cookies on public host/mobile NOT verified.');
 }finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
