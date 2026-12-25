// Phase 4.8C: real production Reflection, synthetic accounts, offline providers.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs'),{registerProfile}=require('./browser_auth_helpers.cjs');
const api='http://127.0.0.1:8001',front='http://127.0.0.1:5500';
let checks=0;function check(v,label){assert(v,label);checks++;}
(async()=>{
 check((await(await fetch(api+'/api/test-auth')).json()).backend==='isolated-auth','isolated synthetic backend');
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-reflection-'));
 let errors=0,posts=0,paid=0,mode='',held=null;
 b.listen(e=>{
  if(e.method==='Runtime.exceptionThrown')errors++;
  if(e.method==='Network.requestWillBeSent'){
   const r=e.params.request;if(/openai\.com|googleapis\.com/.test(r.url))paid++;
   if(r.method==='POST'&&r.url.endsWith('/feedback'))posts++;
  }
  if(e.method==='Fetch.requestPaused'){
   const p=e.params;
   if((mode==='hold-load'&&p.request.method==='GET')||(mode==='hold-response'&&p.request.method==='POST'))held=p.requestId;
   else if(mode==='fail-load'&&p.request.method==='GET')b.call('Fetch.failRequest',{requestId:p.requestId,errorReason:'Failed'});
   else b.call('Fetch.continueRequest',{requestId:p.requestId});
  }
 });
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)});
 const run=s=>b.evaluate(s);
 async function key(selector,key,code,virtual){
  await run('document.querySelector('+JSON.stringify(selector)+').focus()');
  await b.call('Input.dispatchKeyEvent',{type:'keyDown',key,code,windowsVirtualKeyCode:virtual,...(key==='Enter'?{text:'\r'}:{})});
  await b.call('Input.dispatchKeyEvent',{type:'keyUp',key,code,windowsVirtualKeyCode:virtual});
 }
 async function recommend(){await run('goTo(0)');await require('./browser_site_helpers.cjs').selectResearchReference(b);await b.click('#recommendation-button');await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');await b.click('.detail-button');await b.wait('cur===2');}
 async function reflect(){await run('goTo(4)');await b.wait('!document.getElementById("feedback-form").hidden&&document.getElementById("feedback-card").getAttribute("aria-busy")==="false"');}
 async function widths(name){
  for(const width of [320,390,768,1440]){
   await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});
   check(await run('document.documentElement.scrollWidth<=innerWidth&&document.getElementById("feedback-card").scrollWidth<=document.getElementById("feedback-card").clientWidth'),'no overflow '+name+'/'+width);
   check(await run('[...document.querySelectorAll("#feedback-card select,#feedback-card button")].filter(e=>!e.closest("[hidden]")).every(e=>e.getBoundingClientRect().height>=44)'),'native touch targets '+name+'/'+width);
   const shot=await b.call('Page.captureScreenshot',{captureBeyondViewport:true});fs.writeFileSync(path.join(output,name+'-'+width+'.png'),Buffer.from(shot.data,'base64'));
  }
 }
 const canonical=()=>run('HealingPathAuth.request("/api/experiences/"+activeExperience.get().id+"/feedback")');
 try{
  await b.call('Page.navigate',{url:front+'/login.html'});await b.wait('document.readyState==="complete"&&!!document.getElementById("demo-entry")');await b.click('#demo-entry');await b.wait('typeof authReady!=="undefined"&&authReady');
  check(await run('document.getElementById("supported-region").textContent.includes("神戸・阪神の18か所")&&!document.getElementById("supported-region").closest("[hidden]")'),'supported geography visible');
  await run('goTo(4)');check(await run('document.getElementById("feedback-form").hidden&&document.getElementById("feedback-status").textContent.includes("オンライン評価とは別")'),'demo separates online evaluation');check(posts===0,'demo no feedback writes');
  await registerProfile(b,{green_pref:.55,water_pref:.6,open_pref:.65,max_accept_min:120,transport_mode:'walk'});await recommend();
  mode='hold-load';held=null;await b.call('Fetch.enable',{patterns:[{urlPattern:'*/feedback',requestStage:'Request'}]});await run('goTo(4)');
  const deadline=Date.now()+10000;while(!held&&Date.now()<deadline)await run('new Promise(r=>setTimeout(r,50))');check(!!held,'real load request held');
  check(await run('document.getElementById("feedback-reload").disabled&&document.getElementById("feedback-status").textContent.includes("確認しています")'),'visible loading and disabled reload');
  await run('HealingPathFeedback.reload()');mode='';await b.call('Fetch.continueRequest',{requestId:held});await b.call('Fetch.disable');await reflect();
  check(await run('document.querySelectorAll("#feedback-fields select").length===6'),'six existing feedback fields');
  check(await run('["environment_match","choose_similar_again","activity_usefulness","journey_burden_perception"].every(k=>document.getElementById("feedback-form").elements[k].disabled)'),'not-arrived applicability preserved');
  check(await run('document.getElementById("feedback-environment_match-hint").textContent.includes("到着")&&document.getElementById("feedback-activity_usefulness-hint").textContent.includes("過ごし方の記録")'),'specific applicability explanations');
  check(await run('document.getElementById("feedback-overall_satisfaction").options[5].text.includes("とても満足")'),'satisfaction anchors retain positive direction');
  const ax=(await b.call('Accessibility.getFullAXTree')).nodes;
  const dom=await b.call('DOM.getDocument');
  const fields=await b.call('DOM.querySelectorAll',{nodeId:dom.root.nodeId,selector:'#feedback-fields select'});
  const described=await Promise.all(fields.nodeIds.map(nodeId=>b.call('DOM.describeNode',{nodeId})));
  const feedbackIds=new Set(described.map(r=>r.node.backendNodeId));
  check(ax.filter(n=>feedbackIds.has(n.backendDOMNodeId)&&n.role?.value==='combobox'&&!n.ignored&&n.name?.value).length===6,'six feedback selects have accessible names');
  check(await run('[...document.querySelectorAll("#feedback-fields select[aria-describedby]")].every(s=>!!document.getElementById(s.getAttribute("aria-describedby")))'),'applicability descriptions linked');
  await key('#feedback-preview','Enter','Enter',13);check(posts===0&&await run('document.getElementById("feedback-status").textContent.includes("1項目以上")'),'all-null skip sends nothing');
  await key('#feedback-recommendation_suitability','End','End',35);check(await run('document.getElementById("feedback-recommendation_suitability").value==="5"'),'native keyboard rating');
  await key('#feedback-recommendation_suitability','Tab','Tab',9);check(await run('document.activeElement.id==="feedback-overall_satisfaction"'),'Tab skips inapplicable selects');
  await key('#feedback-overall_satisfaction','End','End',35);
  await widths('unsubmitted');
  await key('#feedback-preview','Enter','Enter',13);check(await run('!document.getElementById("feedback-review").hidden&&document.activeElement.id==="feedback-send"'),'keyboard review and confirmation focus');
  check(posts===0&&await run('document.getElementById("feedback-review-values").textContent.includes("5 — とても満足している")'),'review labels and no write before confirmation');
  await widths('confirmation');
  await key('#feedback-edit','Enter','Enter',13);check(await run('document.activeElement.id==="feedback-recommendation_suitability"&&!document.getElementById("feedback-fields").disabled'),'edit returns to answer');
  await key('#feedback-preview','Enter','Enter',13);
  // Lose a response AFTER real backend persistence. Retry must return one row.
  mode='hold-response';held=null;await b.call('Fetch.enable',{patterns:[{urlPattern:'*/feedback',requestStage:'Response'}]});await b.click('#feedback-send');
  const end=Date.now()+10000;while(!held&&Date.now()<end)await run('new Promise(r=>setTimeout(r,50))');check(!!held,'real saved response held');
  const firstPosts=posts;await run('HealingPathFeedback.save();HealingPathFeedback.reload()');check(posts===firstPosts&&await run('document.getElementById("feedback-reload").disabled'),'no double submission or reload during save');
  mode='';await b.call('Fetch.failRequest',{requestId:held,errorReason:'Failed'});await b.call('Fetch.disable');
  await b.wait('!document.getElementById("feedback-send").disabled&&document.getElementById("feedback-status").textContent.includes("保存を確認できません")');
  const stored=(await canonical()).feedback;check(!!stored&&stored.environment_match===null&&stored.overall_satisfaction===5,'server saved one canonical optional record');
  await b.click('#feedback-send');await b.wait('document.getElementById("feedback-review").hidden');
  check((await canonical()).feedback.id===stored.id,'uncertain response retry uses same immutable row');
  check(await run('document.getElementById("feedback-fields").disabled&&document.activeElement.id==="feedback-status"'),'saved immutable state and accessible confirmation');
  check(await run('document.getElementById("feedback-status").textContent.includes("無効")'),'disabled processing result');
  await widths('saved');
  await b.click('#feedback-reload');await b.wait('document.getElementById("feedback-status").textContent.includes("保存済み")');
  check(await run('document.getElementById("feedback-overall_satisfaction").value==="5"&&document.getElementById("feedback-fields").disabled'),'previously submitted canonical values');
  await run('startNewExperience()');await b.wait('cur===0');await recommend();
  mode='fail-load';await b.call('Fetch.enable',{patterns:[{urlPattern:'*/feedback',requestStage:'Request'}]});await run('goTo(4)');await b.wait('document.getElementById("feedback-status").textContent.includes("保存を確認できません")');
  check(await run('document.getElementById("feedback-form").hidden&&!document.getElementById("feedback-reload").disabled'),'loading failure recoverable without fake saved state');
  mode='';await b.call('Fetch.disable');await b.click('#feedback-reload');await reflect();check(await run('!document.getElementById("feedback-fields").disabled'),'manual load retry recovers');
  await run('startNewExperience()');await b.wait('cur===0');await recommend();await run('goTo(3)');await b.wait('!document.getElementById("activity-panel").hidden');await b.click('#activity-arrived');await b.click('[data-readiness="continue"]');
  await b.wait('(async()=>!!(await HealingPathAuth.request("/api/experiences/"+activeExperience.get().id)).activity_family)()');await reflect();
  check(await run('[...document.querySelectorAll("#feedback-fields select")].every(s=>!s.disabled)'),'self-reported arrival and recorded activity enable applicable fields');
  await widths('applicable');
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>k==="healingPathMode")'),'no persistent feedback/profile cache');
  await fetch(api+'/api/test-auth/expire',{method:'POST'});await b.click('#feedback-reload');await b.wait('document.readyState==="complete"&&!!document.getElementById("loginForm")');
  check(await run('location.hash==="#expired"'),'session expiry on load returns login');check(errors===0&&paid===0,'no JS exceptions or paid provider requests');
  console.log('Reflection production UI: PASS ('+checks+' checks). Synthetic screenshots: '+output);
 }finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
