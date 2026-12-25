// Backend-auth replacement for legacy localStorage-account assertions.
const assert=require('node:assert/strict');
const {openBrowser}=require('./browser_cdp.cjs');
const api='http://127.0.0.1:8001',front='http://127.0.0.1:5500';
let checks=0;function check(v,label){assert(v,label);checks++}
(async()=>{
 check((await(await fetch(api+'/api/test-auth')).json()).backend==='isolated-auth','isolated backend');
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');let last,logouts=0;
 b.listen(e=>{if(e.method==='Network.requestWillBeSent'){const r=e.params.request;if(r.method==='POST'&&(r.url.endsWith('/api/recommendations')||r.url.endsWith('/api/experiences')))last=JSON.parse(r.postData);if(r.method==='POST'&&r.url.endsWith('/api/auth/logout'))logouts++;}});
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)});
 async function open(name){await b.call('Page.navigate',{url:front+'/'+name});await b.wait("document.readyState==='complete'");}
 async function submit(){await b.evaluate('goTo(0)');await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait("cur===1&&!document.querySelector('#recommendation-button').disabled");if(last.current_state){assert(!('profile' in last)&&!('max_accept_min' in last));last={state:last.current_state,profile:await b.evaluate('currentAnalysis.baseline_profile'),max_accept_min:await b.evaluate('recommendationContext.max_accept_min')};}return await b.evaluate('currentRecommendations');}
 async function privacy(){check(await b.evaluate('('+(()=>Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>k==='healingPathMode')).toString()+')()'),'only demo UI marker allowed');check(await b.evaluate("!location.search"),'no secrets in URL');}
 try{
 await open('HealingPath_Prototype.html');await b.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");check(true,'unauthenticated guard');
 await b.evaluate("localStorage.setItem('healingPathAccount',JSON.stringify({email:'legacy@example.test',password:'synthetic legacy password'}));sessionStorage.setItem('healingPathLoggedIn','true')");
 await open('HealingPath_Prototype.html');await b.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");await privacy();
 await open('register.html');await b.wait("!!document.querySelector('#registerForm')");
 const token="ui-"+require("node:crypto").randomBytes(8).toString("hex");
 async function fill(invite,confirmation='synthetic test passphrase'){
 await b.evaluate('('+((token,confirmation)=>{const f=document.querySelector('#registerForm');f.elements.participant_username.value=token;f.elements.password.value='synthetic test passphrase';f.elements.passwordConfirmation.value=confirmation;f.elements.green_pref.value='low';f.elements.water_pref.value='medium';f.elements.open_pref.value='high';f.elements.travel_time.value='30';f.elements.transport_mode.value='public_transport';f.elements.consent.checked=true;}).toString()+')('+JSON.stringify(invite)+','+JSON.stringify(confirmation)+')');}
 await fill(token,'mismatching passphrase');await b.click('#registerForm button');check(await b.evaluate("!!document.querySelector('#registerError').textContent"),'mismatch');
 let failureMode='register';
 b.listen(e=>{if(e.method==='Fetch.requestPaused')b.call('Fetch.failRequest',{requestId:e.params.requestId,errorReason:'Failed'}).catch(()=>{});});
 await b.call('Fetch.enable',{patterns:[{urlPattern:'*/api/auth/register'}]});
 await fill(token);await b.click('#registerForm button');await b.wait("!!document.querySelector('#registerError').textContent&&!document.querySelector('#registerForm button').disabled");check(await b.evaluate("document.querySelector('#registration-success').hidden"),'registration unavailable stays on form');await b.call('Fetch.disable');
 await fill('x'.repeat(43));await b.click('#registerForm button');await b.wait("!!document.querySelector('#registerError').textContent");check(true,'invalid username');
 await fill(token);await b.click('#registerForm button');await b.wait("!document.querySelector('#registration-success').hidden");
 const username=await b.evaluate("document.querySelector('#participant-created').textContent");check(username===token,'chosen username');check(await b.evaluate("document.querySelector('#registration-continue').disabled"),'acknowledgement required');await privacy();
 await b.call('Emulation.setDeviceMetricsOverride',{width:320,height:900,deviceScaleFactor:1,mobile:true});check(await b.evaluate('document.documentElement.scrollWidth<=innerWidth'),'registration success narrow layout');
 check(await b.evaluate("!document.querySelector('#password').value"),'sensitive DOM cleared');
 await b.click('#id-acknowledged');await b.click('#registration-continue');await b.wait("typeof authReady!=='undefined'&&authReady");check(await b.evaluate('document.querySelector("#participant-label").textContent')===username,'backend identity');
 check(await b.evaluate('document.documentElement.scrollWidth<=innerWidth'),'registered ID narrow layout');
 await b.call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
 await submit();check(JSON.stringify(last.profile)===JSON.stringify({green_pref:.25,water_pref:.5,open_pref:.75})&&last.max_accept_min===30,'mapped registered request');
 const baseline=await submit();
 for(const minutes of [15,120]){
 await b.evaluate('(async()=>{const {revision,...p}=await HealingPathAuth.request("/api/profile");return HealingPathAuth.write("/api/profile",{...p,max_accept_min:'+minutes+',expected_revision:revision},"PUT")})()');
 const result=await submit();check(last.max_accept_min===minutes,'travel tolerance');
 for(const r of result)check(Math.abs(r.distance_factor-Math.max(0,1-r.travel_time_min/(minutes*1.5)))<1e-12,'unchanged feasibility formula');}
 for(const key of ['green_pref','water_pref','open_pref']){
 await b.evaluate('(async()=>{const {revision,...p}=await HealingPathAuth.request("/api/profile");return HealingPathAuth.write("/api/profile",{...p,['+JSON.stringify(key)+']:0.1,expected_revision:revision},"PUT")})()');
 const changed=await submit();check(last.profile[key]===.1,'changed preference reaches request');check(changed.some(r=>baseline.some(x=>x.spot_id===r.spot_id&&x.match_score!==r.match_score)),'scores respond');}
 await require('./browser_site_helpers.cjs').clickSignout(b);await b.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");check(logouts===1,'backend logout');
 async function login(password){await b.evaluate('document.querySelector("#participant_username").value='+JSON.stringify(username)+';document.querySelector("#password").value='+JSON.stringify(password));await b.click('#loginForm button');}
 await b.call('Fetch.enable',{patterns:[{urlPattern:'*/api/auth/login'}]});await login('synthetic test passphrase');await b.wait("!!document.querySelector('#loginError').textContent&&!document.querySelector('#loginForm button').disabled");check(await b.evaluate("!document.querySelector('#password').value"),'login unavailable clears password');await b.call('Fetch.disable');
 await login('incorrect passphrase');await b.wait("!!document.querySelector('#loginError').textContent");check(true,'wrong login');
 await login('synthetic test passphrase');await b.wait("typeof authReady!=='undefined'&&authReady");check(true,'cookie login');await privacy();
 await b.evaluate("document.querySelector('#stress-slider').value=9;document.querySelector('#fatigue-slider').value=8;document.querySelector('#social-slider').value=-4");await submit();check(last.state.stress_level===9&&last.state.cognitive_fatigue===8&&last.state.social_need===-4,'sliders preserved');
 await fetch(api+'/api/test-auth/expire',{method:'POST'});await submit().catch(()=>{});await b.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");check(await b.evaluate("location.hash==='#expired'"),'expiry returns to login');
 const before=await(await fetch(api+'/api/test-auth')).json();await b.click('#demo-entry');await b.wait("typeof authReady!=='undefined'&&authReady");await submit();check(last.max_accept_min===60&&last.profile.green_pref===.7,'explicit demo defaults');const after=await(await fetch(api+'/api/test-auth')).json();check(before.users===after.users&&before.profiles===after.profiles,'demo no account/profile writes');await privacy();
 await require('./browser_site_helpers.cjs').clickSignout(b);await b.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");await login('synthetic test passphrase');await b.wait("typeof authReady!=='undefined'&&authReady");
 await b.evaluate("document.querySelector('#account-controls').open=true;const f=document.querySelector('#account-controls form');f.elements.current_password.value='synthetic test passphrase';f.querySelector('[type=checkbox]').checked=true");await b.click('#account-controls button');await b.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");check(true,'password-confirmed deletion');await privacy();
 console.log('Backend auth/profile production checks: PASS ('+checks+' checks)');
 }finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
