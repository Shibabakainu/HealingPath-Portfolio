// Offline production UI checks; backend tests/journey_browser_api.py on port 8001.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {openBrowser}=require('./browser_cdp.cjs');
const {selectPolicyFixture}=require('./journey_policy_fixture.cjs');
let checks=0;function check(v,label){assert(v,label);checks++}
(async()=>{
 const browser=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');let posts=0,storageWrites=0,errors=0;
 browser.listen(e=>{if(e.method==='Runtime.exceptionThrown')errors++;if(e.method==='Network.requestWillBeSent'&&e.params.request.method==='POST')posts++});
 await browser.call('Page.addScriptToEvaluateOnNewDocument',{source:"window.HEALINGPATH_API_BASE_URL='http://127.0.0.1:8001';window.activityWrites=0;const originalWrite=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if(/readiness|capability_used|journey_burden|latitude|longitude/.test(String(v)))activityWrites++;return originalWrite.call(this,k,v)};"});
 async function enter(id){await selectPolicyFixture(browser,id);await browser.click('.detail-screen .primary-btn');await browser.wait("!document.querySelector('#activity-panel').hidden");await browser.wait("document.querySelector('#journey-official').href.startsWith('https://')");}
 async function choose(mode){await browser.click('[data-readiness="'+mode+'"]');}
 try{
 await browser.call('Page.navigate',{url:'http://127.0.0.1:5500/HealingPath_Prototype.html'});await browser.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");
 await browser.click('#demo-entry');await browser.wait("typeof authReady!=='undefined'&&authReady");
 await browser.evaluate('goTo(3)');check(await browser.evaluate("document.querySelector('#activity-panel').hidden"),'Invalid selection hides readiness');
 await browser.evaluate('goTo(0)');await require('./browser_site_helpers.cjs').selectResearchReference(browser);await browser.click('#recommendation-button');await browser.wait('currentRecommendations.length===6');
 await enter('suma-rikyu-park');
 // Ensure the static projection fetch has completed before selecting.
 await browser.wait("performance.getEntriesByType('resource').some(r=>r.name.endsWith('/data/activity_metadata.json'))");
 const before=posts;
 check(await browser.evaluate("!document.querySelector('#activity-arrived').checked&&document.querySelector('#activity-output').hidden"),'Arrival not inferred');
 check(await browser.evaluate("document.querySelector('#activity-access').textContent.includes('入園')"),'Additional access retained');
 check(await browser.evaluate("document.querySelectorAll('[data-readiness]').length===4"),'Four readiness choices');
 await choose('rest');check(await browser.evaluate("document.querySelector('#activity-output').hidden"),'Readiness alone cannot imply arrival');
 await browser.click('#activity-arrived');await browser.wait("!document.querySelector('#activity-output').hidden");
 check(await browser.evaluate("document.querySelector('#activity-title').textContent.includes('休み')"),'Rest preference');
 check(await browser.evaluate("document.querySelector('#activity-area').textContent.includes('潮見台')"),'Suggestion uses bounded documented area');
 check(await browser.evaluate("!!document.querySelector('#activity-reason').textContent&&document.querySelectorAll('#activity-alternatives button').length===2"),'Explanation and bounded alternatives');
 await browser.click('#activity-alternatives button');check(await browser.evaluate("!!document.querySelector('#activity-title').textContent"),'Alternative switch');
 await browser.evaluate("document.querySelector('#activity-duration').value='30';document.querySelector('#activity-duration').dispatchEvent(new Event('change'))");
 check(await browser.evaluate("document.querySelector('#activity-time').textContent.includes('30')"),'Duration change');
 await choose('short');check(await browser.evaluate("document.querySelector('#activity-time').textContent.includes('5分')"),'Short override');
 await choose('continue');check(await browser.evaluate("!document.querySelector('#activity-output').hidden"),'Continue selection');
 await browser.click('#activity-back');check(await browser.evaluate("document.querySelector('#journey-travel').open"),'Journey controls accessible');
 await browser.click('#activity-arrived');check(await browser.evaluate("document.querySelector('#activity-output').hidden"),'Unconfirm clears output');
 await choose('stop');check(await browser.evaluate("document.querySelector('#activity-output').hidden&&document.querySelector('#activity-status').textContent.includes('終了')"),'Stop without arrival pushes nothing');
 check(posts===before,'Choices, alternatives, duration and stop send no requests');
 await enter('sorakuen-garden');check(await browser.evaluate("!document.querySelector('#activity-arrived').checked&&document.querySelector('#activity-output').hidden"),'Changing spot clears readiness/activity');
 await browser.click('#activity-arrived');await choose('continue');await browser.wait("!document.querySelector('#activity-output').hidden");
 check(await browser.evaluate("document.querySelector('#activity-reason').textContent.includes('負担は分からない')"),'Fallback burden unknown');
 check(await browser.evaluate("document.querySelector('#journey-locate').disabled&&document.querySelector('#journey-official').href.startsWith('https://')"),'Fallback navigation preserved');
 await browser.evaluate("document.querySelector('#journey-mode').value='driving';document.querySelector('#journey-mode').dispatchEvent(new Event('change'))");
 await browser.wait("!document.querySelector('#activity-panel').hidden");
 check(await browser.evaluate("!document.querySelector('#activity-arrived').checked&&document.querySelector('#activity-output').hidden"),'Mode/context change clears guidance');
 await browser.click('#activity-arrived');await choose('continue');await browser.wait("!document.querySelector('#activity-output').hidden");
 await browser.click('#activity-stop');check(await browser.evaluate("document.querySelector('#activity-output').hidden"),'Independent stop control');
 await choose('continue');
 const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-activity-'));
 for(const width of [320,390,768,1440]){await browser.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});check(await browser.evaluate('document.documentElement.scrollWidth<=innerWidth'),'No overflow '+width);const shot=await browser.call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});fs.writeFileSync(path.join(output,width+'.png'),Buffer.from(shot.data,'base64'));}
 check(await browser.evaluate('activityWrites===0'),'No sensitive state persistence');
 await browser.evaluate('goTo(0);fetchRecommendations()');await browser.wait("cur===1&&!document.querySelector('#recommendation-button').disabled");
 check(await browser.evaluate("document.querySelector('#activity-panel').hidden&&document.querySelector('#activity-output').hidden"),'New recommendation flow clears activity');
 await enter('sorakuen-garden');await browser.click('#activity-arrived');await choose('continue');await browser.wait("!document.querySelector('#activity-output').hidden");
 await browser.click('#journey-reflection');check(await browser.evaluate("cur===4&&document.querySelector('#activity-output').hidden"),'Reflection clears activity');
 await browser.click('.screen:nth-child(5) .primary-btn');check(await browser.evaluate("cur===0&&selectedRecommendation===null&&document.querySelector('#activity-panel').hidden"),'New experience clears state');
 check(await browser.evaluate("!document.querySelector('.step-item')"),'No static checklist');check(errors===0,'No JS exceptions');
 console.log('Activity production UI: PASS ('+checks+' checks). Screenshots: '+output);
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
