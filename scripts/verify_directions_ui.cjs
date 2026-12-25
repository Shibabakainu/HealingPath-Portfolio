// Real local app/API and disposable accounts; no Google navigation, SDK or GPS.
// Start scripts.serve_frontend (:5500) and tests/origin_browser_api (:8001).
const assert=require('node:assert/strict'),{openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
let checks=0,searches=0,missingStations=false,noCoordinates=false;
const check=(value,label)=>{assert(value,label);checks++;};
(async()=>{
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe'),errors=[];
 const transport=await require('./browser_loopback.cjs').loopback(b,async(p,url)=>{
  if(url.pathname==='/api/discovery/locations'&&missingStations){await b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:Buffer.from('{}').toString('base64')});return true;}
  if(url.pathname==='/api/journey/config'&&noCoordinates){
   const data=await (await fetch(url)).json();delete data.map_origins;
   await b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'application/json'},{name:'Access-Control-Allow-Origin',value:'http://127.0.0.1:5500'},{name:'Access-Control-Allow-Credentials',value:'true'}],body:Buffer.from(JSON.stringify(data)).toString('base64')});return true;
  }
  return false;
 });
 b.listen(e=>{if(e.method==='Runtime.exceptionThrown')errors.push(e.params.exceptionDetails.exception?.description||'browser exception');
  if(e.method==='Network.requestWillBeSent'&&e.params.request.method==='POST'&&/\/api\/(recommendations|discovery|experiences(?:\/discovery)?)$/.test(new URL(e.params.request.url).pathname))searches++;});
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:`window.HEALINGPATH_API_BASE_URL='http://127.0.0.1:8001';window.geoCalls=0;Object.defineProperty(navigator,'geolocation',{value:{getCurrentPosition(){geoCalls++;throw new Error('Directions must not request GPS')}}});`});
 const run=s=>b.evaluate(s),ready=()=>b.wait('document.readyState==="complete"&&typeof authReady!=="undefined"&&authReady&&HealingPathNavigation.isReady()');
 async function search(region,origin){
  await ready();await run(`goTo(0);document.getElementById('destination-region').value=${JSON.stringify(region)};document.getElementById('destination-region').dispatchEvent(new Event('change'));document.getElementById('departure-origin').value=${JSON.stringify(origin)};document.getElementById('departure-origin').dispatchEvent(new Event('change'));fetchRecommendations()`);
  await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');
  await b.click('.detail-button');await b.wait('cur===2');
 }
 async function link(selector,origin,mode,labelFallback=false){
  await b.wait(`document.querySelector(${JSON.stringify(selector)})?.hasAttribute('href')`);
  const href=await run(`document.querySelector(${JSON.stringify(selector)}).href`),url=new URL(href);
  const expected=await run(`(async()=>{const id=selectedRecommendation.spot_id;const c=await HealingPathAuth.request('/api/discovery/catalog');const l=await HealingPathAuth.request('/api/discovery/locations');const p=(await HealingPathMaps.config()).map_origins?.[${JSON.stringify(origin)}];return {target:c.spots.find(s=>s.spot_id===id).directions_url,origin:p?p.latitude+','+p.longitude: l.origins.find(o=>o.origin_id===${JSON.stringify(origin)}).label.en}})()`);
  check(url.origin==='https://www.google.com'&&url.searchParams.get('api')==='1','Google directions URL');
  check(labelFallback?url.searchParams.get('origin').startsWith(expected.origin+', '):url.searchParams.get('origin')===expected.origin,'correct trusted station '+origin);
  check(url.searchParams.get('destination')===new URL(expected.target).searchParams.get('destination'),'approved destination retained');
  check(url.searchParams.get('travelmode')===mode,'actual mode '+mode);
  return href;
 }
 try{
  await b.call('Page.navigate',{url:'http://127.0.0.1:5500/HealingPath_Prototype.html'});await ready();
  for(const registered of [false,true]){
   if(registered)await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:60,transport_mode:'walk'});
   check(await run('HealingPathAuth.demo()')===!registered,'account/guest mode');
   for(const [region,chosen]of [['kobe','legacy_reference'],['kobe','kobe-sannomiya'],['osaka','osaka-umeda'],['tokyo','tokyo-station']]){
    await search(region,chosen);const origin=chosen==='legacy_reference'?'kobe-sannomiya':chosen,defaultMode=chosen==='legacy_reference'?'walking':'transit';
    const score=await run('JSON.stringify(currentRecommendations)'),eid=await run('activeExperience.get()?.id||null');
    check(!!eid===registered,'experience persistence contract');
    if(chosen!=='legacy_reference')await link('#origin-detail-access a',origin,defaultMode);
    await link('#detail-map-section a',origin,defaultMode);
    const before=searches;await run('goTo(3)');await b.wait('!document.getElementById("journey-official").hidden');
    const official=await run('document.getElementById("journey-official").href');
    for(const mode of ['walking','bicycling','transit','driving']){
     await run(`document.getElementById('journey-mode').value=${JSON.stringify(mode)};document.getElementById('journey-mode').dispatchEvent(new Event('change'))`);
     await link('#journey-external',origin,mode);await run('goTo(2)');await link('#detail-map-section a',origin,mode);
     if(chosen!=='legacy_reference')await link('#origin-detail-access a',origin,mode);
     await run('goTo(3)');await b.wait('!document.getElementById("journey-official").hidden');
     check(await run('document.getElementById("journey-official").href')===official,'official link unchanged');
    }
    check(searches===before&&await run('JSON.stringify(currentRecommendations)')===score,'mode switches never rerank or search');
    await run('goTo(2)');
    // Even a stale href is recomposed synchronously at the click boundary.
    const clicked=await run(`(()=>{const a=document.querySelector('#detail-map-section a');a.href='https://www.google.com/maps/dir/?api=1&destination=wrong';let href;const listener=e=>{href=a.href;e.preventDefault()};document.addEventListener('click',listener,{once:true});a.click();return href})()`);
    check(new URL(clicked).searchParams.get('origin')!==null&&new URL(clicked).searchParams.get('destination')!=='wrong','click recomposes stale URL');
    await b.call('Page.reload');await ready();check(await run('cur===2&&!!selectedRecommendation'),'detail restored');
    check(await run('activeExperience.get()?.id||null')===eid,'restore retains owned identity / guest preview');
    await run('goTo(3)');await b.wait('!document.getElementById("journey-official").hidden');
    const restoredMode=await run('document.getElementById("journey-mode").value');
    if(chosen==='legacy_reference')check(restoredMode==='walking','research restore retains the existing walking default');
    await link('#journey-external',origin,restoredMode);await run('goTo(2)');await link('#detail-map-section a',origin,restoredMode);
    check(await run('geoCalls===0'),'zero GPS requests');
    check(await run(`!sessionStorage.getItem('healingpath.navigation.v1').includes('latitude')&&!sessionStorage.getItem('healingpath.navigation.v1').includes('34.693145')`),'station coordinates absent from navigation storage');
   }
  }
  await run("delete HealingPathOrigin.get().origin.origin_id;goTo(2)");
  await b.wait('document.querySelector("#detail-map-section a").getAttribute("aria-disabled")==="true"');
  check(await run('!document.querySelector("#detail-map-section a").hasAttribute("href")'),'missing discovery origin never becomes Sannomiya');
  noCoordinates=true;await b.call('Page.reload');await ready();await link('#detail-map-section a','tokyo-station','transit',true);
  noCoordinates=false;missingStations=true;await b.call('Page.reload');await ready();
  await search('kobe','legacy_reference');await b.wait('document.querySelector("#detail-map-section a").getAttribute("aria-disabled")==="true"');
  check(await run('!document.querySelector("#detail-map-section a").hasAttribute("href")'),'missing station metadata has no destination-only fallback');
  check(await run('document.querySelector("#detail-map-section a").nextElementSibling.textContent.length>10'),'visible metadata error');
  missingStations=false;await b.call('Page.reload');await ready();await link('#detail-map-section a','kobe-sannomiya','walking');
  await run('goTo(3)');await b.wait('!document.getElementById("journey-official").hidden');
  await run(`document.getElementById('journey-mode').value='external';document.getElementById('journey-mode').dispatchEvent(new Event('change'))`);
  await b.wait('document.getElementById("journey-external").getAttribute("aria-disabled")==="true"');
  check(await run('!document.getElementById("journey-external").hasAttribute("href")'),'unspecified transport never opens guessed mode');
  check(await run('geoCalls===0'),'no GPS during error handling');
  transport();assert.deepEqual(errors,[]);
  console.log('Directions A1 browser PASS ('+checks+' checks; local synthetic providers; no Google navigation or GPS)');
 }finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
