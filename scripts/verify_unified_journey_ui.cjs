// A2: real production UI/API with disposable fixture accounts and offline providers.
// Start scripts.serve_frontend (:5500) and tests/origin_browser_api (:8001).
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
const output=path.resolve('build/unified-journey-a2');
let checks=0,searches=0,writes=0;const screenshots=[],errors=[],coverage=[];
const check=(value,label)=>{assert(value,label);checks++;};
(async()=>{
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 const transport=await require('./browser_loopback.cjs').loopback(b);
 await b.call('Network.setBlockedURLs',{urls:['https://*']});
 b.listen(e=>{
  if(e.method==='Runtime.exceptionThrown')errors.push(e.params.exceptionDetails.exception?.description||'browser error');
  if(e.method==='Network.requestWillBeSent'){
   const r=e.params.request,p=new URL(r.url).pathname;
   if(r.method==='POST'&&/^\/api\/(recommendations|discovery|experiences(?:\/discovery)?)$/.test(p))searches++;
   if(['POST','PATCH','PUT','DELETE'].includes(r.method)&&p.startsWith('/api/experiences'))writes++;
  }
 });
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:`window.HEALINGPATH_API_BASE_URL='http://127.0.0.1:8001';window.geoCalls=0;Object.defineProperty(navigator,'geolocation',{value:{getCurrentPosition(){geoCalls++;throw new Error('A2 must not acquire location')}}});`});
 const run=s=>b.evaluate(s),ready=()=>b.wait('document.readyState==="complete"&&typeof authReady!=="undefined"&&authReady&&HealingPathNavigation.isReady()&&!document.getElementById("recommendation-button").disabled');
 async function choose(region,origin){
  await run(`goTo(0);document.getElementById('destination-region').value=${JSON.stringify(region)};document.getElementById('destination-region').dispatchEvent(new Event('change',{bubbles:true}))`);
  if(origin==='legacy_reference'){
   if(!await run('document.getElementById("research-options").open'))await b.click('#research-options summary');
   if(!await run('document.getElementById("research-reference").checked'))await b.click('#research-reference');
  }else await run(`document.getElementById('departure-origin').value=${JSON.stringify(origin)};document.getElementById('departure-origin').dispatchEvent(new Event('change',{bubbles:true}))`);
 }
 async function search(region,origin){
  await ready();await choose(region,origin);await b.click('#recommendation-button');await b.wait('cur===1');
  check(await run('!document.querySelector(".results-heading").hidden'),'shared results heading');
  check(await run('document.querySelector(".navigation-notice").hidden'),'new search is not mislabeled as an old restored preview');
  return run('currentRecommendations.map(r=>r.spot_id)');
 }
 async function step(n){
  await b.wait('cur==='+n);
  check(await run('document.querySelectorAll(".screen.is-active:not([hidden])").length===1'),'only one visible screen');
  check(await run('document.querySelectorAll("#experience-steps li").length===5&&document.querySelectorAll("#experience-steps [aria-current=step]").length===1&&[...document.querySelectorAll("#experience-steps li")].findIndex(e=>e.hasAttribute("aria-current"))==='+n),'shared five-step progress '+n);
 }
 async function access(){
  await b.click('#detail-access-cta');await b.wait('cur===3&&!document.getElementById("activity-panel").hidden');await step(3);
  await b.wait('document.getElementById("journey-external").hasAttribute("href")');
  check(await run('!document.getElementById("activity-arrived").checked&&document.getElementById("activity-output").hidden'),'entry creates no arrival/activity evidence');
  check(await run('document.getElementById("activity-duration").value==="15"'),'duration carried into Access');
  check(await run('new URL(document.getElementById("journey-external").href).searchParams.has("origin")'),'A1 explicit origin retained');
 }
 async function reload(n,id){
  const beforeSearch=searches,beforeWrites=writes;await b.call('Page.reload');await ready();await step(n);
  if(n===3)await b.wait('!document.getElementById("activity-panel").hidden');
  if(n===4)await b.wait('HealingPathAuth.demo()||!document.getElementById("feedback-reload").disabled');
  if(id)check(await run('selectedRecommendation.spot_id')===id,'reload retains selected spot');
  check(searches===beforeSearch&&writes===beforeWrites,'reload never searches or replays writes');
 }
 async function frame(name,locale,width){
  await run('HealingPathI18n.setLocale('+JSON.stringify(locale)+')');
  await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});
  await run('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
  check(await run('document.documentElement.scrollWidth<=innerWidth'),'responsive '+name+'/'+locale+'/'+width);
  const untranslated=locale==='en'?await run(`(()=>{const found=[],w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;while(n=w.nextNode()){const e=n.parentElement;if(e?.getClientRects().length&&!e.closest('script,style,[data-i18n-external],.locale-control')&&/[\\u3040-\\u9fff]/.test(n.data))found.push(n.data.trim())}return [...new Set(found)].filter(Boolean)})()`):[];
  check(locale==='en'?untranslated.length===0:await run('document.documentElement.lang==="ja"'),'translated '+name+'/'+locale+' '+JSON.stringify(untranslated));
  const file=name+'-'+locale+'-'+width+'.png';await run('scrollTo(0,0)');
  const shot=await b.call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});fs.mkdirSync(output,{recursive:true});fs.writeFileSync(path.join(output,file),Buffer.from(shot.data,'base64'));screenshots.push(file);
 }
 try{
  await b.call('Page.navigate',{url:'http://127.0.0.1:5500/HealingPath_Prototype.html'});await ready();await step(0);
  check(await run('document.getElementById("departure-origin").value===""&&!document.getElementById("research-options").open&&!document.getElementById("research-reference").checked'),'new public entry never silently selects research');
  check(await run('[...document.getElementById("departure-origin").options].find(o=>o.value==="legacy_reference").hidden'),'research absent from ordinary station choices');
  await reload(0);check(await run('!document.getElementById("research-reference").checked'),'blank input reload stays public');
  await frame('station-input','en',1440);await frame('station-input','ja',390);
  await choose('kobe','legacy_reference');await frame('research-input','en',1440);await frame('research-input','ja',390);
  await run(`HealingPathAuth.request('/api/test-transit',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scenario:'success'})})`);
  const cases=[['kobe','kobe-sannomiya'],['osaka','osaka-umeda'],['tokyo','tokyo-station'],['kobe','legacy_reference']];
  for(const registered of [false,true]){
   if(registered)await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:120,transport_mode:'walk'});
   for(const [region,origin]of cases){
    await b.call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,mobile:false,deviceScaleFactor:1});
    const ids=await search(region,origin),label=(registered?'registered':'guest')+'-'+(origin==='legacy_reference'?'reference':region);
    check(ids.length>0,'nonempty candidates '+label);await step(1);
    await frame(label+'-results','en',1440);await frame(label+'-results','ja',390);
    const beforeScores=await run('JSON.stringify(currentRecommendations)');let last;
    // Every exposed result in each flow can use the same CTA and Access UI.
    for(const id of ids){
     await b.click('[data-spot-id="'+id+'"] .detail-button');await step(2);last=id;
     check(await run('document.querySelectorAll(".detail-screen .primary-btn").length===1&&document.querySelector(".detail-screen .primary-btn").id==="detail-access-cta"'),'one primary detail CTA '+id);
     check(await run('!document.getElementById("origin-detail-access").hidden&&!!document.querySelector(".detail-environment #detail-vector")'),'same detail access/environment sections');
     await b.click('#next-step-panel button:nth-child(2)');await access();
     check(await run('document.getElementById("journey-show-reference").hidden')===(origin!=='legacy_reference'),'reference control only for reference data');
     if(origin!=='legacy_reference')check(await run('document.getElementById("journey-locate").disabled'),'no invented regional walking support');
     await b.click('.journey-screen>.back-link');await b.click('.detail-topbar button');await step(1);
    }
    await b.click('[data-spot-id="'+last+'"] .detail-button');await step(2);
    check(await run('JSON.stringify(currentRecommendations)')===beforeScores,'UI never changes result scores/order');
    const eid=await run('activeExperience.get()?.id||null');check(!!eid===registered,'correct persistence mode');
    await frame(label+'-detail','en',1440);await frame(label+'-detail','ja',390);
    await reload(2,last);check(await run('document.getElementById("research-reference").checked')===(origin==='legacy_reference'),'restored origin controls match source');
    await access();await frame(label+'-access','en',1440);await frame(label+'-access','ja',390);
    await reload(3,last);check(await run('document.getElementById("activity-duration").value==="15"'),'duration survives Access reload');
    check(await run('document.querySelectorAll("#activity-checklist input:checked").length===0'),'checklist is never restored as completion evidence');
    const historySearch=searches,historyWrites=writes;
    await run('history.back()');await b.wait('cur===2&&HealingPathNavigation.isReady()');
    await run('history.forward()');await b.wait('cur===3&&HealingPathNavigation.isReady()&&!document.getElementById("activity-panel").hidden');
    check(await run('selectedRecommendation.spot_id')===last&&searches===historySearch&&writes===historyWrites,'Back/Forward keeps context without writes');
    if(registered){
     await b.click('#activity-arrived');await b.click('[data-readiness="continue"]');await b.wait('!document.getElementById("activity-output").hidden');
     await b.wait('(async()=>{const r=await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id);return r.arrival_confirmed===true&&r.requested_duration_min===15})()');
    }
    if(!registered){await b.click('#activity-arrived');await b.click('[data-readiness="continue"]');await b.wait('!document.getElementById("activity-output").hidden');}
    check(await run('document.querySelectorAll("#activity-checklist input").length===3&&document.getElementById("activity-instruction").textContent.length>10'),'three clear steps retain the selected activity instruction');
    const beforeTicks=writes;
    await b.click('#activity-checklist input');
    check(await run('document.querySelectorAll("#activity-checklist input:checked").length===1'),'optional checklist can be ticked');
    await run('new Promise(r=>setTimeout(r,30))');check(writes===beforeTicks,'checklist ticks never send persistence requests');
    await b.click('[data-readiness="rest"]');
    check(await run('document.querySelectorAll("#activity-checklist input:checked").length===0'),'new activity choice clears checklist ticks');
    await b.click('#journey-reflection');await step(4);
    check(await run('document.getElementById("reflection-spot-name").textContent.length>0'),'selected spot shown in Reflection');
    if(registered){
     await b.wait('!document.getElementById("feedback-form").hidden');
     check(await run('(async()=>{const r=await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id);return r.selected_spot_id===selectedRecommendation.spot_id})()'),'owned selection retained');
     await run('document.getElementById("feedback-form").elements.overall_satisfaction.value="4"');await b.click('#feedback-preview');await b.click('#feedback-send');await b.wait('document.getElementById("feedback-fields").disabled&&document.getElementById("feedback-review").hidden');
     await b.wait('(async()=>{const r=await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id+"/feedback");return r.feedback?.overall_satisfaction===4})()');
    }else check(await run('document.getElementById("feedback-form").hidden&&document.getElementById("feedback-reload").hidden&&!!document.querySelector("#guest-feedback-access a")'),'honest guest preview, no save controls');
    await frame(label+'-reflection','en',1440);await frame(label+'-reflection','ja',390);
    if(registered&&origin!=='legacy_reference')check(await run('document.querySelector(".screen.is-active .experience-capability").textContent.includes("使いません")'),'regional learning limitations explicit');
    await reload(4,last);check(await run('activeExperience.get()?.id||null')===eid,'same owned experience after reflection reload');
    if(registered)check(await run('document.getElementById("feedback-fields").disabled'),'saved feedback read-only');
    check(await run('geoCalls===0'),'no automatic geolocation');
    coverage.push({registered,region,reference:origin==='legacy_reference',exposed:ids.length});
   }
  }
  check(errors.length===0,errors.join('\n'));transport();
  fs.writeFileSync(path.join(output,'report.json'),JSON.stringify({checks,coverage,screenshots,externalProviders:'blocked',status:'PASS'},null,2));
  console.log('Unified journey A2 browser PASS ('+checks+' checks, '+screenshots.length+' screenshots, synthetic providers)');
 }catch(e){console.error('VIEW',await run('JSON.stringify({view:window.cur,error:document.getElementById("recommendation-error")?.textContent,notice:document.querySelector(".navigation-notice")?.textContent})'));throw e;}
 finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
