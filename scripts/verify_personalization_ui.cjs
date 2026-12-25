// Production UI, synthetic accounts, isolated migrated backend; no paid providers.
const assert=require('node:assert/strict');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
let checks=0;function check(v,s){assert(v,s);checks++}
(async()=>{
 const api='http://127.0.0.1:8001';check((await(await fetch(api+'/api/test-auth')).json()).backend==='isolated-auth','isolated backend');
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');let errors=0,posts=0,personalCalls=0,offline=false;
 b.listen(e=>{if(e.method==='Runtime.exceptionThrown')errors++;
  if(e.method==='Network.requestWillBeSent'){const r=e.params.request;if(r.url.includes('/api/personalization'))personalCalls++;if(r.method==='POST'&&r.url.endsWith('/feedback'))posts++;}
  if(e.method==='Fetch.requestPaused')b.call(offline?'Fetch.failRequest':'Fetch.continueRequest',offline?{requestId:e.params.requestId,errorReason:'Failed'}:{requestId:e.params.requestId}).catch(()=>{});
 });
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:"window.HEALINGPATH_API_BASE_URL='http://127.0.0.1:8001'"});
 const run=s=>b.evaluate(s),state=()=>run('HealingPathAuth.request("/api/personalization")'),history=()=>run('HealingPathAuth.request("/api/experiences/"+activeExperience.get().id)');
 async function panel(){await run('document.getElementById("profile-editor").open=true');await b.click('#personalization-refresh');await b.wait('HealingPathPersonalization.get()!==null&&!document.getElementById("personalization-refresh").disabled');}
 async function action(name){await panel();await b.click('#personalization-'+name);check(await run('!document.getElementById("personalization-confirm").hidden'),'confirmation '+name);await b.click('#personalization-apply');await b.wait('document.getElementById("personalization-confirm").hidden&&!document.getElementById("personalization-refresh").disabled');}
 async function recommend(){await run('goTo(0)');await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');await b.click('.detail-button');await b.wait('cur===2');}
 async function arrive(){await run('goTo(3)');await b.wait('!document.getElementById("activity-panel").hidden');await b.click('#activity-arrived');await b.click('[data-readiness="continue"]');await b.wait('(async()=>!!(await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id)).activity_family)()');}
 async function feedback(values){await run('goTo(4)');await b.wait('!document.getElementById("feedback-form").hidden');await run('('+((values)=>{for(const[k,v]of Object.entries(values))document.getElementById('feedback-form').elements[k].value=String(v);}).toString()+')('+JSON.stringify(values)+')');await b.click('#feedback-preview');await b.click('#feedback-send');await b.wait('document.getElementById("feedback-review").hidden');}
 async function result(){return run('HealingPathAuth.request("/api/experiences/"+activeExperience.get().id+"/feedback")');}
 try{
  await b.call('Page.navigate',{url:'http://127.0.0.1:5500/login.html'});await b.wait('document.readyState==="complete"&&!!document.getElementById("demo-entry")');await b.click('#demo-entry');await b.wait('typeof authReady!=="undefined"&&authReady');
  const demo=personalCalls;await run('HealingPathPersonalization.refresh()');check(personalCalls===demo,'demo no personalization API');check(await run('document.getElementById("profile-editor").hidden'),'demo hides panel');
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:120,transport_mode:'walk'});await panel();
  check(!(await state()).enabled,'default OFF');check(await run('document.getElementById("personalization-values").textContent.includes("0.550")'),'exact base display');
  await recommend();await arrive();await action('enable');await feedback({environment_match:5,choose_similar_again:true});
  check((await result()).feedback.personalization_processing.decision.reason==='PERSONALIZATION_DISABLED','late opt-in excluded');check((await state()).evidence_count===0,'no retroactive learning');
  await recommend();await arrive();const before=await history();await feedback({environment_match:5,choose_similar_again:true});
  let outcome=(await result()).feedback.personalization_processing;check(outcome.decision.reason==='APPLIED','real canonical applied');
  let s=await state();const features=outcome.decision.features;
  for(const [key,f]of [['green_pref','greenery'],['water_pref','water'],['open_pref','openness']])check(Math.abs(s.adjustments[key]-(features[f]===.5?0:.2*(2*features[f]-1)/8))<1e-12,'expected math '+key);
  check(await run('document.getElementById("feedback-status").textContent.includes("補正を更新")'),'truthful applied copy');await panel();
  for(const group of ['base','adjustments','personalized'])for(const key of ['green_pref','water_pref','open_pref'])check(await run('document.getElementById("personalization-values").textContent.includes('+JSON.stringify(s[group][key].toFixed(3))+')'),'canonical display '+group+key);
  const oldId=before.experience_id;await recommend();const next=await history();check(JSON.stringify(next.profile_snapshot.request)===JSON.stringify(s.personalized),'next canonical input');check(JSON.stringify(next.profile_snapshot.base)===JSON.stringify(s.base),'base unchanged');
  check(JSON.stringify((await run('HealingPathAuth.request("/api/experiences/'+oldId+'")')).profile_snapshot)===JSON.stringify(before.profile_snapshot),'historical immutable');
  const snapshot=JSON.stringify(next);await action('reset');check(Object.values((await state()).adjustments).every(v=>v===0),'reset zero');check(JSON.stringify(await history())===snapshot,'controls do not rewrite active experience');
  // Old experience predates reset and cannot train reset dimensions.
  await arrive();await feedback({environment_match:5,choose_similar_again:true});check((await result()).feedback.personalization_processing.decision.reason==='STALE_RESET_EPOCH','reset excludes old experience');
  await recommend();await arrive();await fetch(api+'/api/test-personalization',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"failure":true}'});await feedback({environment_match:5,choose_similar_again:true});
  check((await result()).feedback.personalization_processing.status==='pending','feedback durable pending');check(await run('!document.getElementById("feedback-process-retry").hidden'),'retry visible');const savedPosts=posts;
  await fetch(api+'/api/test-personalization',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"failure":false}'});await b.click('#feedback-process-retry');await b.wait('document.getElementById("feedback-process-retry").hidden');check(posts===savedPosts,'retry never resubmits feedback');s=await state();
  await run('HealingPathAuth.write("/api/experiences/"+activeExperience.get().id+"/feedback/process",{})');check(JSON.stringify(await state())===JSON.stringify(s),'duplicate retry no evidence increment');
  // The existing profile editor delegates dimension resets to the backend.
  await panel();await run('document.getElementById("profile-form").elements.green_pref.value="0.61"');await b.click('#profile-form button');await b.wait('!profileBusy');await panel();let edited=await state();
  check(edited.base.green_pref===.61&&edited.adjustments.green_pref===0,'manual green resets green');
  check(edited.adjustments.open_pref===s.adjustments.open_pref&&edited.dimension_counts.open===s.dimension_counts.open,'manual green retains open evidence');
  await run('document.getElementById("profile-form").elements.max_accept_min.value="100"');await b.click('#profile-form button');await b.wait('!profileBusy');await panel();check(JSON.stringify(await state())===JSON.stringify(edited),'travel only retains learning');
  await panel();await run('(async()=>{const s=await HealingPathAuth.request("/api/personalization");await HealingPathAuth.write("/api/personalization/reset",{expected_revision:s.revision})})()');await b.click('#personalization-disable');await b.click('#personalization-apply');await b.wait('document.getElementById("personalization-status").textContent.includes("別の操作")');check((await state()).enabled,'conflict never overwrites');
  await action('disable');check(!(await state()).enabled,'disabled');check(Object.values((await state()).adjustments).every(v=>v===0),'disabled zero');
  await recommend();await arrive();await feedback({environment_match:5,choose_similar_again:true});check(!(await state()).enabled,'feedback never auto enables');check(await run('document.getElementById("feedback-status").textContent.includes("無効")'),'disabled feedback copy');
  await action('enable');
  for(const values of [{overall_satisfaction:4},{environment_match:3,choose_similar_again:true},{environment_match:5,choose_similar_again:false}]){
   const count=(await state()).evidence_count;await recommend();await arrive();await feedback(values);check((await state()).evidence_count===count,'non-learning feedback keeps evidence');check(await run('document.getElementById("feedback-status").textContent.includes("補正は行われません")'),'no update copy');
  }
  await recommend();await feedback({overall_satisfaction:4});check((await result()).feedback.personalization_processing.decision.reason==='ARRIVAL_NOT_CONFIRMED','no arrival excluded');
  await panel();offline=true;await b.call('Fetch.enable',{patterns:[{urlPattern:'*/api/personalization*'}]});await b.click('#personalization-refresh');await b.wait('document.getElementById("personalization-status").textContent.includes("確認できません")');check(await run('HealingPathPersonalization.get()===null'),'failure clears stale display');await b.call('Fetch.disable');offline=false;await panel();
  for(const width of [320,390,768,1440]){await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});check(await run('document.documentElement.scrollWidth<=innerWidth'),'no overflow '+width);}
  check(await run('[...document.querySelectorAll("#personalization-panel button")].every(b=>b.type==="button"&&(b.closest("[hidden]")||b.getBoundingClientRect().height>=44))'),'native accessible touch buttons');
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>k==="healingPathMode")'),'no persistent cache');
  await fetch(api+'/api/test-auth/expire',{method:'POST'});await b.click('#personalization-refresh');await b.wait('!!document.getElementById("loginForm")');check(await run('location.hash==="#expired"'),'expiry recovery');check(errors===0,'no JS errors');
  console.log('Personalization production UI: PASS ('+checks+' checks); synthetic before/after '+JSON.stringify({base:s.base,adjustment:s.adjustments,personalized:s.personalized}));
 }finally{await fetch(api+'/api/test-personalization',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"failure":false}'});await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1});
