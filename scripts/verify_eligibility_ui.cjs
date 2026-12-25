// Production pages + isolated real API/SQLite, synthetic accounts, offline providers only.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
const api='http://127.0.0.1:8001',front='http://127.0.0.1:5500';
let checks=0;function check(value,label){assert(value,label);checks++;}
(async()=>{
 check((await(await fetch(api+'/api/test-auth')).json()).backend==='isolated-auth','isolated synthetic database');
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-eligibility-'));
 let errors=0,paid=0,demoPersistence=0,last;
 b.listen(e=>{
  if(e.method==='Runtime.exceptionThrown')errors++;
  if(e.method==='Network.requestWillBeSent'){
   const r=e.params.request;if(/openai\.com|googleapis\.com/.test(r.url))paid++;
   if(r.method==='POST'&&r.url.endsWith('/api/experiences'))last=JSON.parse(r.postData);
   if(demoPhase&&/\/api\/(experiences|profile|personalization)/.test(r.url))demoPersistence++;
  }
 });
 let demoPhase=false;
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)});
 const run=s=>b.evaluate(s);
 async function submit(){await run('goTo(0)');await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');return run('({status:recommendationContext.status,rows:currentRecommendations,id:activeExperience.get()?.id})');}
 async function edit(values){
  await run('goTo(0);document.getElementById("profile-editor").open=true;'+Object.entries(values).map(([k,v])=>'document.getElementById("profile-form").elements['+JSON.stringify(k)+'].value='+JSON.stringify(String(v))+';').join(''));
  await b.click('#profile-form button[type="submit"]');await b.wait('!profileBusy&&document.getElementById("profile-status").textContent.includes("保存しました")');
  await run('document.getElementById("profile-editor").open=false');
 }
 async function widths(status){
  for(const width of [320,390,768,1440]){
   await b.call('Emulation.setDeviceMetricsOverride',{width,height:900,mobile:width<768,deviceScaleFactor:1});
   check(await run('document.documentElement.scrollWidth<=innerWidth'),'no overflow '+status+'/'+width);
   check(await run('document.querySelectorAll(".screen.is-active:not([hidden])").length===1'),'one active screen '+status+'/'+width);
   const shot=await b.call('Page.captureScreenshot',{captureBeyondViewport:false});fs.writeFileSync(path.join(output,status+'-'+width+'.png'),Buffer.from(shot.data,'base64'));
  }
 }
 try{
  await b.call('Page.navigate',{url:front+'/login.html'});await b.wait('document.readyState==="complete"');
  await registerProfile(b,{green_pref:.7,water_pref:.6,open_pref:.5,max_accept_min:60,transport_mode:'walk'});
  let data=await submit();check(data.status==='ok'&&data.rows.length===6,'ordinary six canonical positive results');
  const stale=data.rows[5];check(data.rows.every(r=>r.final_score>0),'all six positive');
  check(Object.keys(last).sort().join(',')==='client_request_id,current_state','registered request remains backend-canonical');
  await edit({max_accept_min:15});await run('document.getElementById("stress-slider").value=5;document.getElementById("fatigue-slider").value=5');
  data=await submit();check(data.status==='partial'&&data.rows.length===1,'T15 produces one eligible result');
  check(await run('document.querySelectorAll(".recommendation-card").length===1&&document.getElementById("result-count").textContent==="Top 1"'),'no blank/filler cards');
  check(await run('recommendationContext.explanation.spots.length===1&&!!document.querySelector(".explanation-panel")'),'partial explanation');
  await widths('partial');
  await b.click('.detail-button');await b.wait('cur===2');check(await run('selectedRecommendation.spot_id===currentRecommendations[0].spot_id'),'partial detail correct');
  await run('goTo(3)');check(await run('cur===3'),'partial Journey enters with valid selection');
  await edit({max_accept_min:10});data=await submit();check(data.status==='no_match'&&data.rows.length===0,'T10 no-match');
  const noMatchId=data.id;
  check(await run('!document.getElementById("recommendation-error").textContent&&document.getElementById("result-status").textContent.includes("見つかりませんでした")'),'condition message, no technical failure');
  check(await run('document.querySelectorAll(".recommendation-card").length===0&&recommendationContext.explanation.spots.length===0'),'no recommendation or fabricated score explanation');
  await run('selectRecommendation('+JSON.stringify(stale)+');goTo(3)');check(await run('cur===1&&selectedRecommendation===null'),'stale selection and Journey blocked');
  await run('goTo(4)');check(await run('cur===1'),'empty result cannot enter reflection');
  await widths('no_match');
  await b.click('#result-retry');check(await run('cur===0&&document.getElementById("profile-editor").open'),'recoverable input/profile action');
  check(await run('activeProfile.get().max_accept_min===10'),'no automatic tolerance relaxation');
  await run('document.getElementById("profile-editor").open=false');
  await edit({green_pref:0,water_pref:0,open_pref:0,max_accept_min:60});
  await run('document.getElementById("stress-slider").value=0;document.getElementById("fatigue-slider").value=0;document.getElementById("social-slider").value=5');
  data=await submit();check(data.status==='insufficient_need'&&data.rows.length===0,'zero canonical need distinguished');
  check(await run('currentUserNeedVector.every(v=>v===0)&&document.getElementById("result-status").textContent.includes("環境の優先度")'),'truthful nonjudgmental zero-need message');
  await widths('insufficient_need');
  await edit({green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:60});
  await run('document.getElementById("stress-slider").value=7;document.getElementById("fatigue-slider").value=6;document.getElementById("social-slider").value=0');
  data=await submit();check(data.status==='ok'&&data.rows.length===6,'retry after explicit edits restores recommendations');
  check(await run('currentAnalysis.baseline_profile.green_pref===.55'),'numeric profile precision retained');
  check(await run('(async()=>{const x=await HealingPathAuth.request("/api/experiences/'+noMatchId+'");return x.top6_snapshot.length===0&&x.selected_spot_id===null&&x.arrival_confirmed===null})()'),'empty historical snapshot remains unchanged');
  await run('goTo(0)');
  await b.call('Fetch.enable',{patterns:[{urlPattern:api+'/api/experiences',requestStage:'Request'}]});
  b.listen(e=>{if(e.method==='Fetch.requestPaused')b.call('Fetch.fulfillRequest',{requestId:e.params.requestId,responseCode:503,body:Buffer.from('{"detail":"synthetic_unavailable"}').toString('base64')});});
  await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait('!document.getElementById("recommendation-button").disabled&&!!document.getElementById("recommendation-error").textContent');
  check(await run('cur===0&&activeExperience.get()===null'),'server failure stays distinct from condition outcome');await b.call('Fetch.disable');
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>k==="healingPathMode")'),'no profile/experience/credentials in persistent browser storage');
  // New browser demo page uses the ordinary deterministic UI defaults.
  await b.call('Page.navigate',{url:front+'/login.html'});await b.wait('document.readyState==="complete"&&!!document.getElementById("demo-entry")');
  demoPhase=true;await b.click('#demo-entry');await b.wait('typeof authReady!=="undefined"&&authReady');
  const before=(await(await fetch(api+'/api/test-auth')).json()).experiences;
  data=await submit();check(data.status==='ok'&&data.rows.length===6,'demo deterministic six-positive defaults');
  check(demoPersistence===0,'demo calls no authenticated persistence endpoints');
  check((await(await fetch(api+'/api/test-auth')).json()).experiences===before,'demo creates no records');
  check(paid===0&&errors===0,'no paid-provider calls or JS exceptions');
  console.log('Eligibility production UI: PASS ('+checks+' checks). Synthetic screenshots: '+output);
 }finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
