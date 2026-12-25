// A4: real local UI/API and disposable DB; synthetic Maps/GPS only, no live providers.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
const output=path.resolve('build/acceptance-a4'),failures=[],screenshots=[],errors=[],coverage=[],consoleMessages=[];
let checks=0,sdkCalls=0,configMode='normal',writes=0,searches=0,holdSDK=false,pendingSDK;
function check(value,label){checks++;if(!value){failures.push(label);console.log('FAIL: '+label);}}
const sdk=`window.mapProbe={maps:0,markers:[],lines:0};window.google={maps:{Map:class{constructor(e){mapProbe.maps++;e.textContent='Offline Google Maps SDK fixture';}setCenter(){}setZoom(){}fitBounds(){}getMapCapabilities(){return{isAdvancedMarkersAvailable:true}}},marker:{AdvancedMarkerElement:class{constructor(v){Object.assign(this,v);mapProbe.markers.push(this)}}},Polyline:class{constructor(){mapProbe.lines++}setMap(){}setPath(){}},LatLngBounds:class{extend(){}},geometry:{encoding:{decodePath(){return[{lat:()=>34.65,lng:()=>135.1},{lat:()=>34.66,lng:()=>135.11}]}}}}};window.healingPathMapsReady();`;
(async()=>{const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
const transport=await require('./browser_loopback.cjs').loopback(b,async(p,u)=>{
 if(u.hostname==='maps.googleapis.com'){sdkCalls++;if(holdSDK){pendingSDK=p;return true;}await b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'text/javascript'}],body:Buffer.from(sdk).toString('base64')});return true;}
 if(u.pathname==='/api/journey/config'&&configMode!=='normal'){
  const data=await(await fetch(u)).json();
  if(configMode==='missing-key')data.maps.browser_api_key=null;
  if(configMode==='bad-destination')for(const p of Object.values(data.detail_destinations))p.latitude=NaN;
  await b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'application/json'},{name:'Access-Control-Allow-Origin',value:'http://127.0.0.1:5500'},{name:'Access-Control-Allow-Credentials',value:'true'}],body:Buffer.from(JSON.stringify(data)).toString('base64')});return true;
 }return false;
});
b.listen(e=>{if(e.method==='Runtime.exceptionThrown')errors.push(e.params.exceptionDetails.exception?.description||'browser error');if(e.method==='Network.requestWillBeSent'){
 const r=e.params.request,u=new URL(r.url);if(r.method==='POST'&&/^\/api\/(recommendations|discovery|experiences(?:\/discovery)?)$/.test(u.pathname))searches++;
 if(['POST','PATCH','PUT','DELETE'].includes(r.method)&&u.pathname.startsWith('/api/experiences'))writes++;
}if(e.method==='Runtime.consoleAPICalled')consoleMessages.push(JSON.stringify(e.params.args));});
await b.call('Page.addScriptToEvaluateOnNewDocument',{source:`window.HEALINGPATH_API_BASE_URL='http://127.0.0.1:8001';window.geoCalls=0;window.geoMode='success';Object.defineProperty(navigator,'geolocation',{configurable:true,value:{getCurrentPosition(ok,bad){geoCalls++;if(geoMode==='pending'){window.lateGPS=ok;return;}if(geoMode==='denied')bad({code:1});else ok({coords:{latitude:34.651234,longitude:135.101234,accuracy:20}})}}});`});
const run=s=>b.evaluate(s),ready=()=>b.wait('document.readyState==="complete"&&typeof authReady!=="undefined"&&authReady&&HealingPathNavigation.isReady()&&!document.getElementById("recommendation-button").disabled');
async function reload(){await run('authReady=false');await b.call('Page.reload');await ready();}
async function search(region,origin){await run(`goTo(0);document.getElementById('destination-region').value=${JSON.stringify(region)};document.getElementById('destination-region').dispatchEvent(new Event('change'));document.getElementById('departure-origin').value=${JSON.stringify(origin)};document.getElementById('departure-origin').dispatchEvent(new Event('change'));`);await b.click('#recommendation-button');await b.wait('cur===1');}
async function detail(id){if(id)await run('selectRecommendation({spot_id:'+JSON.stringify(id)+'})');else await b.click('.detail-button');await b.wait('cur===2');}
async function access(){await b.click('#detail-access-cta');await b.wait('cur===3&&!document.getElementById("activity-panel").hidden&&document.getElementById("journey-external").hasAttribute("href")');}
async function map(){await b.wait('!document.getElementById("access-map-canvas").hidden');}
async function key(key,code,keyCode){await b.call('Input.dispatchKeyEvent',{type:'keyDown',key,code,windowsVirtualKeyCode:keyCode});await b.call('Input.dispatchKeyEvent',{type:'keyUp',key,code,windowsVirtualKeyCode:keyCode});}
async function shot(name,locale,width){await run('HealingPathI18n.setLocale('+JSON.stringify(locale)+')');await b.call('Emulation.setDeviceMetricsOverride',{width,height:950,mobile:width<768,deviceScaleFactor:1});await run('scrollTo(0,0);new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');check(await run('document.documentElement.scrollWidth<=innerWidth'),'no horizontal overflow '+name);const s=await b.call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});fs.mkdirSync(output,{recursive:true});fs.writeFileSync(path.join(output,name+'.png'),Buffer.from(s.data,'base64'));screenshots.push(name+'.png');}
async function originMatrix(registered){
 for(const [region,origin]of [['kobe','kobe-sannomiya'],['osaka','osaka-umeda'],['tokyo','tokyo-station'],['kobe','legacy_reference']]){
  await search(region,origin);await detail();await access();await map();
  const gpsBefore=await run('geoCalls'),beforeSearch=searches,beforeWrites=writes,scores=await run('JSON.stringify(currentRecommendations)');
  const stationURL=await run('document.getElementById("journey-external").href'),stationOrigin=new URL(stationURL).searchParams.get('origin');
  check(await run('document.getElementById("access-origin-station").checked'),'station default '+registered+'/'+origin);
  check(await run('[...document.querySelectorAll(".journey-screen .primary-btn")].filter(e=>e.getClientRects().length).length===1'),'one visible primary CTA in Access '+origin);
  check(await run('HealingPathAuth.demo()')===!registered,'account boundary '+origin);
  for(const mode of ['walking','transit','bicycling','driving']){
   await run(`document.getElementById('journey-mode').value=${JSON.stringify(mode)};document.getElementById('journey-mode').dispatchEvent(new Event('change'))`);await map();
   check(await run('geoCalls')===gpsBefore+['walking','transit','bicycling','driving'].indexOf(mode),'mode changes never request GPS');
   await run('geoMode="success"');await b.click('#access-origin-current');await b.wait('document.getElementById("journey-external").href.includes("34.651234")');await map();
   const url=new URL(await run('document.getElementById("journey-external").href'));
   check(url.searchParams.get('origin')==='34.651234,135.101234'&&url.searchParams.get('destination')===new URL(stationURL).searchParams.get('destination')&&url.searchParams.get('travelmode')===mode,'trusted current directions '+registered+'/'+origin+'/'+mode);
   check(await run('mapProbe.markers.some(m=>m.map&&m.position.lat===34.651234&&m.position.lng===135.101234)'),'current origin marker '+origin+'/'+mode);
   const clickURL=await run('(()=>{const a=document.getElementById("journey-external");let url;document.addEventListener("click",e=>{url=a.href;e.preventDefault()},{once:true});a.click();return url})()');check(new URL(clickURL).searchParams.get('origin')==='34.651234,135.101234','separate deliberate directions click '+origin+'/'+mode);
   await b.click('#access-origin-station');await map();check(new URL(await run('document.getElementById("journey-external").href')).searchParams.get('origin')===stationOrigin,'explicit station fallback '+origin+'/'+mode);
  }
  check(searches===beforeSearch&&writes===beforeWrites&&await run('JSON.stringify(currentRecommendations)')===scores,'GPS/modes never alter ranking or persist '+registered+'/'+origin);
  check(await run('!document.getElementById("activity-arrived").checked&&document.getElementById("activity-output").hidden'),'no invented arrival/completion '+origin);
  coverage.push({registered,region,origin,modes:['walking','transit','bicycling','driving'],origins:['station','explicit mocked GPS']});
 }
}
try{
await b.call('Page.navigate',{url:'http://127.0.0.1:5500/HealingPath_Prototype.html'});await ready();
await search('kobe','legacy_reference');
const approved=await run('(async()=>{const c=await HealingPathMaps.config();return currentRecommendations.find(r=>c.destinations.some(d=>d.spot_id===r.spot_id&&d.arrival)).spot_id})()');await detail(approved);await access();await map();
check(await run('document.querySelector(".screen.is-active").contains(document.activeElement)'),'screen transition moves keyboard focus into Access');
const initialSearches=searches,initialWrites=writes,initialScores=await run('JSON.stringify(currentRecommendations)');
await b.click('#access-origin-current');await b.wait('document.getElementById("journey-external").href.includes("34.651234")');
await run('window.dispatchEvent(new Event("resize"))');await map();
check(await run('document.getElementById("access-origin-current").checked&&document.getElementById("journey-external").href.includes("34.651234")'),'same-screen resize preserves deliberately selected current origin');
check(searches===initialSearches&&writes===initialWrites&&await run('JSON.stringify(currentRecommendations)')===initialScores,'map/GPS/resize never reranks or writes experience');
await b.click('#access-origin-station');await run('geoMode="denied"');await b.click('#access-origin-current');await b.wait('document.getElementById("access-origin-current").disabled');
const deniedCalls=await run('geoCalls');
check(await run('document.getElementById("journey-locate").disabled'),'GPS denial also disables the existing walking-route GPS control');
await run('document.getElementById("journey-locate").click()');await run('new Promise(r=>setTimeout(r,30))');
check(await run('geoCalls')===deniedCalls,'walking-route control cannot repeat a denied GPS request');
// A pending Details map must not disable maps forever after the selection changes.
await run('goTo(2)');await reload();holdSDK=true;await run('document.getElementById("detail-map-load").click()');
for(let i=0;i<50&&!pendingSDK;i++)await new Promise(r=>setTimeout(r,20));assert(pendingSDK,'SDK request held for navigation race');
const other=await run('currentRecommendations.find(r=>r.spot_id!==selectedRecommendation.spot_id).spot_id');await run('goTo(1)');await detail(other);
check(await run('!document.getElementById("detail-map-load").disabled'),'changing selection cancels old map loading UI');
holdSDK=false;await b.call('Fetch.fulfillRequest',{requestId:pendingSDK.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'text/javascript'}],body:Buffer.from(sdk).toString('base64')});await run('new Promise(r=>setTimeout(r,30))');
check(await run('document.querySelector(".detail-map-canvas").hidden'),'late old map cannot populate a different spot');
await run('goTo(1)');await detail(approved);await access();await map();
await run('geoMode="denied";document.getElementById("journey-locate").click()');await b.wait('document.getElementById("access-origin-current").disabled');
check(await run('document.getElementById("journey-locate").disabled'),'walking-route denial also disables the new origin selector');
await reload();await map();
// Back/Forward while GPS is pending must neither replay it nor retain coordinates.
await run('geoMode="pending"');await b.click('#access-origin-current');await run('new Promise(r=>setTimeout(r,40))');
check(await run('!document.getElementById("access-map-canvas").hidden&&!document.getElementById("access-overview").textContent.includes(HealingPathI18n.t("access.missing_map"))'),'pending GPS leaves destination overview usable');
await run('history.back()');await b.wait('cur===2&&HealingPathNavigation.isReady()');
check(await run('document.querySelector(".screen.is-active").contains(document.activeElement)'),'Back restores keyboard focus into Details');
await run('lateGPS({coords:{latitude:34.651234,longitude:135.101234,accuracy:20}});history.forward()');await b.wait('cur===3&&HealingPathNavigation.isReady()');await map();
check(await run('document.querySelector(".screen.is-active").contains(document.activeElement)'),'Forward restores keyboard focus into Access');
check(await run('document.getElementById("access-origin-station").checked&&!document.getElementById("journey-external").href.includes("34.651234")'),'Back/Forward discards canceled GPS');
await run('geoMode="pending"');await b.click('#access-origin-current');await run('goTo(1)');await detail(approved);await access();await map();await run('lateGPS({coords:{latitude:34.651234,longitude:135.101234,accuracy:20}})');
check(await run('document.getElementById("access-origin-station").checked'),'spot switch invalidates pending GPS');
// Aina has intentionally no trusted display point; honest fallback stays usable.
await search('kobe','kobe-sannomiya');
if(await run('currentRecommendations.some(r=>r.spot_id==="aina-satoyama-park")')){await detail('aina-satoyama-park');await access();check(await run('document.getElementById("access-map-canvas").hidden&&document.getElementById("access-overview").textContent.includes(HealingPathI18n.t("access.missing_destination"))'),'Aina missing coordinate fallback');}
else{
 // Public catalog preview is the same privacy-safe restore contract, no invented score.
 await run('(async()=>{const c=await HealingPathAuth.request("/api/discovery/catalog");const v={origin:"kobe-sannomiya",region:"kobe",ids:["aina-satoyama-park"]};const d=HealingPathOrigin.preview(c.spots,v);HealingPathOrigin.accept(d);currentRecommendations=d.recommendations.concat(d.environmental_discovery||[]);recommendationContext={contract:d.contract,transport_mode:"transit"};renderRecommendations(currentRecommendations)})()');await detail('aina-satoyama-park');await access();check(await run('document.getElementById("access-map-canvas").hidden&&document.getElementById("access-overview").textContent.includes(HealingPathI18n.t("access.missing_destination"))'),'Aina missing coordinate fallback through catalog preview');
}
check(await run('document.getElementById("journey-external").hasAttribute("href")&&!document.getElementById("activity-panel").hidden'),'missing coordinate keeps external directions/activity');await shot('guest-aina-en-desktop','en',1440);
await search('tokyo','tokyo-station');await detail();await access();await map();
await shot('guest-tokyo-ja-mobile','ja',390);await shot('guest-tokyo-en-desktop','en',1440);
// Keyboard selection and meaningful names/status regions, without a paid SDK.
const beforeKeyboardGPS=await run('geoCalls');await run('document.getElementById("access-origin-station").focus();geoMode="success"');await key('ArrowRight','ArrowRight',39);await b.wait('document.getElementById("access-origin-current").checked');
check(await run('geoCalls')===beforeKeyboardGPS+1&&await run('document.activeElement.id==="access-origin-current"'),'native radio keyboard interaction explicitly requests GPS');
check(await run('document.querySelector("#access-origin legend").textContent.length>0&&[...document.querySelectorAll("#access-origin input")].every(e=>e.labels.length>0)&&document.getElementById("access-map-canvas").getAttribute("aria-label")&&document.querySelectorAll("#access-overview [role=status]").length===2'),'map, origin choices and statuses have accessible names');
await key('Tab','Tab',9);check(await run('document.activeElement!==document.body'),'Tab leaves origin selector without keyboard trap');
await shot('guest-current-en-mobile','en',390);
await reload();await map();await run('Object.defineProperty(navigator,"geolocation",{value:undefined})');await b.click('#access-origin-current');
check(await run('document.getElementById("access-origin-station").checked&&document.getElementById("access-overview").textContent.includes(HealingPathI18n.t("access.unsupported"))'),'unsupported GPS has station fallback');
for(const mode of ['missing-key','bad-destination']){configMode=mode;await reload();await b.wait('document.getElementById("access-overview").textContent.includes(HealingPathI18n.t("access.'+(mode==='missing-key'?'missing_map':'missing_destination')+'"))');check(await run('document.getElementById("access-map-canvas").hidden&&!document.getElementById("activity-panel").hidden&&document.getElementById("journey-external").hasAttribute("href")'),'invalid map configuration fallback '+mode);}
configMode='normal';await reload();await map();
// No hidden arrival/completion; guest UI remains nonpersistent.
check(await run('!document.getElementById("activity-arrived").checked&&activeExperience.get()===null'),'guest map creates no persisted experience or arrival');
await b.click('#journey-reflection');await b.wait('cur===4');check(await run('document.getElementById("feedback-form").hidden'),'guest reflection keeps preview boundary');await shot('guest-reflection-ja-mobile','ja',390);
// Registered logout while GPS is pending cannot revive transient state or navigation.
await originMatrix(false);
await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:120,transport_mode:'walk'});await ready();await originMatrix(true);await search('osaka','osaka-umeda');await detail();await access();await map();
await run('document.getElementById("activity-duration").value="30";document.getElementById("activity-duration").dispatchEvent(new Event("change",{bubbles:true}))');const eid=await run('activeExperience.get().id');await b.click('#access-origin-current');await b.wait('document.getElementById("journey-external").href.includes("34.651234")');
check(await run('(async()=>!JSON.stringify(await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id)).includes("34.651234"))()'),'registered snapshot does not retain GPS');
check(await run('![JSON.stringify(localStorage),JSON.stringify(sessionStorage),JSON.stringify(history.state),location.href].some(s=>s.includes("34.651234"))'),'GPS absent from storage, navigation and HealingPath URL');
await reload();await map();check(await run('geoCalls===0&&document.getElementById("activity-duration").value==="30"&&document.getElementById("access-origin-station").checked&&activeExperience.get().id==='+JSON.stringify(eid)),'registered reload restores duration/owner, never GPS');await shot('registered-osaka-ja-desktop','ja',1440);
await run('geoMode="pending"');await b.click('#access-origin-current');await run('window.pendingAtLogout=lateGPS');
// Invoke actual logout, while checking synchronous privacy cleanup before navigation.
await run('HealingPathNavigation.signout();pendingAtLogout({coords:{latitude:34.651234,longitude:135.101234,accuracy:20}})');
check(await run('!document.getElementById("journey-external").href.includes("34.651234")&&sessionStorage.getItem("healingpath.navigation.v1")===null'),'signout cancels late GPS and clears navigation');
await b.call('Runtime.evaluate',{expression:'void logout()',awaitPromise:false,returnByValue:true});await b.wait('!!document.getElementById("loginForm")');check(await run('sessionStorage.getItem("healingpath.navigation.v1")===null'),'actual logout reaches login without old navigation');
check(errors.length===0,'no uncaught browser exceptions: '+errors.join('; '));check(!consoleMessages.some(s=>s.includes('34.651234')||s.includes('135.101234')),'no raw GPS in application console diagnostics');transport();
fs.mkdirSync(output,{recursive:true});fs.writeFileSync(path.join(output,'report.json'),JSON.stringify({status:failures.length?'FAIL':'PASS',checks,failures,coverage,screenshots,sdkCalls,providers:'synthetic; actual Google API NOT VERIFIED'},null,2));
assert.deepEqual(failures,[]);console.log('A4 acceptance browser PASS ('+checks+' checks, '+screenshots.length+' screenshots; Google SDK/GPS mocked)');
}finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
