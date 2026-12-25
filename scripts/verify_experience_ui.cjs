// Actual production page + migrated isolated backend. Synthetic accounts/origin only.
const assert=require('node:assert/strict'),fs=require('node:fs');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
const api='http://127.0.0.1:8001',front='http://127.0.0.1:5500';
const metadata=JSON.parse(fs.readFileSync('data/journey_metadata.json','utf8'));
let checks=0;function check(v,label){assert(v,label);checks++}
(async()=>{
 const counts=()=>fetch(api+'/api/test-auth').then(r=>r.json());
 check((await counts()).backend==='isolated-auth','isolated migrated backend');
 await fetch(api+'/api/test-journey',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({map_key:false})});
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 let creates=[],routes=[],patches=[],demoPosts=0,exceptions=0,loseResponse=false,interceptError=false;
 b.listen(e=>{
  if(e.method==='Runtime.exceptionThrown')exceptions++;
  if(e.method==='Network.requestWillBeSent'){
   const r=e.params.request;
   if(r.method==='POST'&&r.url.endsWith('/api/experiences'))creates.push(JSON.parse(r.postData));
   if(r.method==='POST'&&/\/api\/experiences\/[^/]+\/journey$/.test(r.url))routes.push(r.url);
   if(r.method==='PATCH')patches.push(r.url);
   if(r.method==='POST'&&r.url.endsWith('/api/recommendations'))demoPosts++;
  }
  if(e.method==='Fetch.requestPaused'){
   const p=e.params;const action=loseResponse?(loseResponse=false,b.call('Fetch.failRequest',{requestId:p.requestId,errorReason:'Failed'})):b.call('Fetch.continueRequest',{requestId:p.requestId});action.catch(()=>interceptError=true);
  }
 });
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)+';window.geoCalls=0;Object.defineProperty(navigator,"geolocation",{value:{getCurrentPosition(ok){geoCalls++;ok({coords:{latitude:34.694,longitude:135.195,accuracy:20}})}}});'});
 const history=id=>b.evaluate('HealingPathAuth.request('+JSON.stringify('/api/experiences/'+id)+')');
 const list=()=>b.evaluate('HealingPathAuth.request("/api/experiences")');
 const active=()=>b.evaluate('activeExperience.get()');
 async function submit(text=''){
  await b.evaluate('goTo(0);document.getElementById("emotion-text").value='+JSON.stringify(text));
  await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait("cur===1&&!document.getElementById('recommendation-button').disabled");return (await active()).id;
 }
 async function select(id){await b.evaluate('selectRecommendation({spot_id:'+JSON.stringify(id)+'})');await b.wait('cur===2');}
 async function enter(){await b.click('.detail-screen .primary-btn');await b.wait("!document.getElementById('activity-panel').hidden");}
 async function persisted(expression){await b.wait('(async()=>{const h=await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id);return '+expression+'})()');}
 try{
  await b.call('Page.navigate',{url:front+'/login.html'});await b.wait("document.readyState==='complete'&&!!document.getElementById('demo-entry')");await b.click('#demo-entry');await b.wait("typeof authReady!=='undefined'&&authReady");
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:120,transport_mode:'walk'});
  const first=await submit('synthetic raw emotion PRIVACY_MARKER');
  check(creates.length===1&&demoPosts===0,'registered canonical endpoint');
  check(Object.keys(creates[0]).sort().join(',')==='client_request_id,current_state,emotion_text','no browser profile override');
  check(await b.evaluate('currentRecommendations.length===6&&document.querySelectorAll(".recommendation-card").length===6'),'Top 6 actual display');
  let h=await history(first);check(h.profile_snapshot.base.green_pref===.55&&h.profile_snapshot.base.water_pref===.6&&h.profile_snapshot.base.open_pref===.65,'canonical exact DB preferences');
  check(!JSON.stringify(h).includes('PRIVACY_MARKER'),'raw text absent from history');
  check(h.top6_snapshot.map(r=>r.spot_id).join(',')===(await b.evaluate('currentRecommendations.map(r=>r.spot_id).join(",")')),'display exposure matches snapshot');
  check(await b.evaluate('geoCalls===0'),'no location before explicit action');
  const internal=h.top6_snapshot.find(r=>metadata.find(d=>d.spot_id===r.spot_id).arrival).spot_id;
  const fallback=h.top6_snapshot.find(r=>!metadata.find(d=>d.spot_id===r.spot_id).arrival).spot_id;
  await select(internal);h=await history(first);check(h.selected_result.spot_id===internal&&h.selected_result.rank===h.top6_snapshot.find(r=>r.spot_id===internal).rank,'canonical selection persisted');
  await enter();await b.click('#journey-locate');await b.wait("!document.getElementById('journey-summary').hidden");
  check(routes.length===1&&routes[0].includes(first),'owned Journey linkage');
  h=await history(first);check(h.journey_practicality==='within_tolerance','server practicality persisted');
  for(const key of ['latitude','longitude','accuracy','encoded_polyline','duration_seconds','distance_meters'])check(!JSON.stringify(h).includes(key),'no persisted '+key);
  check(await b.evaluate('!new URL(document.getElementById("journey-external").href).searchParams.has("origin")'),'external link omits origin');
  await b.click('#activity-arrived');await b.evaluate('document.getElementById("activity-duration").value="15"');await b.click('[data-readiness="short"]');await b.wait("!document.getElementById('activity-output').hidden");
  await persisted('h.readiness_mode==="short"&&h.activity_family!==null');h=await history(first);
  check(h.arrival_confirmed===true&&h.requested_duration_min===15&&h.activity_duration_min===5,'self-report and short cap stored');
  const oldFamily=h.activity_family;
  if(await b.evaluate('!!document.querySelector("#activity-alternatives button")')){
   await b.click('#activity-alternatives button');await persisted('h.activity_family!=='+JSON.stringify(oldFamily));check(true,'alternative selection persisted');
  }
  await b.evaluate('goTo(1)');await select(fallback);h=await history(first);check(h.activity_family===null&&h.journey_practicality==='unknown','selection resets dependent interaction');
  await enter();check(routes.length===1,'fallback makes no internal route request');
  check(await b.evaluate('document.getElementById("journey-external").href.startsWith("https://www.google.com/maps/")'),'fallback external navigation');
  await b.click('#activity-arrived');await b.click('[data-readiness="continue"]');await persisted('h.activity_family!==null');
  await b.click('#journey-reflection');await persisted('h.end_reason==="reflection"');check((await active()).ended,'reflection finalizes active record');
  await b.click('.screen:nth-child(5) .primary-btn');await b.wait('cur===0');check(await active()===null,'new cycle clears RAM context');
  const second=await submit();check(second!==first&&creates[1].client_request_id!==creates[0].client_request_id,'fresh logical UUID');
  await b.evaluate('document.getElementById("stress-slider").value=9');const third=await submit();
  check((await history(second)).end_reason==='new_experience','new recommendation ends previous cycle');
  check((await history(third)).state_snapshot.baseline.stress_level===9,'current sliders remain independent');
  check((await history(first)).profile_snapshot.base.green_pref===.55,'history remains immutable');
  await b.evaluate('startNewExperience()');await b.wait('activeExperience.get()===null');
  // Lose a real committed response, then retry the same logical input/UUID.
  const before=(await list()).experiences.length;
  loseResponse=true;await b.call('Fetch.enable',{patterns:[{urlPattern:'*/api/experiences',requestStage:'Response'}]});
  await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait("!document.getElementById('recommendation-button').disabled&&!!document.getElementById('recommendation-error').textContent");
  const lost=creates.at(-1).client_request_id;await b.call('Fetch.disable');
  await submit();check(creates.at(-1).client_request_id===lost,'uncertain production retry retains UUID');check((await list()).experiences.length===before+1,'retry creates exactly one history row');
  check(await b.evaluate('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>k==="healingPathMode")'),'no profile/experience/credential storage');
  const previous=patches.length;
  await fetch(api+'/api/test-auth/expire',{method:'POST'});
  await b.evaluate('selectRecommendation(currentRecommendations[0])');await b.wait("document.readyState==='complete'&&!!document.getElementById('loginForm')");
  check(await b.evaluate('location.hash==="#expired"'),'expired selection returns login');check(patches.length===previous+1,'expired write not retried on a newer context');
  const allBefore=await counts(),persistBefore=creates.length+patches.length+routes.length;
  await b.click('#demo-entry');await b.wait("typeof authReady!=='undefined'&&authReady");
  await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait('cur===1');await b.click('.detail-button');await enter();await b.click('#activity-arrived');await b.click('[data-readiness="short"]');
  check(creates.length+patches.length+routes.length===persistBefore&&demoPosts===1,'demo no persistence calls');
  check((await counts()).experiences===allBefore.experiences,'demo zero experience rows');
  check(await b.evaluate('activeExperience.get()===null&&currentRecommendations.length===6&&currentRecommendations.every(r=>r.final_score>0)'),'demo stays stateless with eligible result contract');
  check(!interceptError&&exceptions===0,'no unhandled browser exceptions');
  console.log('Experience production UI: PASS ('+checks+' checks)');
 }finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
