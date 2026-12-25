// Opt-in live smoke: two paid route requests maximum. Never run as an offline regression.
// Synthetic public Sannomiya station-area origin, never device/home GPS.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs');
if(!process.argv.includes('--live')){console.error('Explicit --live is required; this smoke test makes two paid route requests.');process.exit(2);}
const origin={latitude:34.6946,longitude:135.1954};
const base='http://127.0.0.1:5500',api='http://127.0.0.1:8000';
const approved=JSON.parse(fs.readFileSync(path.join(__dirname,'../data/journey_metadata.json'),'utf8'));
let stage='configuration';
(async()=>{
 const config=await(await fetch(api+'/api/journey/config')).json();
 assert(config.route_provider==='google'&&config.routes_available&&config.maps.browser_api_key);
 const browser=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 let posts=0,sdk=0,openai=0,errors=[],responses=[],pending=new Map();
 browser.listen(e=>{const p=e.params||{};
  if(e.method==='Runtime.exceptionThrown')errors.push('JavaScript exception');
  if(e.method==='Runtime.consoleAPICalled'&&['error','warning'].includes(p.type)){
   const message=(p.args||[]).map(a=>a.value||'').join(' ');
   const code=message.match(/(?:Google Maps JavaScript API error: )([A-Za-z]+)|(?:RefererNotAllowedMapError|InvalidKeyMapError|BillingNotEnabledMapError|ApiNotActivatedMapError|OverQuotaMapError)/);
   if(code)errors.push(code[1]||code[0]); // Never retain URLs, key values or full console messages.
  }
  if(e.method==='Network.requestWillBeSent'){
   if(p.request.url.includes('api.openai.com'))openai++;
   if(p.request.url.startsWith('https://maps.googleapis.com/maps/api/js?'))sdk++;
   if(p.request.method==='POST'&&p.request.url.endsWith('/api/journey/route')){
    posts++;const body=JSON.parse(p.request.postData);assert.deepEqual(body.origin,origin);
    assert.deepEqual(Object.keys(body).sort(),['max_accept_min','mode','origin','spot_id']);
    pending.set(p.requestId,{start:Date.now(),spot_id:body.spot_id,limit:body.max_accept_min});
   }
  }
  if(e.method==='Network.responseReceived'&&pending.has(p.requestId)){
   const item=pending.get(p.requestId);item.latency_ms=Date.now()-item.start;
   item.no_store=Object.entries(p.response.headers).some(([k,v])=>k.toLowerCase()==='cache-control'&&v==='no-store');
   item.id=p.requestId;responses.push(item);
  }
 });
 try{
  await browser.call('Browser.grantPermissions',{origin:base,permissions:['geolocation']});
  await browser.call('Emulation.setGeolocationOverride',{...origin,accuracy:20});
  // Capture real SDK instances for assertions; no map/geometry/network stubs.
  await browser.call('Page.addScriptToEvaluateOnNewDocument',{source:`(()=>{let callback;window.liveMaps={markers:[]};Object.defineProperty(window,'healingPathMapsReady',{configurable:true,get(){return callback},set(fn){callback=function(){for(const [name,key] of [['Map','map'],['Polyline','line']]){const Original=google.maps[name];google.maps[name]=new Proxy(Original,{construct(t,args){const instance=Reflect.construct(t,args);liveMaps[key]=instance;return instance}})}const Marker=google.maps.marker.AdvancedMarkerElement;google.maps.marker.AdvancedMarkerElement=new Proxy(Marker,{construct(t,args){const instance=Reflect.construct(t,args);liveMaps.markers.push(instance);return instance}});fn()}}})})()`});
  stage='login';await browser.call('Page.navigate',{url:base+'/HealingPath_Prototype.html'});
  await browser.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");
  await browser.click('#demo-entry');await browser.wait("typeof authReady!=='undefined'&&authReady");
  assert.equal(posts,0);assert.equal(sdk,0);
  stage='recommendation';await browser.click('#recommendation-button');
  await browser.wait('currentRecommendations.length===18');
  const ranks=await browser.evaluate('JSON.stringify(currentRecommendations)');assert.equal(sdk,0);
  for(const spot_id of ['suma-rikyu-park','nunobiki-falls']){
   stage='journey '+spot_id;
   await browser.evaluate('selectRecommendation({spot_id:'+JSON.stringify(spot_id)+'})');
   await browser.click('.detail-screen .primary-btn');await browser.wait("!document.querySelector('#journey-locate').disabled");
   assert(posts<2);await browser.click('#journey-locate');
   await browser.wait("!document.querySelector('#journey-summary').hidden||document.querySelector('#journey-status').textContent.includes('確認できませんでした')",20000);
   assert(await browser.evaluate("!document.querySelector('#journey-summary').hidden"),'live route failed');
   const item=responses.at(-1);assert(item&&item.spot_id===spot_id);
   const raw=await browser.call('Network.getResponseBody',{requestId:item.id});
   const result=JSON.parse(raw.base64Encoded?Buffer.from(raw.body,'base64').toString():raw.body);
   assert.equal(result.provider,'google');assert.equal(result.status,'ok');assert(item.no_store);
   assert(Number.isFinite(result.duration_seconds)&&result.duration_seconds>0&&result.distance_meters>0&&result.encoded_polyline.length>2);
   assert.deepEqual(result.arrival,approved.find(d=>d.spot_id===spot_id).arrival);
   assert.equal(result.practicality.status,result.duration_seconds<=item.limit*60?'within_tolerance':'exceeds_tolerance');
   stage='live map '+spot_id;
   await browser.wait("!!liveMaps.map&&!!liveMaps.line&&!document.querySelector('#journey-map-wrap').hidden",25000);
   await browser.wait("!!liveMaps.map.getBounds()&&document.querySelectorAll('#journey-map img').length>0",15000);
   assert(await browser.evaluate("liveMaps.markers.filter(m=>!!m.map).length===2&&liveMaps.line.getPath().getLength()>1&&liveMaps.line.getPath().getArray().every(p=>liveMaps.map.getBounds().contains(p))"));
   assert(await browser.evaluate("!document.querySelector('#journey-walking-warning').hidden&&document.querySelector('#journey-walking-warning').textContent.includes('歩道')"));
   assert(await browser.evaluate("!new URL(document.querySelector('#journey-external').href).searchParams.has('origin')"));
   console.log(JSON.stringify({spot_id,distance_meters:result.distance_meters,duration_seconds:result.duration_seconds,practicality:result.practicality.status,latency_ms:item.latency_ms,geometry:'valid; live Google polyline and bounds verified'}));
  }
  assert.equal(await browser.evaluate('JSON.stringify(currentRecommendations)'),ranks);
  stage='fallback';await browser.evaluate("selectRecommendation({spot_id:'sorakuen-garden'})");await browser.click('.detail-screen .primary-btn');
  await browser.wait("!document.querySelector('#journey-official').hidden");assert.equal(posts,2);
  assert(await browser.evaluate("document.querySelector('#journey-locate').disabled&&document.querySelector('#journey-external').href.includes('destination=')&&document.querySelector('#journey-official').href.startsWith('https://')"));
  const fallback=await(await fetch(api+'/api/journey/route',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({spot_id:'sorakuen-garden',origin,mode:'walking',max_accept_min:60})})).json();
  assert.equal(fallback.reason_code,'official_access_required');assert(!fallback.arrival&&!fallback.encoded_polyline);
  stage='privacy';assert.equal(openai,0);assert.equal(errors.length,0);
  assert(await browser.evaluate("!location.search&&!location.hash&&![localStorage,sessionStorage].some(s=>Object.keys(s).some(k=>/latitude|longitude|encoded_polyline|34\\.6946|135\\.1954/.test(s.getItem(k))))"));
  console.log(JSON.stringify({status:'PASS',live_route_calls:posts,sdk_loads:sdk,openai_browser_calls:openai,map_errors:errors,fallback:'sorakuen-garden: early-return boundary; no internal estimate',privacy:'no coordinate storage or application/external origin URL'}));
 }finally{await browser.close()}
})().catch(()=>{console.error('Live verification failed at: '+stage+' (raw diagnostics suppressed to protect keys)');process.exitCode=1});
