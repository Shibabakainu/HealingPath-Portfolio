// Real production pages against disposable synthetic accounts; providers stay offline.
const assert=require('node:assert/strict'),fs=require('node:fs');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
let checks=0;const check=(v,s)=>{assert(v,s);checks++;};
(async()=>{
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 await require('./browser_loopback.cjs').loopback(b);
 await b.call('Network.setBlockedURLs',{urls:['https://*']});
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL="http://127.0.0.1:8001"'});
 const run=s=>b.evaluate(s);
 async function search(region,origin){
  await run(`goTo(0);document.getElementById('destination-region').value=${JSON.stringify(region)};document.getElementById('destination-region').dispatchEvent(new Event('change'));document.getElementById('departure-origin').value=${JSON.stringify(origin)};document.getElementById('departure-origin').dispatchEvent(new Event('change',{bubbles:true}))`);
  await b.click('#recommendation-button');await b.wait('cur===1');await b.click('.detail-button');await b.wait('cur===2&&!!document.querySelector("#next-step-panel button")');
 }
 async function activity(){
  for(const i of [1,2,3]){await b.click('#next-step-panel button:nth-child('+i+')');check(await run('document.querySelector("#next-step-panel button:nth-child('+i+')").getAttribute("aria-pressed")==="true"'),'duration '+i);}
  await b.click('#next-step-panel button:nth-child(2)');
  await b.click('#next-step-panel button:nth-child(4)');check(await run('document.querySelector(".activity-preview-dialog").open'),'preview');await b.click('.activity-preview-dialog button');
  await b.click('#next-step-panel button:nth-child(5)');await b.wait('cur===3&&!document.getElementById("activity-panel").hidden');
  check(await run('document.getElementById("activity-duration").value==="15"'),'duration continues into activity');
 }
 try{
  await b.call('Page.navigate',{url:'http://127.0.0.1:5500/index.html'});await b.wait('document.readyState==="complete"&&!!document.getElementById("home-demo")');await b.click('#home-demo');
  await b.wait('typeof authReady!=="undefined"&&authReady');await b.wait('document.getElementById("departure-origin").options.length>2');
  check(await run('HealingPathAuth.demo()'),'homepage enters guest');
  await run('HealingPathAuth.request("/api/test-transit",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({scenario:"disabled"})})');
  for(const [region,origin]of [['kobe','legacy_reference'],['osaka','osaka-umeda'],['tokyo','tokyo-station']]){
   await search(region,origin);await activity();await b.click('#journey-reflection');await b.wait('cur===4&&!!document.querySelector("#guest-feedback-access a")');
   check(await run('document.getElementById("feedback-form").hidden&&document.getElementById("feedback-reload").hidden'),'guest no dead save action '+region);
   check(await run('[...document.querySelectorAll(".logout-btn,.mobile-signout")].every(e=>e.hidden)'),'guest no logout contradiction');await run('HealingPathI18n.setLocale("en")');check(await run('document.getElementById("guest-feedback-access").textContent.includes("For your own reflection")'),'guest reflection locale');await run('HealingPathI18n.setLocale("ja")');
  }
  await run('HealingPathI18n.setLocale("en");goTo(2)');
  check(await run('document.querySelector("#next-step-panel h2").textContent.includes("Your next step")'),'English next step');
  for(const width of [320,390,768,1440]){await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});check(await run('document.documentElement.scrollWidth<=innerWidth'),'no overflow '+width);}
  await b.call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,mobile:false,deviceScaleFactor:1});
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:120,transport_mode:'walk'});
  await b.wait('document.getElementById("departure-origin").options.length>2');
  for(const [region,origin]of [['kobe','legacy_reference'],['kobe','kobe-sannomiya'],['osaka','osaka-umeda'],['tokyo','tokyo-station']]){
   await search(region,origin);check(await run('!!activeExperience.get()?.id'),'owned experience '+region+origin);check(await run('!document.getElementById("experience-mode-note").textContent.includes("without signing")&&!document.getElementById("experience-mode-note").textContent.includes("ログインなし")'),'account disclosure');await activity();
   await b.click('#activity-arrived');await b.click('[data-readiness="continue"]');await b.wait('!document.getElementById("activity-output").hidden');
   await b.click('#journey-reflection');await b.wait('!document.getElementById("feedback-form").hidden');await b.wait('!/[\u3040-\u9fff]/.test(document.getElementById("feedback-form").textContent)');checks++;
   await run('document.getElementById("feedback-form").elements.recommendation_suitability.value="4";document.getElementById("feedback-form").elements.environment_match.value="4"');
   await b.click('#feedback-preview');await b.click('#feedback-send');await b.wait('document.getElementById("feedback-status").textContent.includes("保存しました")||document.getElementById("feedback-status").textContent.includes("saved")');
   await b.click('#feedback-reload');await b.wait('document.getElementById("feedback-fields").disabled&&!document.getElementById("feedback-reload").disabled');
   check(await run('(async()=>{const r=await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id+"/feedback");return r.feedback.environment_match===4})()'),'feedback saved and reload '+region+origin);
   check(await run('document.getElementById("preferences-hub").hidden'),'no stray settings on reflection');
  }
  await b.click('#feedback-history');await b.wait('document.querySelectorAll(".history-entry").length===4');await b.click('.history-entry button');
  await b.wait('document.querySelector(".history-entry [role=status]").textContent.includes("保存済み")||document.querySelector(".history-entry [role=status]").textContent.includes("saved")');checks++;
  await run('document.getElementById("history-dialog").close();HealingPathAuth.setDemo(true);authReady=false');
  await b.call('Page.navigate',{url:'http://127.0.0.1:5500/HealingPath_Prototype.html'});await b.wait('typeof authReady!=="undefined"&&authReady');
  check(await run('!HealingPathAuth.demo()'),'valid account overrides stale demo flag');
  // Verify native hover state by moving the pointer over a real detail CTA.
  await b.wait('document.getElementById("departure-origin").options.length>2');await search('tokyo','tokyo-station');
  const rect=await run('(()=>{const e=document.querySelector("#next-step-panel .primary-btn");e.scrollIntoView({block:"center"});const r=e.getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height/2}})()');await b.call('Input.dispatchMouseEvent',{type:'mouseMoved',...rect});
  check(await run('(()=>{const s=getComputedStyle(document.querySelector("#next-step-panel .primary-btn"));return s.color!==s.backgroundColor})()'),'CTA hover text differs from background');
  function contrast(a,b){const light=c=>{const v=c.match(/[0-9.]+/g).slice(0,3).map(n=>Number(n)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);return .2126*v[0]+.7152*v[1]+.0722*v[2]};const x=light(a),y=light(b);return(Math.max(x,y)+.05)/(Math.min(x,y)+.05);}
  for(const disabled of [false,true]){await run('document.querySelector("#next-step-panel .primary-btn").disabled='+disabled);const colors=await run('(()=>{const s=getComputedStyle(document.querySelector("#next-step-panel .primary-btn"));return[s.color,s.backgroundColor]})()');check(contrast(...colors)>=4.5,'CTA contrast '+(disabled?'disabled':'hover'));}
  await b.call('Input.dispatchKeyEvent',{type:'keyDown',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});await b.call('Input.dispatchKeyEvent',{type:'keyUp',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});await run('const cta=document.querySelector("#next-step-panel .primary-btn");cta.disabled=false;cta.focus()');check(await run('getComputedStyle(document.activeElement).outlineStyle==="solid"'),'visible keyboard focus');
  fs.mkdirSync('build/product-sprint',{recursive:true});const shot=await b.call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});fs.writeFileSync('build/product-sprint/unified-detail.png',Buffer.from(shot.data,'base64'));
  await b.click('[data-nav="preferences"]');await b.wait('cur===0&&!document.getElementById("preferences-hub").hidden&&document.getElementById("profile-editor").open');checks++;
  await run('goTo(4)');await b.click('[data-nav="account"]');await b.wait('cur===0&&!document.getElementById("preferences-hub").hidden&&document.getElementById("account-controls").open');checks++;
  console.log('Unified sprint browser PASS ('+checks+' checks)');
 }catch(e){console.log('UI STATE',await run('JSON.stringify({url:location.pathname,mode:HealingPathAuth.demo(),loading:document.getElementById("auth-loading")?.textContent,error:document.getElementById("recommendation-error")?.textContent,site:typeof HealingPathSite,ready:typeof authReady!=="undefined"&&authReady})'));throw e;}finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1});
