// Production design review: actual HTML/CSS/JS, offline providers, synthetic
// accounts only. Screenshots stay outside the repository and public package.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
const front='http://127.0.0.1:5500',api='http://127.0.0.1:8001';
const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-product-review-'));
let checks=0;const check=(v,label)=>{assert(v,label);checks++;};
(async()=>{
 check((await(await fetch(api+'/api/test-transit')).json()).provider==='offline-transit','offline provider harness');
 await fetch(api+'/api/test-transit',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"scenario":"success"}'});
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 let errors=0,external=0,providerPosts=0,privateReads=0,apiCalls=0;
 b.listen(e=>{if(e.method==='Runtime.exceptionThrown'){errors++;console.error(e.params.exceptionDetails.exception?.description);}
  if(e.method==='Network.requestWillBeSent'){const r=e.params.request;
   if(/^https?:/.test(r.url)&&!r.url.startsWith(front)&&!r.url.startsWith(api))external++;
   if(r.url.includes('/api/'))apiCalls++;
   if(r.method==='POST'&&/\/api\/(discovery|recommendations|experiences)$/.test(new URL(r.url).pathname))providerPosts++;
   if(r.method==='GET'&&r.url.includes('/api/experiences'))privateReads++;
  }});
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)});
 const run=s=>b.evaluate(s),pause=()=>run('new Promise(r=>setTimeout(r,70))');
 async function visit(file){await b.call('Page.navigate',{url:front+'/'+file});await b.wait('document.readyState==="complete"&&!!window.HealingPathI18n&&!!window.HealingPathSite');}
 async function language(value){const calls=providerPosts;await run('HealingPathI18n.setLocale('+JSON.stringify(value)+')');await pause();check(providerPosts===calls,'locale never starts provider work');check(await run('document.documentElement.lang==='+JSON.stringify(value)),'locale '+value);if(value==='en')check(await run('HealingPathI18n.untranslated().length===0'),'complete English UI');}
 async function frame(name,shots=true){
  for(const lang of ['ja','en']){await language(lang);for(const width of [320,390,768,1024,1440]){
   await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});await pause();
   check(await run('document.documentElement.scrollWidth<=innerWidth'),'no overflow '+name+'/'+lang+'/'+width);
   check(await run('[...document.querySelectorAll("button,select")].filter(e=>e.getClientRects().length&&!e.closest("[hidden]")).every(e=>e.getBoundingClientRect().height>=44)'),'44px controls '+name+'/'+width);
   if(shots&&[390,1440].includes(width)){
    await run('scrollTo(0,0)');const shot=await b.call('Page.captureScreenshot',{captureBeyondViewport:name!=='history'});fs.writeFileSync(path.join(output,name+'-'+lang+'-'+width+'.png'),Buffer.from(shot.data,'base64'));
    const focus={preferences:'profile-editor',progression:'engagement-settings'}[name];if(focus)await run('document.getElementById('+JSON.stringify(focus)+').scrollIntoView({block:"start"})');
    const viewport=await b.call('Page.captureScreenshot',{captureBeyondViewport:false});fs.writeFileSync(path.join(output,name+'-'+lang+'-'+width+'-viewport.png'),Buffer.from(viewport.data,'base64'));
   }
  }}
 }
 async function nav(key){if(await run('getComputedStyle(document.getElementById("site-menu-toggle")).display!=="none"'))await b.click('#site-menu-toggle');await b.click('[data-nav="'+key+'"]');}
 async function choose(origin,region){await run('goTo(0);document.getElementById("destination-region").value='+JSON.stringify(region)+';document.getElementById("destination-region").dispatchEvent(new Event("change"));document.getElementById("departure-origin").value='+JSON.stringify(origin)+';document.getElementById("departure-origin").dispatchEvent(new Event("change"))');}
 async function recommend(){await b.click('#recommendation-button');await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');}
 try{
  await visit('index.html');check(await run('document.documentElement.lang==="ja"'),'Japanese default');await b.wait('document.querySelector("#home-photo img")?.naturalWidth>0');
  const colors=await run('Object.fromEntries(["paper","ink","muted","green","earth"].map(k=>[k,getComputedStyle(document.documentElement).getPropertyValue("--"+k).trim()]))');
  const luminance=hex=>{const rgb=hex.slice(1).match(/../g).map(v=>parseInt(v,16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722;};
  check(['ink','muted','green','earth'].every(k=>(luminance(colors.paper)+.05)/(luminance(colors[k])+.05)>=4.5),'body and small-text palette contrast at least4.5to1');
  check(apiCalls===0,'public homepage no private/API reads');check(await run('document.querySelector("#home-photo img").src.endsWith("kappa_bridge.webp")'),'Kappa Bridge primary hero');
  check(await run('Math.abs(document.querySelector(".home-art").getBoundingClientRect().width-document.documentElement.clientWidth)<1'),'full content-viewport landscape');
  await frame('homepage');
  await b.call('Emulation.setDeviceMetricsOverride',{width:390,height:844,mobile:true,deviceScaleFactor:1});
  const menuCalls=providerPosts;await b.click('#site-menu-toggle');check(await run('document.getElementById("site-menu-toggle").getAttribute("aria-expanded")==="true"'),'mobile menu opens');
  await b.call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});await b.call('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
  check(await run('document.getElementById("site-menu-toggle").getAttribute("aria-expanded")==="false"&&document.activeElement.id==="site-menu-toggle"'),'Escape closes and returns focus');check(providerPosts===menuCalls,'menu no provider work');
  await visit('login.html');check(await run('!document.querySelector(".top-label,.statusbar")'),'auth device/prototype shell removed');await frame('login');
  await visit('register.html');await frame('registration');check(await run('!!document.querySelector("input[name=consent][required]")'),'consent preserved');
  await visit('login.html');await b.click('#demo-entry');await b.wait('typeof authReady!=="undefined"&&authReady&&document.getElementById("departure-origin").options.length===15');
  check(await run('!document.querySelector(".top-label,.statusbar,.bottomnav")&&getComputedStyle(document.querySelector(".app-shell")).borderTopWidth==="0px"'),'application frame removed');
  check(await run('document.getElementById("stress-slider").min==="0"&&document.getElementById("stress-slider").max==="10"&&document.getElementById("stress-slider").value==="7"&&document.getElementById("fatigue-slider").value==="6"&&document.getElementById("social-slider").min==="-5"'),'ranges/defaults unchanged');
  check(await run('[...document.querySelectorAll("[data-registered-only]")].every(e=>e.hidden)'),'demo no private navigation');
  await run('HealingPathSite.openHistory()');check(privateReads===0,'demo history guard makes no private request');
  await frame('discover');
  await choose('osaka-umeda','osaka');await recommend();check(await run('HealingPathOrigin.get().mode==="travel_adjusted"'),'real adjusted response');
  const canonical=await run('JSON.stringify(HealingPathOrigin.get())');await frame('results-adjusted');
  check(await run('[...document.querySelectorAll(".recommendation-card .score-list")].every(e=>e.closest("details")&&!e.closest("details").open)'),'science available inside collapsed explanations');
  check(await run('JSON.stringify(HealingPathOrigin.get())')===canonical,'presentation never mutates results');
  await b.click('.detail-button');await b.wait('cur===2&&!!document.querySelector("#detail-image .image-changes")');await frame('detail');
  check(await run('document.querySelectorAll(".detail-screen .primary-btn").length===1&&!!document.getElementById("detail-access-cta")&&!document.getElementById("origin-detail-access").hidden'),'same detail layout and one Access CTA for regional discoveries');
  await fetch(api+'/api/test-transit',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"scenario":"partial"}'});await choose('tokyo-station','tokyo');await recommend();await frame('results-mixed');
  check(await run('HealingPathOrigin.get().recommendations.length===3&&HealingPathOrigin.get().environmental_discovery.length===3&&document.querySelectorAll(".origin-result-group").length===2'),'mixed result meanings remain separate');
  await fetch(api+'/api/test-transit',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"scenario":"disabled"}'});await choose('tokyo-station','tokyo');await recommend();await frame('results-environmental');
  check(await run('HealingPathOrigin.get().environmental_discovery.every(r=>r.travel_time_min===null&&r.feasibility===null&&r.final_score===null)'),'no unknown travel fabricated');
  await nav('discover');check(privateReads===0,'demo has never fetched history');
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:80,transport_mode:'walk'});await b.wait('document.getElementById("departure-origin").options.length===15');
  await choose('legacy_reference','kobe');await recommend();
  const internal=await run('currentRecommendations.find(r=>'+JSON.stringify(JSON.parse(fs.readFileSync('data/journey_metadata.json','utf8')).filter(d=>d.arrival).map(d=>d.spot_id))+'.includes(r.spot_id)).spot_id');
  await b.click('[data-spot-id="'+internal+'"] .detail-button');await b.wait('cur===2');await b.click('#detail-access-cta');await b.wait('!document.getElementById("activity-panel").hidden');await frame('journey');
  await nav('preferences');check(await run('document.getElementById("profile-editor").open'),'preferences navigation works');
  await run('document.getElementById("profile-editor").scrollIntoView({block:"start"})');await frame('preferences');
  check(await run('document.querySelector("#profile-form [name=green_pref]").value==="0.55"'),'canonical precision retained');
  await run('document.getElementById("engagement-settings").open=true;document.getElementById("engagement-settings").scrollIntoView({block:"start"})');await frame('progression');
  const providerBeforeHistory=providerPosts;await nav('history');await b.wait('document.getElementById("history-dialog").open&&document.querySelectorAll(".history-entry").length===1');await frame('history');
  check(providerPosts===providerBeforeHistory,'history read triggers no provider');check(await run('document.querySelector(".history-entry h3").textContent.length>0'),'canonical participant-owned history displayed');
  const historyView=await run('cur');await b.call('Input.dispatchKeyEvent',{type:'keyDown',key:'5',code:'Digit5',windowsVirtualKeyCode:53});await b.call('Input.dispatchKeyEvent',{type:'keyUp',key:'5',code:'Digit5',windowsVirtualKeyCode:53});check(await run('cur')===historyView,'dialog prevents background navigation');
  await b.click('#history-dialog button');await b.wait('!document.getElementById("history-dialog").open&&document.getElementById("history-list").children.length===0');check(await run('!document.getElementById("history-dialog").open'),'history closes');
  check(await run('document.getElementById("history-list").children.length===0'),'closing history clears private DOM');
  await nav('account');await run('document.getElementById("account-controls").scrollIntoView()');await frame('account',false);
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>["healingPathMode","healingPathLocale"].includes(k))'),'no new sensitive persistence');
  await b.call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});check(await run('getComputedStyle(document.querySelector(".primary-btn")).transitionDuration==="0s"'),'reduced motion');
  await fetch(api+'/api/test-auth/expire',{method:'POST'});await nav('history');await b.wait('document.readyState==="complete"&&!!document.getElementById("loginForm")');
  check(await run('!document.getElementById("history-dialog")&&!document.querySelector("[data-registered-only]")'),'expired history returns to public sign-in without private records');
  check(errors===0&&external===0,'no JS exceptions or external provider/resources');
  fs.writeFileSync(path.join(output,'review.json'),JSON.stringify({checks,widths:[320,390,768,1024,1440],languages:['ja','en'],provider:'offline-only'},null,2));
  console.log('Product UI: PASS ('+checks+' checks). Screenshots: '+output);
 }finally{await fetch(api+'/api/test-transit',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"scenario":"success"}'});await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
