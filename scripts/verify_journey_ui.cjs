// Production-page Journey regression checks. Synthetic origins, offline providers only.
// Start tests/journey_browser_api.py on 8000 and the static frontend on 5500.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),crypto=require('node:crypto');
const {openBrowser}=require('./browser_cdp.cjs');
const {selectPolicyFixture}=require('./journey_policy_fixture.cjs');
const frontend=(process.env.HEALINGPATH_FRONTEND_URL||'http://127.0.0.1:5500').replace(/\/$/,'');
const backend=(process.env.HEALINGPATH_TEST_BACKEND_URL||'http://127.0.0.1:8000').replace(/\/$/,''),internal='suma-rikyu-park';
let checks=0,routeRequests=0,mapRequests=0,mapFailure=false,configFailure=false,latestRoute;
function check(value,label){assert.ok(value,label);checks++;}
function equal(value,expected,label){assert.deepEqual(value,expected,label);checks++;}
const fixture=fs.readFileSync(path.join(__dirname,'../data/journey_metadata.json'),'utf8');
const destinations=JSON.parse(fixture);
const sdk=`(()=>{window.mapProbe={maps:0,markers:0,lines:0,bounds:0};
  window.google={maps:{Map:class{constructor(){mapProbe.maps++}fitBounds(){mapProbe.bounds++}},
  marker:{AdvancedMarkerElement:class{constructor(){mapProbe.markers++}}},
  Polyline:class{constructor(){mapProbe.lines++}setMap(){}setPath(){}},
  LatLngBounds:class{extend(){}},geometry:{encoding:{decodePath(){return [
  {lat:()=>34.65,lng:()=>135.11},{lat:()=>34.65159,lng:()=>135.11668}]}}}}};healingPathMapsReady()})()`;

function installProbe(){
  window.geoProbe={calls:0,mode:'granted',delay:0};window.storageCoordinateWrites=0;
  const write=Storage.prototype.setItem;
  Storage.prototype.setItem=function(key,value){
    if(/latitude|longitude|encoded_polyline|34\.65|135\.11/.test(String(value)))window.storageCoordinateWrites++;
    return write.call(this,key,value);
  };
  Object.defineProperty(navigator,'geolocation',{configurable:true,value:{getCurrentPosition(ok,fail){
    const mode=geoProbe.mode;geoProbe.calls++;
    setTimeout(()=>{
      if(mode==='denied')return fail({code:1});
      if(mode==='timeout')return fail({code:3});
      if(mode==='unavailable')return fail({code:2});
      ok({coords:{latitude:34.65,longitude:135.11,accuracy:mode==='poor'?2000:20}});
    },geoProbe.delay);
  }}});
}

(async()=>{
  equal((await (await fetch(backend+'/api/test-journey')).json()).provider,'offline-journey','Test backend identity; no paid provider');
  const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
  equal(hash(Buffer.from(await (await fetch(frontend+'/HealingPath_Prototype.html')).arrayBuffer())),hash(fs.readFileSync(path.join(__dirname,'../HealingPath_Prototype.html'))),'Production HTML bytes served');
  const browser=await openBrowser(process.argv[2]||'C:/Program Files/Google/Chrome/Application/chrome.exe');
  const errors=[];let interceptionError,nextLoad;
  browser.listen(event=>{
    const p=event.params||{};
    if(event.method==='Page.loadEventFired'&&nextLoad){const done=nextLoad;nextLoad=null;done();}
    if(event.method==='Runtime.exceptionThrown')errors.push('Unhandled browser exception');
    if(event.method==='Network.requestWillBeSent'&&p.request.method==='POST'&&(p.request.url.endsWith('/api/journey/route')||/\/api\/experiences\/[^/]+\/journey$/.test(p.request.url))){
      routeRequests++;latestRoute=JSON.parse(p.request.postData);
    }
    if(event.method==='Fetch.requestPaused'){
      (async()=>{
        const url=p.request.url;
        if(url.includes('maps.googleapis.com/maps/api/js')){
          mapRequests++;
          if(mapFailure)return browser.call('Fetch.failRequest',{requestId:p.requestId,errorReason:'Failed'});
          return browser.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'text/javascript'}],body:Buffer.from(sdk).toString('base64')});
        }
        if(url.endsWith('/api/journey/config')&&configFailure)return browser.call('Fetch.failRequest',{requestId:p.requestId,errorReason:'Failed'});
        return browser.call('Fetch.continueRequest',{requestId:p.requestId});
      })().catch(error=>interceptionError=error);
    }
  });
  await browser.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(backend)+';('+installProbe.toString()+')()'});
  await browser.call('Fetch.enable',{patterns:[{urlPattern:'*maps.googleapis.com/maps/api/js*'},{urlPattern:'*/api/journey/config'}]});
  async function configure(value={}){
    const response=await fetch(backend+'/api/test-journey',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});
    check(response.ok,'Offline scenario configured');
  }
  async function page(){
    const loaded=new Promise(resolve=>nextLoad=resolve);
    await browser.call('Page.navigate',{url:frontend+'/HealingPath_Prototype.html'});
    await loaded;
    await browser.wait("typeof authReady!=='undefined'&&authReady&&!!document.querySelector('#recommendation-button')||document.readyState==='complete'&&!!document.querySelector('#loginForm')");
    if(await browser.evaluate("document.readyState==='complete'&&!!document.querySelector('#loginForm')")){
      await browser.click('#demo-entry');await browser.wait("typeof authReady!=='undefined'&&authReady&&typeof authReady!=='undefined'&&authReady&&!!document.querySelector('#recommendation-button')");
    }
    await browser.wait("typeof currentRecommendations!=='undefined'&&document.readyState==='complete'");
    equal(await browser.evaluate('geoProbe.calls'),0,'No geolocation on load/login');
  }
  async function recommend(){
    const geoCount=await browser.evaluate('geoProbe.calls');
    await require('./browser_site_helpers.cjs').selectResearchReference(browser);
    await browser.click('#recommendation-button');
    await browser.wait("currentRecommendations.length===6&&!document.querySelector('#recommendation-button').disabled");
    equal(await browser.evaluate('geoProbe.calls'),geoCount,'No geolocation during recommendation');
    equal(await browser.evaluate("document.querySelectorAll('.recommendation-card').length"),6,'Top 6 preserved');
  }
  async function enter(id=internal){
    // Explicit component fixtures preserve all-18 policy coverage. Registered
    // selections still have to be in the real backend's canonical eligible list.
    await selectPolicyFixture(browser,id);await browser.wait('cur===2&&selectedRecommendation.spot_id==='+JSON.stringify(id));
    await browser.click('.detail-screen .primary-btn');
    await browser.wait("!document.querySelector('#journey-official').hidden");
    equal(await browser.evaluate('selectedRecommendation.spot_id'),id,'Selected spot carried through detail');
  }
  async function locate(){await browser.click('#journey-locate');}
  async function success(){await browser.wait("!document.querySelector('#journey-summary').hidden");}
  async function failure(){await browser.wait("document.querySelector('#journey-status').textContent.includes('外部ナビ')&&!document.querySelector('#journey-status').textContent.includes('概算を表示')&&!document.querySelector('#journey-status').textContent.includes('ボタンを押すと')");}
  async function privacy(){
    equal(await browser.evaluate('storageCoordinateWrites'),0,'No coordinate/geometry storage writes');
    check(await browser.evaluate("!Object.keys(localStorage).concat(Object.keys(sessionStorage)).some(k=>/latitude|longitude|encoded_polyline|34\\.65|135\\.11/.test((localStorage.getItem(k)||'')+(sessionStorage.getItem(k)||'')))"),'No coordinate persistence');
    check(await browser.evaluate("!location.search&&!location.hash&&(!document.querySelector('#journey-external').hasAttribute('href')||new URL(document.querySelector('#journey-external').href).searchParams.get('origin')==='34.693145,135.192855')"),'Only public Sannomiya origin in external URL; device GPS stays private');
  }
  try{
    await configure();await page();
    await browser.evaluate('goTo(3)');
    check(await browser.evaluate("!document.querySelector('#journey-guard').hidden&&document.querySelector('#journey-content').hidden"),'Direct Journey navigation guarded');
    equal(routeRequests,0,'Guard does not request routing');
    await browser.evaluate('goTo(0)');await recommend();
    equal(mapRequests,0,'Map SDK not loaded at startup/recommendations');
    await browser.click('.detail-button');
    check(await browser.evaluate("!document.querySelector('.detail-screen').hidden"),'Actual card opens detail');
    await enter();equal(mapRequests,0,'Map remains lazy before explicit route');
    equal(await browser.evaluate('geoProbe.calls'),0,'Entering Journey never requests location');
    check(await browser.evaluate("document.querySelector('#journey-disclosure').textContent.includes('一時的')&&document.querySelector('#journey-disclosure').textContent.includes('Google')"),'Disclosure explains temporary and third-party processing');
    await locate();await success();
    await browser.wait('!!window.mapProbe&&mapProbe.bounds===1');
    equal(latestRoute,{spot_id:internal,origin:{latitude:34.65,longitude:135.11},mode:'walking',max_accept_min:60},'Actual production route POST is bounded and identifier-free');
    equal(await browser.evaluate('[mapProbe.maps,mapProbe.markers,mapProbe.lines]'),[1,2,1],'Lazy map renders origin/destination/route');
    check(await browser.evaluate("document.querySelector('#journey-duration').textContent.includes('10')&&document.querySelector('#journey-distance').textContent.includes('1.2')&&document.querySelector('#journey-practicality').textContent.includes('範囲内')"),'Summary duration/distance/practicality');
    check(await browser.evaluate("document.querySelector('#journey-provider').textContent.includes('合成')&&document.querySelector('#journey-walking-warning').textContent.includes('歩道')"),'Fake identity and walking warning visible');
    check(await browser.evaluate("document.querySelector('#journey-official').href.startsWith('https://')"),'Official access link available');
    await browser.click('#journey-show-reference');
    check(await browser.evaluate("!document.querySelector('#journey-reference').hidden&&document.querySelector('#journey-reference').textContent.includes('三宮からの参考移動時間')&&document.querySelector('#journey-reference').textContent.includes('現在地からの時間ではありません')"),'Reference clearly distinguished');
    await privacy();
    const scores=await browser.evaluate('JSON.stringify(currentRecommendations)');
    const exposedIds=JSON.parse(scores).map(r=>r.spot_id);
    for(const d of destinations.filter(d=>d.arrival)){
      await enter(d.spot_id);check(await browser.evaluate("document.querySelector('#journey-summary').hidden&&document.querySelector('#journey-map-wrap').hidden"),'Changing spot clears route/map');
      await locate();await success();equal(latestRoute.spot_id,d.spot_id,'Each approved internal destination routes');
    }
    equal(await browser.evaluate('JSON.stringify(currentRecommendations.filter(r=>'+JSON.stringify(exposedIds)+'.includes(r.spot_id)))'),scores,'Routing leaves all originally exposed scores and ranks untouched');
    const before=routeRequests,geoBefore=await browser.evaluate('geoProbe.calls');
    for(const d of destinations.filter(d=>!d.arrival)){
      await enter(d.spot_id);
      check(await browser.evaluate("document.querySelector('#journey-locate').disabled&&document.querySelector('#journey-summary').hidden"),'Fallback never internally estimates');
      equal(new URL(await browser.evaluate("document.querySelector('#journey-external').href")).searchParams.get('destination'),d.spot_name,'Fallback uses name, never staging coordinates');
    }
    equal(routeRequests,before,'Twelve fallbacks never call route API');equal(await browser.evaluate('geoProbe.calls'),geoBefore,'Twelve fallbacks never acquire location');
    check(await browser.evaluate("!document.querySelector('.guide-steps')&&!document.querySelector('.checklist')&&!document.querySelector('.detail-screen').textContent.includes('45分')"),'Generic 45-minute guide removed');

    // Geolocation failures each run in a fresh page (permission denial persists per page).
    for(const [mode,message] of [['denied','許可'],['timeout','時間内'],['unavailable','取得できません'],['poor','精度'],['unsupported','ブラウザー'],['insecure','HTTPS']]){
      await page();await recommend();await enter();
      await browser.evaluate('geoProbe.mode='+JSON.stringify(mode));
      if(mode==='unsupported')await browser.evaluate("Object.defineProperty(navigator,'geolocation',{value:undefined,configurable:true});void 0");
      if(mode==='insecure')await browser.evaluate("Object.defineProperty(window,'isSecureContext',{value:false,configurable:true});void 0");
      const count=routeRequests;await locate();await failure();
      check(await browser.evaluate('document.querySelector("#journey-status").textContent.includes('+JSON.stringify(message)+')'),'Explicit '+mode+' failure');
      equal(routeRequests,count,'Geolocation failure never calls provider');
      check(await browser.evaluate("document.querySelector('#journey-summary').hidden&&document.querySelector('#journey-external').href.startsWith('https://')"),'Failure retains external fallback without fake time');
      if(mode==='denied'){
        await enter();check(await browser.evaluate("document.querySelector('#journey-locate').disabled"),'Permission denial does not repeatedly prompt');
        equal(await browser.evaluate('geoProbe.calls'),1,'One denied prompt only');
      }
      await privacy();
    }
    for(const scenario of ['no_route','provider_error','timeout','malformed']){
      await configure({scenario});await page();await recommend();await enter();await locate();await failure();
      check(await browser.evaluate("document.querySelector('#journey-summary').hidden&&selectedRecommendation.spot_id==='suma-rikyu-park'"),'Provider '+scenario+' safe fallback retains selection');
      await privacy();
    }
    await configure();await page();await recommend();await enter();
    await browser.evaluate("geoProbe.mode='timeout'");await locate();await failure();await locate();await failure();
    check(await browser.evaluate("document.querySelector('#journey-locate').disabled"),'Only one explicit retry');
    equal(await browser.evaluate('geoProbe.calls'),2,'No automatic geolocation retry');

    // Ignoring abort at the transport layer proves the version guard is authoritative.
    await configure({scenario:'delayed'});await page();await recommend();await enter();
    await browser.evaluate("window.originalFetch=fetch;window.fetch=(url,opts)=>originalFetch(url,String(url).endsWith('/api/journey/route')?{...opts,signal:undefined}:opts)");
    let count=routeRequests;await locate();await browser.wait('document.querySelector("#journey-status").textContent.includes("徒歩の経路を確認")');
    await browser.wait('!!window.originalFetch');
    await enter('nunobiki-falls');
    await browser.evaluate('new Promise(resolve=>setTimeout(resolve,700))');
    check(routeRequests>count,'Delayed actual POST issued');
    check(await browser.evaluate("selectedRecommendation.spot_id==='nunobiki-falls'&&document.querySelector('#journey-summary').hidden&&document.querySelector('#journey-map-wrap').hidden"),'Late response cannot restore previous spot');
    await locate();await browser.wait('document.querySelector("#journey-status").textContent.includes("徒歩の経路を確認")');
    await browser.evaluate('startNewExperience()');await browser.evaluate('new Promise(resolve=>setTimeout(resolve,700))');
    check(await browser.evaluate("selectedRecommendation===null&&recommendationContext===null&&document.querySelector('#journey-summary').hidden"),'New experience clears context and ignores late route');
    await privacy();
    await recommend();await enter();
    await browser.evaluate('geoProbe.delay=400');await locate();await browser.evaluate('goTo(2)');
    count=routeRequests;await browser.evaluate('new Promise(resolve=>setTimeout(resolve,600))');
    equal(routeRequests,count,'Late geolocation after leaving never sends origin');
    await enter();await browser.evaluate('geoProbe.delay=0');await locate();
    await browser.wait('document.querySelector("#journey-status").textContent.includes("徒歩の経路を確認")');
    await browser.evaluate("document.querySelector('#journey-mode').value='driving';document.querySelector('#journey-mode').dispatchEvent(new Event('change'))");
    await browser.evaluate('new Promise(resolve=>setTimeout(resolve,700))');
    check(await browser.evaluate("document.querySelector('#journey-mode').value==='driving'&&document.querySelector('#journey-summary').hidden&&document.querySelector('#journey-locate').disabled"),'Changing mode invalidates late walking response');
    await enter();await locate();await browser.wait('document.querySelector("#journey-status").textContent.includes("徒歩の経路を確認")');
    await browser.evaluate('goTo(0);fetchRecommendations()');
    await browser.wait("cur===1&&!document.querySelector('#recommendation-button').disabled");
    await browser.evaluate('new Promise(resolve=>setTimeout(resolve,700))');
    check(await browser.evaluate("selectedRecommendation===null&&document.querySelector('#journey-summary').hidden"),'New recommendation invalidates pending route');

    // Registered nonwalking defaults stay external; explicit walking is opt-in.
    await configure({duration:3601});await page();
    await require('./browser_auth_helpers.cjs').registerProfile(browser,{green_pref:.25,water_pref:.5,open_pref:.75,max_accept_min:60,transport_mode:'public_transport'});
    await recommend();await enter('shukugawa-riverside-greenway');
    check(await browser.evaluate("document.querySelector('#journey-mode').value==='transit'&&document.querySelector('#journey-locate').disabled"),'Registered transit does not masquerade as walking');
    check(await browser.evaluate("new URL(document.querySelector('#journey-external').href).searchParams.get('travelmode')==='transit'"),'External transit handoff');
    await browser.evaluate("document.querySelector('#journey-mode').value='walking';document.querySelector('#journey-mode').dispatchEvent(new Event('change'))");
    await browser.wait("!document.querySelector('#journey-locate').disabled");await locate();await success();
    equal(latestRoute.max_accept_min,60,'Current registered tolerance reaches route POST');
    check(await browser.evaluate("document.querySelector('#journey-practicality').textContent.includes('上回ります')"),'Over-tolerance summary uses raw minutes');
    await browser.evaluate("HealingPathAuth.setDemo(true)");
    await page();await recommend();await enter();
    equal(await browser.evaluate("[document.querySelector('#journey-mode').value,document.querySelector('#journey-limit').textContent]"),['walking','60分'],'Demo ignores unrelated registered transport/tolerance');

    for(const settings of [{enabled:false},{map_key:false}]){
      await configure(settings);await page();await recommend();await enter();
      if(settings.enabled===false)check(await browser.evaluate("document.querySelector('#journey-locate').disabled"),'Disabled provider fallback avoids location request');
      else {await locate();await success();await browser.wait("document.querySelector('#journey-map-message').textContent.includes('地図は現在')");check(true,'Missing map key retains route summary');}
    }
    await configure();configFailure=true;await page();await recommend();await enter();
    check(await browser.evaluate("document.querySelector('#journey-locate').disabled&&document.querySelector('#journey-official').href.startsWith('https://')"),'Backend config failure uses safe static access projection');configFailure=false;
    mapFailure=true;await page();await recommend();await enter();await locate();await success();
    await browser.wait("document.querySelector('#journey-map-message').textContent.includes('地図を表示できません')");
    check(await browser.evaluate("!document.querySelector('#journey-summary').hidden&&document.querySelector('#journey-external').href.startsWith('https://')"),'Map-provider failure keeps summary/external action');mapFailure=false;
    await page();await recommend();await enter();await locate();await success();await browser.wait('!!window.mapProbe');
    const screenshotDir=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-journey-ui-'));
    for(const [width,height] of [[320,844],[390,844],[768,1024],[1440,900]]){
      await browser.call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<768});
      check(await browser.evaluate('document.documentElement.scrollWidth<=innerWidth'),'No document overflow at '+width);
      check(await browser.evaluate("document.querySelector('.journey-screen').scrollWidth<=document.querySelector('.journey-screen').clientWidth+1"),'No Journey overflow at '+width);
      const shot=await browser.call('Page.captureScreenshot',{format:'png'});
      fs.writeFileSync(path.join(screenshotDir,width+'.png'),Buffer.from(shot.data,'base64'));
    }
    await privacy();equal(errors,[],'No unhandled production exceptions');check(!interceptionError,'SDK interception completed');
    await browser.click('#journey-reflection');
    check(await browser.evaluate("cur===4&&document.querySelector('#journey-summary').hidden&&document.querySelector('#journey-map-wrap').hidden"),'Reflection transition clears transient Journey');
    await privacy();await enter();await locate();await success();await require('./browser_site_helpers.cjs').clickSignout(browser);
    await browser.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");
    equal(await browser.evaluate("sessionStorage.getItem('healingPathSession')"),null,'Logout clears session and discards page Journey');
    console.log('Journey production UI: PASS ('+checks+' checks; synthetic geolocation, fake routes and SDK).');
    console.log('Synthetic-only screenshots: '+screenshotDir);
  }finally{await browser.close();await configure();}
})().catch(error=>{console.error(error.message);process.exitCode=1});
