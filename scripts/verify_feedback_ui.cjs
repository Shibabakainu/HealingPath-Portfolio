// Real production Reflection with synthetic accounts and isolated backend.
const assert=require('node:assert/strict');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
let checks=0;function check(v,s){assert(v,s);checks++}
(async()=>{
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');let posts=0,errors=0,fail=false;
 b.listen(e=>{if(e.method==='Runtime.exceptionThrown')errors++;if(e.method==='Network.requestWillBeSent'&&e.params.request.method==='POST'&&e.params.request.url.endsWith('/feedback'))posts++;
  if(e.method==='Fetch.requestPaused')b.call(fail?'Fetch.failRequest':'Fetch.continueRequest',fail?{requestId:e.params.requestId,errorReason:'Failed'}:{requestId:e.params.requestId}).catch(()=>{});
 });
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:"window.HEALINGPATH_API_BASE_URL='http://127.0.0.1:8001'"});
 async function recommend(){await b.evaluate('goTo(0)');await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait('cur===1');await b.click('.detail-button');await b.wait('cur===2');}
 async function reflect(){await b.evaluate('goTo(4)');await b.wait("!document.getElementById('feedback-form').hidden");}
 async function choose(key,value){await b.evaluate('document.getElementById("feedback-form").elements['+JSON.stringify(key)+'].value='+JSON.stringify(value));}
 const feedback=()=>b.evaluate('HealingPathAuth.request("/api/experiences/"+activeExperience.get().id+"/feedback")');
 try{
  await b.call('Page.navigate',{url:'http://127.0.0.1:5500/login.html'});await b.wait("document.readyState==='complete'&&!!document.getElementById('demo-entry')");await b.click('#demo-entry');await b.wait("typeof authReady!=='undefined'&&authReady");
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:120,transport_mode:'walk'});
  await recommend();await reflect();check(await b.evaluate('document.getElementById("feedback-form").elements.activity_usefulness.disabled'),'activity N/A');check(await b.evaluate('document.getElementById("feedback-form").elements.environment_match.disabled'),'environment N/A');
  await b.click('#feedback-preview');check(posts===0,'empty does not submit');
  await choose('recommendation_suitability','4');await b.click('#feedback-preview');check(await b.evaluate('!document.getElementById("feedback-review").hidden'),'review');check(posts===0,'review no write');
  await b.click('#feedback-edit');check(await b.evaluate('!document.getElementById("feedback-fields").disabled'),'edit before submission');await b.click('#feedback-preview');
  fail=true;await b.call('Fetch.enable',{patterns:[{urlPattern:'*/feedback',requestStage:'Request'}]});await b.click('#feedback-send');await b.wait("!document.getElementById('feedback-send').disabled");check((await feedback().catch(()=>null))===null,'controlled network unavailable');await b.call('Fetch.disable');fail=false;
  check((await feedback()).feedback===null,'failed write no false saved record');await b.click('#feedback-send');await b.wait("document.getElementById('feedback-review').hidden");
  let result=await feedback();check(result.feedback.recommendation_suitability===4&&result.feedback.environment_match===null,'canonical partial saved');check(await b.evaluate('document.getElementById("feedback-fields").disabled'),'immutable controls');
  const before=posts;await b.evaluate('HealingPathFeedback.save()');check(posts===before,'duplicate disabled');
  for(const width of [320,390,768,1440]){await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});check(await b.evaluate('document.documentElement.scrollWidth<=innerWidth'),'no overflow '+width);check(await b.evaluate('[...document.querySelectorAll("#feedback-card select")].every(s=>s.getBoundingClientRect().height>=44&&s.closest("label"))'),'labelled touch controls '+width);}
  check(await b.evaluate('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>k==="healingPathMode")'),'no persistent feedback');check(await b.evaluate('document.querySelectorAll("#feedback-card textarea,#feedback-card input[type=text]").length===0'),'no free text');
  await b.click('.screen:nth-child(5) .primary-btn');await b.wait('cur===0');await recommend();await b.evaluate('goTo(3)');await b.wait("!document.getElementById('activity-panel').hidden");await b.click('#activity-arrived');await b.click('[data-readiness="continue"]');
  await b.wait('(async()=>{const e=await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id);return !!e.activity_family})()');await reflect();
  check(await b.evaluate('!document.getElementById("feedback-form").elements.activity_usefulness.disabled&&!document.getElementById("feedback-form").elements.environment_match.disabled'),'applicable activity and environment');
  await choose('activity_usefulness','5');await choose('choose_similar_again','false');await b.click('#feedback-preview');
  await fetch('http://127.0.0.1:8001/api/test-auth/expire',{method:'POST'});await b.click('#feedback-send');await b.wait("document.readyState==='complete'&&!!document.getElementById('loginForm')");check(await b.evaluate('location.hash==="#expired"'),'expiry recovery');
  const demoBefore=posts;await b.click('#demo-entry');await b.wait("typeof authReady!=='undefined'&&authReady");await b.evaluate('goTo(4)');check(await b.evaluate('document.getElementById("feedback-form").hidden'),'demo no submission form');check(posts===demoBefore,'demo zero feedback writes');check(errors===0,'no JS exceptions');
  console.log('Feedback production UI: PASS ('+checks+' checks)');
 }finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
