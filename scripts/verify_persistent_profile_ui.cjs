// Production UI + real profile API; isolated auth_browser_api backend, no paid calls.
const assert=require('node:assert/strict');
const {openBrowser}=require('./browser_cdp.cjs');
const {registerProfile}=require('./browser_auth_helpers.cjs');
let checks=0;function check(v,label){assert(v,label);checks++;}
(async()=>{
 const api='http://127.0.0.1:8001';assert.equal((await(await fetch(api+'/api/test-auth')).json()).backend,'isolated-auth');
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 let methodFailure=null,kind=null,gets=0,puts=0,lastRequest,interceptError=false;
 b.listen(e=>{const p=e.params||{};
  if(e.method==='Network.requestWillBeSent'&&p.request.url.endsWith('/api/profile')){if(p.request.method==='GET')gets++;if(p.request.method==='PUT')puts++;}
  if(e.method==='Network.requestWillBeSent'&&(p.request.url.endsWith('/api/recommendations')||p.request.url.endsWith('/api/experiences'))&&p.request.method==='POST')lastRequest=JSON.parse(p.request.postData);
  if(e.method==='Fetch.requestPaused'){
   const action=p.request.method===methodFailure?(kind==='offline'?b.call('Fetch.failRequest',{requestId:p.requestId,errorReason:'Failed'}):b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:Number(kind),responseHeaders:[{name:'Content-Type',value:'application/json'},{name:'Access-Control-Allow-Origin',value:'http://127.0.0.1:5500'},{name:'Access-Control-Allow-Credentials',value:'true'}],body:Buffer.from('{"detail":"controlled_test_error"}').toString('base64')})):b.call('Fetch.continueRequest',{requestId:p.requestId});
   action.catch(()=>interceptError=true);
  }
 });
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)});
 const canonical=()=>b.evaluate("HealingPathAuth.request('/api/profile')");
 async function edit(values){await b.evaluate('('+((values)=>{document.getElementById('profile-editor').open=true;const f=document.getElementById('profile-form');for(const [k,v]of Object.entries(values))f.elements[k].value=String(v);}).toString()+')('+JSON.stringify(values)+')');}
 async function save(){await b.click('#profile-form button');await b.wait('!profileBusy');}
 async function submit(text=''){await b.evaluate('goTo(0);document.getElementById("emotion-text").value='+JSON.stringify(text));await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait("cur===1&&!document.querySelector('#recommendation-button').disabled");if(lastRequest.current_state){assert(!('profile' in lastRequest)&&!('max_accept_min' in lastRequest));lastRequest={state:lastRequest.current_state,profile:await b.evaluate('currentAnalysis.baseline_profile'),max_accept_min:await b.evaluate('recommendationContext.max_accept_min')};}return b.evaluate('currentAnalysis');}
 async function privacy(){check(await b.evaluate('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>k==="healingPathMode")'),'no persistent profile/credentials');}
 async function intercept(method,error){methodFailure=method;kind=error;await b.call('Fetch.enable',{patterns:[{urlPattern:'*/api/profile'}]});}
 async function resume(){await b.call('Fetch.disable');methodFailure=null;kind=null;}
 try{
  await b.call('Page.navigate',{url:'http://127.0.0.1:5500/login.html'});await b.wait("document.readyState==='complete'&&!!document.getElementById('demo-entry')");await b.click('#demo-entry');await b.wait("typeof authReady!=='undefined'&&authReady");
  await registerProfile(b,{green_pref:.55,water_pref:.60,open_pref:.65,max_accept_min:37.5,transport_mode:'car'});
  gets=0;await b.call('Page.reload');await b.wait("typeof authReady!=='undefined'&&authReady");check(gets===1,'one profile GET at startup');
  check(await b.evaluate("['green_pref','water_pref','open_pref'].map(k=>document.getElementById('profile-form').elements[k].value).join(',')==='0.55,0.6,0.65'"),'canonical non-rubric editor values');
  let p=await canonical();check(p.green_pref===.55&&p.water_pref===.6&&p.open_pref===.65,'DB precision');
  await submit();check(lastRequest.profile.green_pref===.55&&lastRequest.profile.water_pref===.6&&lastRequest.profile.open_pref===.65&&lastRequest.max_accept_min===37.5,'request precision');
  const f=p.revision;await edit({green_pref:.65,water_pref:.55,open_pref:.6,max_accept_min:45.5,transport_mode:'public_transport'});
  await b.evaluate("document.getElementById('fatigue-slider').value=8;document.getElementById('emotion-text').value='temporary draft'");await save();p=await canonical();check(p.revision===f+1&&p.green_pref===.65&&p.max_accept_min===45.5,'UI save increments canonical revision');
  check(await b.evaluate("document.getElementById('fatigue-slider').value==='8'&&document.getElementById('emotion-text').value==='temporary draft'"),'current inputs independent');
  await submit();check(lastRequest.profile.green_pref===.65&&lastRequest.max_accept_min===45.5&&lastRequest.state.cognitive_fatigue===8,'saved values and slider reach request');
  // Both clients have revision N. Another client's real PUT wins; editor must conflict.
  const stale=await canonical();await b.evaluate('(async()=>{const {revision,...p}=await HealingPathAuth.request("/api/profile");return HealingPathAuth.write("/api/profile",{...p,water_pref:.6,expected_revision:revision},"PUT")})()');
  await edit({green_pref:.9});await save();p=await canonical();check(p.revision===stale.revision+1&&p.green_pref===.65,'stale editor did not overwrite');
  check(await b.evaluate("document.getElementById('profile-status').textContent.includes('編集し直して')&&document.getElementById('profile-form').elements.green_pref.value==='0.65'"),'conflict reload and explanation');
  const before=puts;await edit({green_pref:1.1});await save();check(puts===before,'invalid UI prevents PUT');await edit({green_pref:.55});
  await intercept('PUT','422');await save();check(await b.evaluate("document.getElementById('recommendation-button').disabled&&activeProfile.get()===null"),'backend validation failure blocks stale profile');await resume();await b.click('#profile-retry');await b.wait("!profileBusy&&!!activeProfile.get()");check(await b.evaluate("!document.getElementById('recommendation-button').disabled"),'profile retry recovers');
  await intercept('PUT','403');await save();check(await b.evaluate("document.getElementById('profile-status').textContent.includes('再読込')"),'CSRF error recoverable');await resume();await b.click('#profile-retry');await b.wait('!profileBusy&&!!activeProfile.get()');
  await intercept('GET','offline');await b.call('Page.reload');await b.wait("document.getElementById('auth-retry')&&!document.getElementById('auth-retry').hidden");check(await b.evaluate("document.getElementById('recommendation-button').disabled&&activeProfile.get()===null"),'startup failure never defaults');await resume();await b.click('#auth-retry');await b.wait('authReady');
  await b.call('Emulation.setDeviceMetricsOverride',{width:320,height:1000,mobile:true,deviceScaleFactor:1});await edit({green_pref:.55,water_pref:.6,open_pref:.65});check(await b.evaluate('document.documentElement.scrollWidth<=innerWidth'),'profile editor mobile width');await save();
  const text='緑の多いところで過ごしたい。';
  // Registered synthetic fixture with explicit +1 greenery, no raw text persisted.
  const fixture=require('../tests/fixtures/text_interpretation_ja.json').find(r=>r.expected.green_pref_step===1);
  const beforeText=await canonical(),analysis=await submit(fixture.text),afterText=await canonical();
  check(analysis.effective_profile.green_pref===Math.min(1,beforeText.green_pref+.25),'temporary +.25 merge exact');check(JSON.stringify(beforeText)===JSON.stringify(afterText),'text never mutates persisted profile');await privacy();
  await intercept('PUT','401');await edit({green_pref:.65});await b.click('#profile-form button');await b.wait("document.readyState==='complete'&&!!document.getElementById('loginForm')");check(await b.evaluate("location.hash==='#expired'"),'profile update unauthorized returns login');await resume();
  gets=0;puts=0;await b.click('#demo-entry');await b.wait("typeof authReady!=='undefined'&&authReady");await submit();check(gets===0&&puts===0,'demo never calls profile endpoints');check(lastRequest.profile.green_pref===.7&&lastRequest.profile.water_pref===.6&&lastRequest.profile.open_pref===.5&&lastRequest.max_accept_min===60,'demo canonical defaults');await privacy();
  check(!interceptError,'controlled failures completed');console.log('Persistent profile production UI: PASS ('+checks+' checks)');
 }finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
