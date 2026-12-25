// Real production recommendation/Detail flow, real disposable auth DB, offline
// transit/analyzer fixtures. No Google/OpenAI calls or private/current locations.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
const front='http://127.0.0.1:5500',api='http://127.0.0.1:8001';let checks=0;
const check=(value,label)=>{assert(value,label);checks++;};
const scenario=value=>fetch(api+'/api/test-transit',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scenario:value})});
const state=()=>fetch(api+'/api/test-transit').then(r=>r.json());
(async()=>{
 check((await state()).provider==='offline-transit','explicit offline transit harness');await scenario('success');const initial=await state();
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-origin-ui-'));
 let errors=0,external=0,posts=0,lastBody=null,journeyPosts=0,pendingEnd=null,interceptEnd=false,syntheticRateLimit=false;const failures=[];
 b.listen(e=>{
  if(e.method==='Runtime.exceptionThrown'){errors++;console.error(e.params.exceptionDetails.exception?.description);}
  if(e.method==='Network.loadingFailed')failures.push({type:e.params.type,error:e.params.errorText});
  if(e.method==='Fetch.requestPaused'){
   const p=e.params;
   if(syntheticRateLimit&&p.request.method==='POST'&&p.request.url.endsWith('/api/discovery'))b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:429,responseHeaders:[{name:'Content-Type',value:'application/json'},{name:'Access-Control-Allow-Origin',value:front},{name:'Access-Control-Allow-Credentials',value:'true'}],body:Buffer.from('{"detail":"rate_limited"}').toString('base64')});
   else if(interceptEnd&&p.request.method==='PATCH'&&p.request.postData?.includes('new_experience'))pendingEnd=p.requestId;
   else b.call('Fetch.continueRequest',{requestId:p.requestId});
  }
  if(e.method==='Network.requestWillBeSent'){
   const r=e.params.request;if(/^https?:/.test(r.url)&&!r.url.startsWith(front)&&!r.url.startsWith(api))external++;
   if(r.url.endsWith('/api/discovery')&&r.method==='POST'){posts++;lastBody=JSON.parse(r.postData);}
   if(r.method==='POST'&&/\/journey$|\/journey\/route$/.test(r.url))journeyPosts++;
  }
 });
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)+';window.geoCalls=0;Object.defineProperty(navigator,"geolocation",{value:{getCurrentPosition(){geoCalls++}}});'});
 const run=s=>b.evaluate(s),pause=()=>run('new Promise(r=>setTimeout(r,80))');
 async function choose(origin,region){await run('goTo(0);document.getElementById("destination-region").value='+JSON.stringify(region)+';document.getElementById("destination-region").dispatchEvent(new Event("change"));document.getElementById("departure-origin").value='+JSON.stringify(origin)+';document.getElementById("departure-origin").dispatchEvent(new Event("change"))');}
 async function recommend(){await b.click('#recommendation-button');await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');return run('HealingPathOrigin.get()');}
 async function locale(value){const before=posts,calls=(await state()).calls;await run('HealingPathI18n.setLocale('+JSON.stringify(value)+')');await pause();check(posts===before&&(await state()).calls===calls,'locale causes no paid request');}
 async function detail(id){await b.click('[data-spot-id="'+id+'"] .detail-button');await b.wait('cur===2&&document.querySelector("#detail-image img")?.naturalWidth>0');if(id.startsWith('tokyo-')||id.startsWith('osaka-'))await b.wait('!!document.querySelector("#detail-image .image-changes")');}
 async function widths(label){for(const width of [320,390,768,1440]){await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});await pause();check(await run('document.documentElement.scrollWidth<=innerWidth'),'no overflow '+label+'/'+width);}}
 try{
  await b.call('Page.navigate',{url:front+'/login.html'});await b.wait('document.readyState==="complete"&&!!window.HealingPathAuth&&!!document.getElementById("demo-entry")');await b.click('#demo-entry');
  await b.wait('typeof authReady!=="undefined"&&authReady&&document.getElementById("departure-origin").options.length===15');
  check(await run('document.getElementById("departure-origin").value===""&&!document.getElementById("research-options").open'),'public station choice is default; research is advanced');
  await b.click('#research-options summary');await b.click('#research-reference');
  check(await run('document.getElementById("departure-origin").value==="legacy_reference"'),'research reference remains explicitly selectable');
  check((await(await fetch(api+'/api/discovery/locations')).json()).active_counts.tokyo===6,'Tokyo actually integrated');
  check((await(await fetch(api+'/api/discovery/locations')).json()).active_counts.osaka===6,'Osaka actually integrated');
  await recommend();check(await run('currentRecommendations.length===6&&recommendationContext.experience_id===null&&HealingPathOrigin.get()===null'),'legacy demo contract preserved');check((await state()).calls===initial.calls,'legacy reference makes no matrix call');
  await choose('osaka-umeda','osaka');
  const beforeFilter=posts;await run('document.getElementById("origin-filter").value="東京";document.getElementById("origin-filter").dispatchEvent(new Event("input"))');
  check(await run('[...document.getElementById("departure-origin").options].filter(o=>o.value&&!o.hidden&&!o.disabled&&o.value!=="osaka-umeda").length===5'),'Japanese regional local search');
  check(posts===beforeFilter&&(await state()).calls===initial.calls,'filter no route request');
  await run('document.getElementById("origin-filter").value="";document.getElementById("origin-filter").dispatchEvent(new Event("input"))');
  const values=await run('JSON.stringify([document.getElementById("departure-origin").value,document.getElementById("destination-region").value,document.getElementById("stress-slider").value])');
  await locale('en');await locale('ja');check(await run('JSON.stringify([document.getElementById("departure-origin").value,document.getElementById("destination-region").value,document.getElementById("stress-slider").value])')===values,'locale preserves origin/region/current inputs');
  let data=await recommend();check(data.mode==='travel_adjusted'&&data.recommendations.length===6&&!data.environmental_discovery.length,'Osaka six full-feasibility results');
  check(lastBody.origin_id==='osaka-umeda'&&lastBody.destination_region==='osaka'&&!('profile'in lastBody)&&!('latitude'in lastBody),'actual POST uses trusted IDs and no frontend profile');
  const first=data;check((await state()).elements===initial.elements+6,'only six matrix elements');
  for(const region of ['osaka','tokyo']){
   if(region==='tokyo'){await choose('tokyo-station','tokyo');data=await recommend();}
   check(data.recommendations.every(r=>r.provisional&&r.spot_id.startsWith(region+'-')),'regional candidates and provisional status '+region);
   await locale('en');await widths(region+' results');
   for(const row of data.recommendations){
    await detail(row.spot_id);
    check(await run('document.getElementById("detail-spot-name").textContent==='+JSON.stringify(row.display.en.name)),'actual bilingual destination detail '+row.spot_id);
    check(await run('document.querySelector("#detail-image .image-credit").textContent.includes("'+row.travel.provider+'")')===false,'photo attribution distinct from route provider');
    check(await run('!!document.querySelector("#detail-image .image-changes")&&document.querySelector("#detail-image img").alt.length>10'),'real photo and changes credit '+row.spot_id);
    await b.wait('document.querySelector("#origin-detail-access a").hasAttribute("href")');
    const links=await run('[...document.querySelectorAll("#origin-detail-access a")].map(a=>a.href)');
    const expected=await run('(async()=>{const p=(await HealingPathMaps.config()).map_origins[HealingPathOrigin.get().origin.origin_id];return p.latitude+","+p.longitude})()');
    check(links.length===2&&new URL(links[0]).searchParams.get('origin')===expected&&new URL(links[0]).searchParams.get('destination')===new URL(row.directions_url).searchParams.get('destination'),'external navigation uses selected public station and approved target '+row.spot_id);
    check(await run('!document.getElementById("origin-detail-access").hidden&&document.querySelectorAll(".detail-screen .primary-btn").length===1'),'shared detail access and one primary CTA '+row.spot_id);
    check(await run('document.getElementById("detail-reference-note").hidden&&document.getElementById("detail-analysis-summary").hidden'),'legacy reference disclosure hidden for transit '+row.spot_id);
    const beforeReason=(await state()).calls;await b.click('#detail-mechanism summary');check((await state()).calls===beforeReason,'explanation no provider '+row.spot_id);
    await b.click('#detail-access-cta');await b.wait('cur===3&&!document.getElementById("activity-panel").hidden');
    check(await run('geoCalls===0&&document.getElementById("journey-locate").disabled'),'shared Access preserves external-only route policy '+row.spot_id);
    await b.click('.journey-screen>.back-link');await b.click('.detail-topbar button');await b.wait('cur===1');
   }
   await detail(data.recommendations[0].spot_id);await widths(region+' detail');const shot=await b.call('Page.captureScreenshot');fs.writeFileSync(path.join(output,region+'.png'),Buffer.from(shot.data,'base64'));
  }
  await choose('tokyo-station','osaka');data=await recommend();const original=new Map(first.recommendations.map(r=>[r.spot_id,r]));
  check(JSON.stringify(first.user_need_vector)===JSON.stringify(data.user_need_vector),'origin does not alter environmental inputs');
  check(data.recommendations.every(r=>r.travel_time_min>original.get(r.spot_id).travel_time_min),'different origin changes actual duration input');
  check(data.recommendations.some(r=>r.final_score!==original.get(r.spot_id).final_score),'different duration changes unchanged scoring output');
  await scenario('partial');await choose('tokyo-station','tokyo');data=await recommend();check(data.mode==='mixed'&&data.recommendations.length===3&&data.environmental_discovery.length===3,'partial routes shown in separate groups');
  await scenario('disabled');const disabledCalls=(await state()).calls;await choose('osaka-umeda','osaka');data=await recommend();
  check(data.mode==='environment_only'&&!data.recommendations.length&&data.environmental_discovery.length===6,'disabled provider usable environmental discovery');
  check((await state()).calls===disabledCalls,'disabled provider never invoked');
  check(data.environmental_discovery.every(r=>r.travel_time_min===null&&r.final_score===null&&r.feasibility===null),'unknown never zero or full feasibility');
  await locale('en');check(await run('document.getElementById("origin-result-summary").textContent.includes("not calculated")'),'visible truthful fallback');await widths('fallback');
  await detail(data.environmental_discovery[0].spot_id);check(await run('document.getElementById("detail-scores").querySelectorAll("progress").length===1'),'fallback only match score');
  for(const error of ['timeout','quota_limited','provider_error']){await scenario(error);await choose('tokyo-station','tokyo');data=await recommend();check(data.mode==='environment_only'&&data.environmental_discovery.length===6,error+' recoverable discovery');}
  syntheticRateLimit=true;await b.call('Fetch.enable',{patterns:[{urlPattern:'*/api/discovery'}]});await choose('osaka-umeda','osaka');
  const beforeRateLimit=(await state()).calls;await b.click('#recommendation-button');await b.wait('!document.getElementById("recommendation-button").disabled&&document.getElementById("recommendation-error").textContent.length>0');
  check(await run('document.getElementById("recommendation-error").textContent.includes("Too many requests")'),'admission429 has recoverable localized message');
  check((await state()).calls===beforeRateLimit,'admission429 makes no route request');syntheticRateLimit=false;await b.call('Fetch.disable');
  await scenario('long');await choose('osaka-umeda','tokyo');data=await recommend();check(data.status==='no_match'&&!data.recommendations.length&&!data.environmental_discovery.length,'known long travel is ineligible, not unknown discovery');
  await scenario('success');await choose('kobe-sannomiya','kobe');data=await recommend();check(data.mode==='mixed'&&data.recommendations.length===6&&data.environmental_discovery.length===6,'Kobe original reviewed-route boundary retained');
  await detail(data.recommendations[0].spot_id);await locale('en');check(!/[\u3040-\u9fff]/.test(await run('document.getElementById("origin-detail-access").textContent')),'existing access caveats translated in English');
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:80,transport_mode:'public_transport'});
  await b.wait('document.getElementById("departure-origin").options.length===15');
  await choose('legacy_reference','kobe');await recommend();const oldId=await run('activeExperience.get().id');
  const before=await run('HealingPathAuth.request("/api/experiences/'+oldId+'")');
  await choose('shibuya','tokyo');const text=JSON.parse(fs.readFileSync('tests/fixtures/text_interpretation_ja.json','utf8')).find(r=>r.id==='combined').text;
  await run('document.getElementById("emotion-text").value='+JSON.stringify(text));data=await recommend();
  check(lastBody.mode==='registered'&&lastBody.origin_id==='shibuya'&&!('profile'in lastBody),'registered request uses canonical backend ownership');
  check(data.profile_context.base.green_pref===.55&&data.profile_context.base.water_pref===.6&&data.profile_context.base.open_pref===.65&&data.max_accept_min===80,'exact canonical non-rubric preferences preserved');
  const profile=await run('HealingPathAuth.request("/api/profile")');check(profile.green_pref===.55&&profile.water_pref===.6&&profile.open_pref===.65,'temporary text steps never mutate profile');
  check(data.analysis.status==='applied'&&await run('activeExperience.get()===null'),'bounded text applied, no fake experience record');
  const after=await run('HealingPathAuth.request("/api/experiences/'+oldId+'")');
  check(['versions','state_snapshot','profile_snapshot','analysis_snapshot','top6_snapshot'].every(k=>JSON.stringify(before[k])===JSON.stringify(after[k])),'historical snapshot remains exact with no new origin metadata');
  const history=await run('HealingPathAuth.request("/api/experiences")');check(history.experiences.length===1,'regional discoveries do not become experience/feedback evidence');
  await detail(data.recommendations[0].spot_id);await locale('ja');await locale('en');check(await run('document.getElementById("departure-origin").value==="shibuya"'),'registered origin preserved');
  await choose('legacy_reference','kobe');await run('document.getElementById("emotion-text").value=""');await recommend();await b.click('.detail-button');await b.wait('cur===2');
  check(await run('!document.getElementById("detail-spot-name").hasAttribute("data-i18n-ignore")&&!document.getElementById("origin-detail-access").hidden'),'research uses the same access panel while preserving its localizer');
  // Hold a real legacy end PATCH while the participant changes origin. The
  // cancelled request must restore the action button and not submit stale work.
  interceptEnd=true;
  await b.call('Fetch.enable',{patterns:[{urlPattern:'*/api/experiences/*'}]});
  await choose('osaka-umeda','osaka');await b.click('#recommendation-button');
  for(let attempt=0;attempt<100&&!pendingEnd;attempt++)await pause();
  check(!!pendingEnd,'actual experience-end request held');
  await run('document.getElementById("departure-origin").value="tokyo-station";document.getElementById("departure-origin").dispatchEvent(new Event("change"))');
  await b.call('Fetch.continueRequest',{requestId:pendingEnd});await b.wait('!document.getElementById("recommendation-button").disabled');
  check(await run('cur===0'),'changed origin cancels stale submit without locking UI');await b.call('Fetch.disable');interceptEnd=false;
  data=await recommend();check(data.origin.origin_id==='tokyo-station','next deliberate request uses newly selected origin');
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>["healingPathMode","healingPathLocale","healingpath.navigation.v1"].includes(k))&&!JSON.stringify(sessionStorage).includes("latitude")&&!JSON.stringify(sessionStorage).includes("longitude")'),'only safe navigation IDs and mode/locale persist, no profile/GPS');
  // Use the real expired-session API outcome; hold only navigation so cleared
  // RAM can be inspected before the normal login redirect destroys the page.
  await run('window.expiredRedirect=false;HealingPathAuth.loginRequired=()=>{expiredRedirect=true}');
  await fetch(api+'/api/test-auth/expire',{method:'POST'});
  await run('HealingPathOrigin.request({stress_level:7,cognitive_fatigue:6,social_need:0},"").catch(()=>{})');
  check(await run('expiredRedirect&&!authReady&&activeProfile.get()===null&&HealingPathOrigin.get()===null&&currentAnalysis===null&&currentUserNeedVector.length===0&&currentRecommendations.length===0'),'session expiry clears profile and all regional RAM');
  check(await run('geoCalls===0')&&journeyPosts===0,'new regional flow never obtains GPS or routes walking');
  check(errors===0&&external===0,'no JS exceptions or external provider/network requests');
  console.log('Origin-aware production UI: PASS ('+checks+' checks). Screenshots: '+output);
 }catch(error){console.error('Diagnostic:',await run('({ready:document.readyState,auth:typeof authReady==="undefined"?null:authReady,registry:document.getElementById("origin-registry-status")?.textContent,options:document.getElementById("departure-origin")?.options.length})'),failures);throw error;
 }finally{await scenario('success');await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
