// Production pages, synthetic fixture image repetitions only; no downloaded/new photos.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
const front='http://127.0.0.1:5500',api='http://127.0.0.1:8001';let checks=0;
function check(v,label){assert(v,label);checks++;}
(async()=>{
 check((await(await fetch(api+'/api/test-auth')).json()).backend==='isolated-auth','isolated backend');
 check((await(await fetch(front+'/')).text()).includes('id="home-title"'),'local root serves homepage');
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-home-gallery-'));
 let apiCalls=0,external=0,errors=0;
 b.listen(e=>{if(e.method==='Runtime.exceptionThrown')errors++;if(e.method==='Network.requestWillBeSent'){const u=e.params.request.url;if(u.includes('/api/'))apiCalls++;if(/^https?:/.test(u)&&!u.startsWith(front)&&!u.startsWith(api))external++;}});
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)});
 const run=s=>b.evaluate(s),settle=()=>run('new Promise(r=>setTimeout(r,60))');
 async function lang(value){const before=apiCalls;await run('HealingPathI18n.setLocale('+JSON.stringify(value)+')');await settle();check(await run('document.documentElement.lang==='+JSON.stringify(value)),'locale '+value);if(value==='en')check(await run('HealingPathI18n.untranslated().length===0'),'no mixed app-owned text');check(apiCalls===before,'locale no extra API requests');}
 async function widths(name){
  for(const value of ['ja','en']){await lang(value);for(const width of [320,390,768,1440]){
   await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});await settle();
   check(await run('document.documentElement.scrollWidth<=innerWidth'),'no overflow '+name+'/'+value+'/'+width);
   check(await run('[...document.querySelectorAll(".locale-control select,.gallery-controls button,.home-primary")].filter(e=>e.getClientRects().length).every(e=>e.getBoundingClientRect().height>=44)'),'touch controls '+name+'/'+width);
   const shot=await b.call('Page.captureScreenshot',{captureBeyondViewport:true});fs.writeFileSync(path.join(output,name+'-'+value+'-'+width+'.png'),Buffer.from(shot.data,'base64'));
  }}
 }
 async function visitHome(){await b.call('Page.navigate',{url:front+'/'});await b.wait('document.readyState==="complete"&&!!window.HealingPathI18n');}
 async function draw(id){await run('updateSpotDetail(currentRecommendations.find(r=>r.spot_id==='+JSON.stringify(id)+'));goTo(2)');await settle();}
 try{
  await visitHome();check(await run('document.documentElement.lang==="ja"'),'Japanese default');check(apiCalls===0,'homepage fetches no private API');
  await b.wait('document.querySelector("#home-photo img")?.naturalWidth>0');
  check(await run('document.querySelector("#home-photo img").getAttribute("src").endsWith("kappa_bridge.webp")&&[...document.querySelectorAll(".home-support-photo img")].length===2'),'researcher bridge hero and two supporting photos');
  check(await run('document.querySelector(".home-research").textContent.includes("研究")'),'prototype notice');await widths('home');
  await b.call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});check(await run('getComputedStyle(document.getElementById("home-demo")).transitionDuration==="0s"'),'reduced motion');await b.call('Emulation.setEmulatedMedia',{features:[]});
  await b.click('.home-header a[href="login.html"]');await b.wait('document.readyState==="complete"&&!!window.HealingPathI18n&&!!document.getElementById("loginForm")');check(await run('document.documentElement.lang==="en"'),'login receives locale');
  await b.click('.entry-home-link');await b.wait('document.readyState==="complete"&&!!document.getElementById("home-demo")');await b.click('.home-header a[href="register.html"]');await b.wait('document.readyState==="complete"&&!!window.HealingPathI18n&&!!document.getElementById("registerForm")');check(await run('document.documentElement.lang==="en"'),'registration navigation');
  await b.click('.entry-home-link');await b.wait('!!document.getElementById("home-demo")');await b.click('#home-demo');await b.wait('typeof authReady!=="undefined"&&authReady');check(await run('HealingPathAuth.demo()'),'explicit homepage demo');
  await b.click('#recommendation-button');await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');
  const canonical=await run('JSON.stringify([currentRecommendations,recommendationContext])');
  const photo=await run('currentRecommendations.find(r=>HealingPathGallery.imagesFor(r.spot_id).length).spot_id');
  const zero=await run('currentRecommendations.find(r=>!HealingPathGallery.imagesFor(r.spot_id).length).spot_id');
  await draw(zero);check(await run('!document.querySelector("#detail-image img")&&!document.querySelector("#detail-image .gallery-controls")&&!document.querySelector("#detail-image .image-placeholder-label").hidden'),'zero-image fallback');await widths('gallery-zero');
  await draw(photo);await b.wait('document.querySelector("#detail-image img")?.naturalWidth>0');
  check(await run('!document.querySelector("#detail-image button")&&document.querySelector("#detail-image .gallery-count").textContent.includes("1 / 1")'),'one image count with no inactive arrows');
  check(await run('document.querySelector("#detail-image .image-credit a").href.startsWith("https://commons.wikimedia.org/")'),'visible source attribution');await widths('gallery-one');
  // Repeated copies of the same approved image exercise capability, not photographic coverage.
  await run('window.testSpot='+JSON.stringify(photo)+';window.originalImages=SPOT_IMAGES[testSpot].images;SPOT_IMAGES[testSpot].images=[...originalImages,{...originalImages[0]},{...originalImages[0]}]');
  await draw(photo);await b.wait('document.querySelector("#detail-image img")?.naturalWidth>0');
  check(await run('document.querySelectorAll("#detail-image .gallery-controls button").length===2'),'multiple images accessible controls');
  const beforeNavigation=apiCalls;await b.click('.gallery-next');await settle();check(await run('document.querySelector(".gallery-count").textContent.includes("2 / 3")'),'next image');
  await b.call('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});await b.call('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});await settle();check(await run('document.querySelector(".gallery-count").textContent.includes("3 / 3")'),'keyboard right');
  await b.call('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowLeft',code:'ArrowLeft',windowsVirtualKeyCode:37});await b.call('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowLeft',code:'ArrowLeft',windowsVirtualKeyCode:37});check(await run('document.querySelector(".gallery-count").textContent.includes("2 / 3")'),'keyboard left');await b.click('.gallery-next');
  await b.click('.gallery-next');check(await run('document.querySelector(".gallery-count").textContent.includes("1 / 3")'),'next wraps');await b.click('.gallery-previous');check(await run('document.querySelector(".gallery-count").textContent.includes("3 / 3")'),'previous wraps');
  await b.call('Input.dispatchKeyEvent',{type:'keyDown',key:'Home',code:'Home',windowsVirtualKeyCode:36});await b.call('Input.dispatchKeyEvent',{type:'keyUp',key:'Home',code:'Home',windowsVirtualKeyCode:36});check(await run('document.querySelector(".gallery-count").textContent.includes("1 / 3")'),'keyboard Home');
  await b.call('Input.dispatchKeyEvent',{type:'keyDown',key:'End',code:'End',windowsVirtualKeyCode:35});await b.call('Input.dispatchKeyEvent',{type:'keyUp',key:'End',code:'End',windowsVirtualKeyCode:35});check(await run('document.querySelector(".gallery-count").textContent.includes("3 / 3")'),'keyboard End');
  await widths('gallery-multiple');check(await run('document.querySelector(".gallery-count").textContent.includes("3 / 3")'),'locale preserves gallery position');check(apiCalls===beforeNavigation,'gallery and language no API calls');
  await draw(zero);await draw(photo);check(await run('document.querySelector(".gallery-count").textContent.includes("1 / 3")'),'destination change resets gallery');
  const ax=(await b.call('Accessibility.getFullAXTree')).nodes;check(['Previous image','Next image'].every(name=>ax.some(n=>n.role?.value==='button'&&n.name?.value===name&&!n.ignored)),'gallery controls have accessible names');
  await run('SPOT_IMAGES[testSpot].images=[{...originalImages[0],rights_type:"researcher-original",author:"Synthetic researcher credit",source:"Researcher original; synthetic permission fixture",license:"Used with permission",licenseUrl:null}]');await draw(photo);await b.wait('document.querySelector("#detail-image .image-credit span")?.textContent.includes("permission")');
  await lang('ja');check(await run('document.querySelector("#detail-image .image-credit").textContent.includes("研究者の許可")'),'researcher permission caption Japanese');await lang('en');check(await run('document.querySelector("#detail-image .image-credit").textContent.includes("Used with researcher permission")&&!document.querySelector("#detail-image .image-credit a")'),'original-photo permission requires no invented public source/license URL');
  // Real decode failure on the selected image, followed by guarded stale callback.
  await run('window.oldFigure=document.querySelector("#detail-image figure");window.oldOnload=document.querySelector("#detail-image img").onload;SPOT_IMAGES[testSpot].images=[{...originalImages[0],src:"assets/spots/synthetic-broken.jpg"},originalImages[0]]');
  let delayedRequest=null,heroFixture=false;
  await b.call('Fetch.enable',{patterns:[{urlPattern:'*/assets/spots/synthetic-broken.jpg'},{urlPattern:'*/assets/spots/synthetic-delayed.jpg'},{urlPattern:'*/spot-images.js*'},{urlPattern:'*/researcher-photos.js*'}]});
  b.listen(e=>{if(e.method==='Fetch.requestPaused'){
   const p=e.params;if(p.request.url.includes('synthetic-delayed.jpg')){delayedRequest=p.requestId;return;}
   if(p.request.url.includes('/researcher-photos.js')){const photos=require('../researcher-photos.js');const source='window.HealingPathResearcherPhotos='+JSON.stringify({...photos,hero:require('../spot-images.js').spots['sorakuen-garden'].images[0]});b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'text/javascript'}],body:Buffer.from(source).toString('base64')});return;}
   if(p.request.url.includes('/spot-images.js')){
    if(!heroFixture){b.call('Fetch.continueRequest',{requestId:p.requestId});return;}
    const photo=require('../spot-images.js').spots['sorakuen-garden'].images[0];
    const source=fs.readFileSync('spot-images.js','utf8').replace('const HOMEPAGE_IMAGE=null;','const HOMEPAGE_IMAGE='+JSON.stringify(photo)+';');
    b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'text/javascript'}],body:Buffer.from(source).toString('base64')});return;
   }
   b.call('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'image/jpeg'}],body:Buffer.from('invalid synthetic image bytes').toString('base64')});
  }});
  await draw(photo);await b.wait('document.querySelector("#detail-image img")?.hidden===true');
  check(await run('!document.querySelector("#detail-image img").hasAttribute("src")&&!document.querySelector("#detail-image .image-placeholder-label").hidden'),'decode failure hides broken icon and keeps fallback');await widths('gallery-broken');
  await b.click('.gallery-next');await b.wait('document.querySelector("#detail-image img")?.naturalWidth>0');check(await run('document.querySelector(".gallery-count").textContent.includes("2 / 2")'),'can navigate past failed image');
  await draw(zero);await run('oldOnload()');check(await run('!document.querySelector("#detail-image img")&&!document.querySelector("#detail-image .image-placeholder-label").hidden'),'late previous-destination load cannot restore stale gallery');
  await run('SPOT_IMAGES[testSpot].images=[{...originalImages[0],src:"assets/spots/synthetic-delayed.jpg"}]');await draw(photo);
  await b.wait('!!document.querySelector("#detail-image img")');check(delayedRequest!==null,'actual image request delayed');
  check(await run('!document.querySelector("#detail-image .image-placeholder-label").hidden&&document.querySelector("#detail-image .spot-media").getBoundingClientRect().height>100'),'pending image keeps fallback and stable geometry');
  await draw(zero);await b.call('Fetch.fulfillRequest',{requestId:delayedRequest,responseCode:200,responseHeaders:[{name:'Content-Type',value:'image/jpeg'}],body:fs.readFileSync('assets/spots/sorakuen-garden.jpg').toString('base64')});await settle();
  check(await run('!document.querySelector("#detail-image img")'),'late network completion cannot replace new destination');
  await run('SPOT_IMAGES[testSpot].images=originalImages');
  check(await run('JSON.stringify([currentRecommendations,recommendationContext])')===canonical,'recommendation ranks/scores/explanation canonical data unchanged');
  check(await run('[...document.querySelectorAll(".recommendation-card")].every(c=>c.querySelectorAll("img").length<=1&&!c.querySelector(".gallery-controls"))'),'cards retain one image');
  await run('startNewExperience()');check(await run('!document.querySelector("#detail-image img")&&!document.querySelector("#detail-image .gallery-controls")'),'new experience clears old gallery');
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:60,transport_mode:'walk'});const identity=await run('HealingPathAuth.request("/api/auth/me")');const profile=await run('HealingPathAuth.request("/api/profile")');
  const beforeHome=apiCalls;await visitHome();await settle();check(apiCalls===beforeHome,'authenticated homepage still fetches no private info');check(await run('!document.body.textContent.includes('+JSON.stringify(identity.participant_username)+')'),'homepage exposes no participant identity');
  await b.click('.home-footer a');await b.wait('typeof authReady!=="undefined"&&authReady');check(await run('!HealingPathAuth.demo()'),'return preserves registered session');check(JSON.stringify(await run('HealingPathAuth.request("/api/profile")'))===JSON.stringify(profile),'registered exact profile preserved');
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>["healingPathLocale","healingPathMode"].includes(k))'),'no new sensitive browser storage');
  // Optional-photo integration uses one existing licensed photo, only in this intercepted response.
  heroFixture=true;await b.call('Network.setCacheDisabled',{cacheDisabled:true});await visitHome();await b.call('Page.reload',{ignoreCache:true});
  await b.wait('document.querySelector("#home-photo img")?.naturalWidth>0');
  check(await run('!document.querySelector("#home-photo .image-credit").hidden&&document.getElementById("home-art-note").hidden'),'optional hero photo has attribution instead of illustration claim');await widths('home-photo');
  check(external===0&&errors===0,'no external resources/providers or JavaScript exceptions');
  console.log('Homepage/gallery production UI: PASS ('+checks+' checks). Synthetic screenshots: '+output);
 }finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
