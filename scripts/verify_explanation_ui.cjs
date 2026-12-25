// Real production HTML and isolated migrated backend; synthetic inputs, no paid services.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
const records=JSON.parse(fs.readFileSync('tests/fixtures/text_interpretation_ja.json','utf8'));
const api='http://127.0.0.1:8001',front='http://127.0.0.1:5500';
let checks=0;function check(v,label){assert(v,label);checks++;}
(async()=>{
 check((await(await fetch(api+'/api/test-auth')).json()).backend==='isolated-auth','isolated backend');
 await fetch(api+'/api/test-journey',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"map_key":false}'});
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-explanation-'));
 let network=0,errors=0;
 b.listen(e=>{if(e.method==='Network.requestWillBeSent'&&e.params.request.url.includes('/api/'))network++;if(e.method==='Runtime.exceptionThrown')errors++;});
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:"window.HEALINGPATH_API_BASE_URL='http://127.0.0.1:8001'"});
 const run=s=>b.evaluate(s);
 async function recommend(text=''){
  await run('goTo(0);document.getElementById("emotion-text").value='+JSON.stringify(text));
  await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');
  try{await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');}
  catch(error){throw new Error(error.message+' '+await run('JSON.stringify({screen:cur,error:document.getElementById("recommendation-error").textContent,ready:authReady,overview:document.getElementById("mechanism-overview").open})'));}
 }
 async function keyboard(selector){
  await b.call('Page.bringToFront');
  await run('document.querySelector('+JSON.stringify(selector)+').focus()');
  await b.call('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,text:'\r'});
  await b.call('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
 }
 async function inspectCards(){
  const expected=await run('recommendationContext.explanation');
  check(expected.spots.length===6,'canonical explanation Top 6');
  const calls=network;
  for(let i=0;i<6;i++){
   const selector='.recommendation-card:nth-child('+(i+1)+') .explanation-panel';
   check(!(await run('document.querySelector('+JSON.stringify(selector)+').open')),'collapsed initially '+i);
   await b.click(selector+' summary');
   const view=await run('(()=>{const p=document.querySelector('+JSON.stringify(selector)+');return {open:p.open,text:p.textContent,meters:[...p.querySelectorAll("meter")].map(m=>({value:m.value,label:m.getAttribute("aria-label")}))}})()');
   check(view.open,'opens '+i);check(view.meters.length===10,'five paired dimensions '+i);
   const spot=expected.spots[i];
   for(let d=0;d<5;d++){
    check(view.meters[d*2].value===expected.need_vector[d],'exact need '+i+'/'+d);
    check(view.meters[d*2+1].value===spot.spot_vector[d],'exact spot '+i+'/'+d);
    check(!!view.meters[d*2].label&&!!view.meters[d*2+1].label,'semantic labels '+i+'/'+d);
   }
   for(const key of ['match_score','feasibility','final_score','distance_factor','difficulty_penalty'])check(view.text.includes(spot[key].toFixed(3)),'canonical '+key+' '+i);
   check(view.text.includes('コサイン類似度')&&view.text.includes('実測値ではありません'),'match/annotation semantics '+i);
   check(view.text.includes('Journey')&&view.text.includes('基準移動時間')&&view.text.includes('1.5倍'),'reference/live distinction '+i);
   await b.click(selector+' summary');
  }
  check(network===calls,'opening all panels causes no API/provider requests');
 }
 try{
  await b.call('Page.navigate',{url:front+'/login.html'});await b.wait('document.readyState==="complete"&&!!document.getElementById("demo-entry")');await b.click('#demo-entry');await b.wait('typeof authReady!=="undefined"&&authReady');
  await keyboard('#mechanism-overview summary');check(await run('document.getElementById("mechanism-overview").open'),'overview keyboard opens');
  check(await run('document.querySelectorAll("#mechanism-overview li").length===8'),'eight mechanism steps');
  await keyboard('#mechanism-overview summary');check(!(await run('document.getElementById("mechanism-overview").open')),'overview keyboard closes');
  await recommend();await inspectCards();
  check(await run('!document.querySelector(".explanation-personalization")'),'demo no personalization');
  check(await run('document.querySelector(".explanation-text").textContent.includes("補正はありません")'),'no text truthful');
  for(const width of [320,390,768,1440]){
   await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});
   await keyboard('.recommendation-card summary');
   check(await run('document.querySelector(".recommendation-card details").open'),'card keyboard opens '+width);
   check(await run('document.documentElement.scrollWidth<=innerWidth&&[...document.querySelectorAll(".recommendation-card")].every(e=>e.scrollWidth<=e.clientWidth)'),'no card/document overflow '+width);
   check(await run('document.querySelector(".recommendation-card summary").getBoundingClientRect().height>=44'),'touch target '+width);
   await run('document.querySelector(".recommendation-card summary").scrollIntoView({block:"start"})');
   const shot=await b.call('Page.captureScreenshot',{captureBeyondViewport:false});fs.writeFileSync(path.join(output,width+'-explanation.png'),Buffer.from(shot.data,'base64'));
   await keyboard('.recommendation-card summary');
   await b.click('.detail-button');await b.wait('cur===2');await keyboard('#detail-mechanism summary');
   check(await run('document.querySelector("#detail-mechanism details").open&&document.querySelectorAll("#detail-mechanism meter").length===10'),'detail keyboard and values '+width);
   check(await run('document.documentElement.scrollWidth<=innerWidth'),'detail no overflow '+width);
   await run('goTo(1)');
  }
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:120,transport_mode:'walk'});
  await run('(async()=>{const p=await HealingPathAuth.request("/api/personalization");await HealingPathAuth.write("/api/personalization/enable",{expected_revision:p.revision})})()');
  await recommend();check(await run('!document.querySelector(".explanation-personalization")'),'enabled zero adjustment stays simple');
  await b.click('.detail-button');await b.wait('cur===2');await run('goTo(3)');await b.wait('!document.getElementById("activity-panel").hidden');await b.click('#activity-arrived');await b.click('[data-readiness="continue"]');
  await b.wait('(async()=>!!(await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id)).activity_family)()');
  await run('goTo(4)');await b.wait('!document.getElementById("feedback-form").hidden');
  await run('document.getElementById("feedback-form").elements.environment_match.value="5";document.getElementById("feedback-form").elements.choose_similar_again.value="true"');
  await b.click('#feedback-preview');await b.click('#feedback-send');await b.wait('document.getElementById("feedback-review").hidden');
  await recommend(records.find(r=>r.id==='combined').text);await inspectCards();
  check(await run('!!document.querySelector(".explanation-personalization")'),'learned canonical section appears');
  check(await run('document.querySelector(".explanation-personalization").textContent.includes("0.55")'),'exact non-rubric base');
  check(await run('document.querySelector(".explanation-text").textContent.includes("補正が適用されました")'),'applied text wording');
  check(await run('!document.querySelector(".explanation-body").textContent.includes(document.getElementById("emotion-text").value)'),'no raw text repeated');
  const before=await run('JSON.stringify(recommendationContext.explanation)'),id=await run('activeExperience.get().id');
  await run('(async()=>{const p=await HealingPathAuth.request("/api/profile");await HealingPathAuth.write("/api/profile",{...p,green_pref:.1,expected_revision:p.revision,revision:undefined},"PUT")})()');
  const after=await run('HealingPathAuth.request('+JSON.stringify('/api/experiences/'+id+'/explanation')+').then(JSON.stringify)');check(after===before,'profile edits never rewrite explanation');
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>k==="healingPathMode")'),'no persistent explanation/profile/credential cache');
  await recommend('synthetic no supplementary interpretation');
  check(await run('document.querySelector(".explanation-text").textContent.includes("追加の補正はありません")'),'no-change text wording');
  await recommend('解析失敗の合成テスト。');
  check(await run('document.querySelector(".explanation-text").textContent.includes("解析を利用できなかった")'),'fallback text wording');
  check(errors===0,'no JS exceptions');
  console.log('Explanation production UI: PASS ('+checks+' checks). Synthetic demo screenshots: '+output);
 }finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
