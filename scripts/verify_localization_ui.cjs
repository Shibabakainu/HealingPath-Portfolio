// Real production pages / isolated migrated backend. Synthetic inputs and offline providers only.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs');
const api='http://127.0.0.1:8001',front='http://127.0.0.1:5500';
let checks=0;function check(v,label){assert(v,label);checks++;}
const sdk=`(()=>{window.mapProbe={maps:0,lines:0,markers:[]};window.google={maps:{Map:class{constructor(){mapProbe.maps++}fitBounds(){}},marker:{AdvancedMarkerElement:class{constructor(v){this.title=v.title;mapProbe.markers.push(this)}}},Polyline:class{constructor(){mapProbe.lines++}setMap(){}setPath(){}},LatLngBounds:class{extend(){}},geometry:{encoding:{decodePath(){return [{lat:()=>34.65,lng:()=>135.11},{lat:()=>34.651,lng:()=>135.116}]}}}}};healingPathMapsReady()})()`;
(async()=>{
 check((await(await fetch(api+'/api/test-auth')).json()).backend==='isolated-auth','isolated offline backend');
 await fetch(api+'/api/test-journey',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scenario:'success',duration:600,map_key:true})});
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-localization-'));
 let requests=0,posts=0,errors=0,external=0,demoPhase=false,demoPrivate=0,requestBodies=[];
 b.listen(e=>{
  if(e.method==='Runtime.exceptionThrown')errors++;
  if(e.method==='Network.requestWillBeSent'){
   const r=e.params.request;if(r.url.includes('/api/')){requests++;if(r.method==='POST'||r.method==='PUT'||r.method==='PATCH'){posts++;if(r.postData&&/\/api\/(recommendations|experiences)$/.test(r.url))requestBodies.push(JSON.parse(r.postData));}}
   if(demoPhase&&/\/api\/(profile|experiences|personalization)/.test(r.url))demoPrivate++;
   if(/openai\.com/.test(r.url))external++;
  }
  if(e.method==='Fetch.requestPaused'){
   const p=e.params;if(p.request.url.includes('maps.googleapis.com/maps/api/js'))b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'text/javascript'}],body:Buffer.from(sdk).toString('base64')});
   else b.call('Fetch.continueRequest',{requestId:p.requestId});
  }
 });
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)+';window.geoCalls=0;Object.defineProperty(navigator,"geolocation",{configurable:true,value:{getCurrentPosition(ok){geoCalls++;setTimeout(()=>ok({coords:{latitude:34.65,longitude:135.11,accuracy:20}}),30)}}});'});
 await b.call('Fetch.enable',{patterns:[{urlPattern:'*maps.googleapis.com/maps/api/js*'}]});
 const run=s=>b.evaluate(s);
 async function settle(){await run('new Promise(r=>setTimeout(r,80))');}
 async function localized(label){await settle();const missing=await run('HealingPathI18n.untranslated()');check(missing.length===0,label+' untranslated: '+JSON.stringify(missing));}
 async function locale(value,quiet=true){
  await settle();const before=requests;
  await run('document.getElementById("locale-select").value='+JSON.stringify(value)+';document.getElementById("locale-select").dispatchEvent(new Event("change"))');
  check(await run('document.documentElement.lang==='+JSON.stringify(value)+'&&document.documentElement.dir==="ltr"'),'document language '+value);
  if(value==='en')await localized('locale '+value);else await settle();
  if(quiet)check(requests===before,'locale change makes no API/provider requests');
 }
 async function widths(name){
  for(const lang of ['ja','en']){
   await locale(lang);
   for(const width of [320,390,768,1440]){
    await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});
    check(await run('document.documentElement.scrollWidth<=innerWidth'),'no overflow '+name+'/'+lang+'/'+width);
    check(await run('document.getElementById("locale-select").getBoundingClientRect().height>=44'),'accessible locale control '+width);
    const shot=await b.call('Page.captureScreenshot',{captureBeyondViewport:true});fs.writeFileSync(path.join(output,name+'-'+lang+'-'+width+'.png'),Buffer.from(shot.data,'base64'));
   }
  }
 }
 async function recommend(text=''){
  await run('goTo(0);document.getElementById("emotion-text").value='+JSON.stringify(text));await b.click('#recommendation-button');await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');await settle();
 }
 async function profile(values){
  await run('goTo(0);document.getElementById("profile-editor").open=true;'+Object.entries(values).map(([k,v])=>'document.getElementById("profile-form").elements['+JSON.stringify(k)+'].value='+JSON.stringify(String(v))+';').join(''));
  await b.click('#profile-form button');await b.wait('!profileBusy&&!!activeProfile.get()');await run('document.getElementById("profile-editor").open=false');
 }
 try{
  await b.call('Page.navigate',{url:front+'/login.html'});await b.wait('document.readyState==="complete"&&!!window.HealingPathI18n');
  check(await run('document.documentElement.lang==="ja"&&sessionStorage.getItem("healingPathLocale")===null'),'Japanese default without locale storage write');
  await run('document.getElementById("password").value="synthetic secret input";document.getElementById("password").focus();document.getElementById("password").setSelectionRange(2,5)');
  await locale('en');check(await run('document.getElementById("password").value==="synthetic secret input"&&document.activeElement.id==="password"&&document.getElementById("password").selectionStart===2'),'password/focus/caret preserved');
  await run('document.getElementById("password").value="";document.getElementById("password").reportValidity()');check(await run('document.getElementById("password").validationMessage==="This field is required."'),'localized native required validation');
  await locale('ja');check(await run('document.getElementById("password").validationMessage==="必須項目です。"'),'validation switches back');await locale('en');
  await widths('login');
  await b.click('a[href="register.html"]');await b.wait('document.readyState==="complete"&&!!document.getElementById("registerForm")');check(await run('document.documentElement.lang==="en"'),'locale persists on registration navigation');await localized('registration');await widths('register');
  await locale('ja');await run('history.back()');await b.wait('document.readyState==="complete"&&!!document.getElementById("loginForm")&&document.documentElement.lang==="ja"');check(true,'Back navigation restores current session locale');
  await run('history.forward()');await b.wait('document.readyState==="complete"&&!!document.getElementById("registerForm")&&document.documentElement.lang==="ja"');check(true,'Forward navigation retains current locale');await locale('en');
  const token={invitation:"locale-"+require("node:crypto").randomBytes(8).toString("hex")};
  await run('('+((token)=>{const f=document.getElementById('registerForm');f.elements.participant_username.value=token;f.elements.password.value='synthetic test passphrase';f.elements.passwordConfirmation.value='synthetic test passphrase';f.elements.green_pref.value='low';f.elements.water_pref.value='medium';f.elements.open_pref.value='high';f.elements.travel_time.value='60';f.elements.transport_mode.value='walk';f.elements.consent.checked=true;}).toString()+')('+JSON.stringify(token.invitation)+')');
  await locale('ja');await locale('en');check(await run('document.getElementById("registerForm").elements.password.value==="synthetic test passphrase"&&document.getElementById("registerForm").elements.green_pref.value==="low"&&document.getElementById("registerForm").elements.consent.checked'),'registration inputs and consent preserved');
  await b.click('#registerForm button');await b.wait('!document.getElementById("registration-success").hidden');await localized('registration success');await b.click('#id-acknowledged');await b.click('#registration-continue');await b.wait('typeof authReady!=="undefined"&&authReady');
  const identity=await run('HealingPathAuth.request("/api/auth/me")');await localized('app startup');
  await profile({green_pref:.55,water_pref:.60,open_pref:.65});
  await run('document.getElementById("profile-editor").open=true;document.getElementById("profile-form").elements.green_pref.value="1.1"');
  await b.click('#profile-form button');check(await run('document.getElementById("profile-form").elements.green_pref.validationMessage==="Enter a value no greater than 1."'),'localized range validation');
  const revision=await run('activeProfile.get().revision');await profile({green_pref:.55});check(await run('activeProfile.get().revision')===revision+1,'corrected value clears stale localized validity');
  await run('document.getElementById("profile-editor").open=true');await b.wait('!!HealingPathPersonalization.get()');await localized('profile/personalization');await widths('profile');
  const saved=await run('JSON.stringify(activeProfile.get())');await locale('ja');await locale('en');check(await run('JSON.stringify(activeProfile.get())')===saved,'canonical profile precision preserved');
  await b.click('#personalization-enable');check(await run('!document.getElementById("personalization-confirm").hidden'),'enable confirmation visible');await locale('ja');await locale('en');check(await run('!document.getElementById("personalization-confirm").hidden'),'confirmation preserved');await b.click('#personalization-apply');await b.wait('HealingPathPersonalization.get()?.enabled===true');await run('document.getElementById("profile-editor").open=false');
  await run('document.getElementById("emotion-text").value="私的な合成入力";document.getElementById("stress-slider").value=9;document.getElementById("fatigue-slider").value=8;document.getElementById("social-slider").value=-2');
  await locale('ja');await locale('en');check(await run('document.getElementById("emotion-text").value==="私的な合成入力"&&document.getElementById("stress-slider").value==="9"&&document.getElementById("fatigue-slider").value==="8"&&document.getElementById("social-slider").value==="-2"'),'private input and sliders are untouched');
  await recommend();await localized('recommendations');
  const canonical=await run('JSON.stringify([currentRecommendations,recommendationContext.explanation,currentAnalysis,activeExperience.get(),getRecommendationSettings()])');
  await b.click('.recommendation-card summary');await widths('results');
  check(await run('JSON.stringify([currentRecommendations,recommendationContext.explanation,currentAnalysis,activeExperience.get(),getRecommendationSettings()])')===canonical,'ranking/explanations/state/session unchanged by translation');
  check(await run('document.querySelector(".spot-title").textContent===HealingPathI18n.spots[currentRecommendations[0].spot_id].en.name'),'English spot display from static metadata');
  check(await run('[...document.querySelectorAll(".recommendation-card:first-child meter")].every((m,i)=>m.value===(i%2?recommendationContext.explanation.spots[0].spot_vector[Math.floor(i/2)]:recommendationContext.explanation.need_vector[Math.floor(i/2)]))'),'exact canonical explanation meters');
  await b.click('.detail-button');await b.wait('cur===2');await localized('details');await widths('details');
  const destinations=JSON.parse(fs.readFileSync('data/journey_metadata.json','utf8'));
  const internal=await run('currentRecommendations.find(r=>'+JSON.stringify(destinations.filter(d=>d.arrival).map(d=>d.spot_id))+'.includes(r.spot_id)).spot_id');
  await run('selectRecommendation({spot_id:'+JSON.stringify(internal)+'})');await b.wait('cur===2');await b.click('.detail-screen .primary-btn');await b.wait('!document.getElementById("activity-panel").hidden');await localized('Journey before location');check(await run('geoCalls===0'),'no geolocation before explicit action');
  await b.click('#journey-locate');await b.wait('!document.getElementById("journey-summary").hidden&&!!window.mapProbe');await localized('walking route');
  const routeCounts=await run('JSON.stringify([geoCalls,mapProbe.maps,mapProbe.lines,mapProbe.markers.length])');await locale('ja');await locale('en');check(await run('JSON.stringify([geoCalls,mapProbe.maps,mapProbe.lines,mapProbe.markers.length])')===routeCounts,'locale does not reroute/recreate map/geolocate');check(await run('mapProbe.markers[1].title==="Your Location for This Route"'),'app-owned marker title localized');await widths('journey');
  await b.click('#activity-arrived');await b.click('[data-readiness="short"]');await b.wait('(async()=>!!(await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id)).activity_family)()');await localized('activity');
  const activity=await run('HealingPathAuth.request("/api/experiences/"+activeExperience.get().id)');await widths('activity');const after=await run('HealingPathAuth.request("/api/experiences/"+activeExperience.get().id)');check(JSON.stringify(after)===JSON.stringify(activity),'activity and arrival records unchanged');check(await run('document.getElementById("activity-arrived").checked&&document.querySelector("[data-readiness=short]").getAttribute("aria-pressed")==="true"'),'readiness controls preserved');
  await run('goTo(4)');await b.wait('!document.getElementById("feedback-form").hidden');await localized('feedback');await widths('feedback');
  await run('document.getElementById("feedback-form").elements.environment_match.value="5";document.getElementById("feedback-form").elements.choose_similar_again.value="true"');await b.click('#feedback-preview');await locale('ja');await locale('en');check(await run('!document.getElementById("feedback-review").hidden&&document.getElementById("feedback-form").elements.environment_match.value==="5"'),'feedback review and numeric answers preserved');
  await fetch(api+'/api/test-personalization',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"failure":true}'});await b.click('#feedback-send');await b.wait('document.getElementById("feedback-review").hidden');await localized('feedback pending');check(await run('document.getElementById("feedback-status").textContent.includes("saved")&&document.getElementById("feedback-status").textContent.includes("not finished")'),'saved feedback separate from pending learning');await locale('ja');await locale('en');
  await fetch(api+'/api/test-personalization',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"failure":false}'});await b.click('#feedback-process-retry');await b.wait('document.getElementById("feedback-process-retry").hidden');await localized('feedback processed');
  // Real async completion after a locale switch, using the existing delayed fake analyzer.
  await run('goTo(0);document.getElementById("emotion-text").value="遅延解析の合成テスト。"');await b.click('#recommendation-button');await b.wait('document.getElementById("recommendation-button").disabled');await locale('ja',false);await locale('en',false);await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');await localized('async analysis completion');check(await run('currentAnalysis.status==="applied"'),'protected fake analysis applied');
  for(const [limit,state,expected]of [[15,[5,5,0],'partial'],[10,[7,6,0],'no_match'],[60,[0,0,5],'insufficient_need']]){
   await profile(limit===60?{green_pref:0,water_pref:0,open_pref:0,max_accept_min:60}:{max_accept_min:limit});
   await run('document.getElementById("stress-slider").value='+state[0]+';document.getElementById("fatigue-slider").value='+state[1]+';document.getElementById("social-slider").value='+state[2]);
   await recommend();check(await run('recommendationContext.status==='+JSON.stringify(expected)),expected+' canonical status');await localized(expected);await locale('ja');await locale('en');
  }
  check((await run('HealingPathAuth.request("/api/auth/me")')).participant_username===identity.participant_username,'account identity preserved');
  check(requestBodies.filter(r=>r.current_state).every(r=>!('locale'in r)&&!('language'in r)&&!('profile'in r)),'registered request contracts unchanged');
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>["healingPathMode","healingPathLocale"].includes(k))&&["ja","en"].includes(sessionStorage.getItem("healingPathLocale"))'),'only non-sensitive locale/mode storage');
  await fetch(api+'/api/test-auth/expire',{method:'POST'});await run('goTo(0);reloadProfile()');await b.wait('document.readyState==="complete"&&!!document.getElementById("loginForm")');await localized('session expiry');check(await run('document.documentElement.lang==="en"'),'locale persists through auth recovery');
  demoPhase=true;await b.click('#demo-entry');await b.wait('typeof authReady!=="undefined"&&authReady');await recommend();check(await run('getRecommendationSettings().max_accept_min===60&&getRecommendationSettings().profile.green_pref===.7&&activeExperience.get()===null'),'demo deterministic defaults remain isolated');check(demoPrivate===0,'demo no authenticated persistence calls');
  const demoFallback=await run('currentRecommendations.find(r=>'+JSON.stringify(destinations.filter(d=>!d.arrival).map(d=>d.spot_id))+'.includes(r.spot_id)).spot_id');
  await run('selectRecommendation({spot_id:'+JSON.stringify(demoFallback)+'})');await b.wait('cur===2');await b.click('.detail-screen .primary-btn');await b.wait('!document.getElementById("activity-panel").hidden');await localized('external fallback');
  check(await run('document.getElementById("journey-status").textContent.includes("does not obtain your location")&&document.getElementById("journey-locate").disabled'),'English fallback boundary');
  const demoInternal=await run('currentRecommendations.find(r=>'+JSON.stringify(destinations.filter(d=>d.arrival).map(d=>d.spot_id))+'.includes(r.spot_id)).spot_id');
  await run('selectRecommendation({spot_id:'+JSON.stringify(demoInternal)+'})');await b.wait('cur===2');await b.click('.detail-screen .primary-btn');await b.wait('!document.getElementById("activity-panel").hidden');
  await run('document.getElementById("journey-mode").value="transit";document.getElementById("journey-mode").dispatchEvent(new Event("change"))');await b.wait('document.getElementById("journey-mode").value==="transit"&&!document.getElementById("activity-panel").hidden');await localized('unsupported transport');
  check(await run('document.getElementById("journey-status").textContent.includes("does not calculate routes for this mode")'),'English unsupported-mode caveat');
  await run('document.getElementById("journey-mode").value="walking";document.getElementById("journey-mode").dispatchEvent(new Event("change"));navigator.geolocation.getCurrentPosition=(ok,fail)=>{geoCalls++;fail({code:1})}');await b.wait('!document.getElementById("journey-locate").disabled');await b.click('#journey-locate');await b.wait('document.getElementById("journey-status").textContent.includes("denied")');await localized('permission denied');
  const deniedCalls=await run('geoCalls');await locale('ja');await locale('en');check(await run('geoCalls')===deniedCalls&&await run('document.getElementById("journey-locate").disabled'),'locale cannot repeat a denied permission request');
  check(errors===0&&external===0,'no JS exceptions or real OpenAI requests');
  console.log('Bilingual production UI: PASS ('+checks+' checks). Synthetic screenshots: '+output);
 }finally{await fetch(api+'/api/test-personalization',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"failure":false}'});await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
