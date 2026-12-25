// REAL production pages + REAL recommendation API with an injected offline analyzer.
// Backend: python -B -m uvicorn --app-dir tests text_browser_api:app --port 8000
// Frontend: python -B -m scripts.serve_frontend
// Run: node scripts/verify_text_ui.cjs [chromium-executable]
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto');
const {openBrowser}=require('./browser_cdp.cjs');
const frontend='http://127.0.0.1:5500',api=(process.env.HEALINGPATH_TEST_BACKEND_URL||'http://127.0.0.1:8000').replace(/\/$/,'');
const records=JSON.parse(fs.readFileSync(path.join(__dirname,'../tests/fixtures/text_interpretation_ja.json'),'utf8'));
const combined=records.find(r=>r.id==='combined');
const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-text-ui-'));
let checks=0;
const check=(v,label)=>{assert.ok(v,label);checks++;};
const equal=(v,w,label)=>{assert.deepEqual(v,w,label);checks++;};
(async()=>{
  const identity=await fetch(api+'/api/test-text-analyzer');
  check(identity.ok&&(await identity.json()).analyzer==='browser-offline','Offline test backend required before sending any text');
  const source=await (await fetch(frontend+'/HealingPath_Prototype.html')).text();
  const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
  equal(hash(source),hash(fs.readFileSync(path.join(__dirname,'../HealingPath_Prototype.html'))),'Real served app matches workspace');
  check(!/OPENAI_API_KEY|api\.openai\.com|Bearer\s/.test(source),'Provider configuration/key is absent from frontend');
  const browser=await openBrowser(process.argv[2]||'C:/Program Files/Google/Chrome/Application/chrome.exe');
  await browser.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)});
  // Keep a user-owned configured production backend running on 8000. Only this
  // isolated test browser redirects its recommendation transport to the fake API.
  // No production source, renderer, state, or provider configuration is changed.
  let routingError;
  if(api!=='http://127.0.0.1:8000'){
    const target=new URL(api);
    check(target.protocol==='http:'&&['127.0.0.1','localhost'].includes(target.hostname),'Fake test transport stays local');
    browser.listen(event=>{
      if(event.method==='Fetch.requestPaused')browser.call('Fetch.continueRequest',{
        requestId:event.params.requestId,url:api+'/api/recommendations'
      }).catch(()=>{routingError=true;});
    });
    await browser.call('Fetch.enable',{patterns:[{urlPattern:'http://127.0.0.1:8000/api/recommendations'}]});
  }
  const errors=[],posts=[];
  let responseId;
  browser.listen(event=>{
    const p=event.params||{};
    if(event.method==='Runtime.exceptionThrown'||(event.method==='Runtime.consoleAPICalled'&&p.type==='error')) errors.push(event.method);
    if(event.method==='Network.requestWillBeSent'&&p.request.method==='POST'&&(p.request.url.endsWith('/api/recommendations')||p.request.url.endsWith('/api/experiences'))) posts.push(JSON.parse(p.request.postData));
    if(event.method==='Network.responseReceived'&&(p.response.url.endsWith('/api/recommendations')||p.response.url.endsWith('/api/experiences'))){
      check(p.response.status===200,'Production recommendation POST succeeds');responseId=p.requestId;
    }
  });
  async function open(file,selector){
    await browser.call('Page.navigate',{url:frontend+'/'+file});
    await browser.wait("document.readyState==='complete'&&!!document.querySelector("+JSON.stringify(selector)+')');
    if(selector==='#recommendation-button')await browser.wait("typeof authReady!=='undefined'&&authReady");
  }
  async function submit(text){
    await open('HealingPath_Prototype.html','#recommendation-button');
    await browser.evaluate('document.querySelector("#emotion-text").value='+JSON.stringify(text)+';document.querySelector("#fatigue-slider").value=5;document.querySelector("#fatigue-slider").dispatchEvent(new Event("input",{bubbles:true}))');
    const before=posts.length;responseId=null;
    await require('./browser_site_helpers.cjs').selectResearchReference(browser);await browser.click('#recommendation-button');
    await browser.wait("!document.querySelector('.results-screen').hidden&&!document.querySelector('#recommendation-button').disabled&&document.querySelectorAll('.recommendation-card').length===6");
    equal(posts.length,before+1,'Screen 1 issues exactly one actual request');
    check(responseId,'Actual API response observed');
    const response=await browser.call('Network.getResponseBody',{requestId:responseId});
    const body=JSON.parse(response.base64Encoded?Buffer.from(response.body,'base64').toString():response.body);
    const request=posts.at(-1);
    equal(Object.keys(request).sort(),(request.client_request_id?(text.trim()?['client_request_id','current_state','emotion_text']:['client_request_id','current_state']):(text.trim()?['emotion_text','max_accept_min','profile','state']:['max_accept_min','profile','state'])).sort(),'Request includes no account identifiers');
    if(text.trim()) equal(request.emotion_text,text.trim(),'Non-empty textarea reaches actual POST');
    else check(!Object.hasOwn(request,'emotion_text'),'Blank text omitted');
    equal(await browser.evaluate('[...document.querySelectorAll(".recommendation-card")].map(c=>c.dataset.spotId)'),body.recommendations.slice(0,6).map(r=>r.spot_id),'Top 6 preserves real API order');
    equal(await browser.evaluate('document.querySelector("#analysis-summary").dataset.analysisStatus'),body.analysis.status,'UI status follows actual API metadata');
    const persisted=await browser.evaluate('JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)])');
    if(text.trim()) check(!persisted.includes(text.trim()),'Raw text not saved in browser storage');
    check(!JSON.stringify(body).includes(text.trim())||!text.trim(),'Raw text not echoed in response');
    return {request,body};
  }
  try{
    await open('HealingPath_Prototype.html','#loginForm');
    await browser.click('#demo-entry');await browser.wait("typeof authReady!=='undefined'&&authReady&&!!document.querySelector('#recommendation-button')");
    equal(await browser.evaluate('document.querySelectorAll(".emo").length'),0,'Disconnected emoji picker removed');
    equal(await browser.evaluate('document.querySelector("#emotion-text").maxLength'),1000,'Textarea length limited');
    const baseline=await submit('');
    equal(baseline.body.analysis.status,'not_requested','No text skips analysis');
    equal((await submit(' \n ')).body.recommendations,baseline.body.recommendations,'Whitespace retains baseline');
    const demo=await submit(combined.text);
    equal(demo.request.profile,{green_pref:.7,water_pref:.6,open_pref:.5},'Demo baseline preserved');
    equal(demo.body.analysis.steps,combined.expected,'All six validated steps reach metadata');
    equal(demo.body.analysis.effective_state,{stress_level:7,cognitive_fatigue:6,social_need:-1},'Bounded effective state matches example');
    equal(await browser.evaluate('document.querySelector("#fatigue-slider").value'),'5','Explicit slider is not rewritten');
    check((await browser.evaluate('document.querySelector("#analysis-summary").textContent')).includes('疲労度を5から6'),'Actual applied fatigue delta explained');
    const zero=await submit('特に希望はありません。');
    equal(zero.body.analysis.status,'no_change','Zero analysis is distinct');
    equal(zero.body.recommendations,baseline.body.recommendations,'Zero interpretation retains baseline ranking/scores');
    for(const text of ['解析失敗の合成テスト。','不正な出力の合成テスト。']){
      const failure=await submit(text);
      equal(failure.body.analysis.status,'fallback','Failed/invalid analyzer falls back');
      equal(failure.body.recommendations,baseline.body.recommendations,'Fallback retains baseline scores');
      const message=await browser.evaluate('document.querySelector("#analysis-summary").textContent');
      check(message.includes('利用できなかった')&&!message.includes('調整して'),'Fallback does not claim applied influence');
    }
    await require('./browser_site_helpers.cjs').clickSignout(browser);await browser.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");
    await require('./browser_auth_helpers.cjs').registerProfile(browser,{green_pref:.5,water_pref:.5,open_pref:.75,max_accept_min:60,transport_mode:'public_transport'});
    const stored=await browser.evaluate("HealingPathAuth.request('/api/profile').then(p=>JSON.stringify(p))");
    const registeredBaseline=await submit('');
    equal(registeredBaseline.body.analysis.baseline_profile,{green_pref:.5,water_pref:.5,open_pref:.75},'Phase 4.2 registered mapping preserved');
    const registered=await submit(combined.text);
    equal(registered.body.analysis.effective_profile,{green_pref:.5,water_pref:.75,open_pref:.75},'Text merges with saved registered baseline');
    const repeated=(await submit(combined.text)).body;const {experience_id:previousId,...previousResult}=registered.body;const {experience_id:nextId,...nextResult}=repeated;equal(nextResult,previousResult,'Repeated requests do not accumulate adjustments');check(previousId!==nextId,'Fresh text submission has its own experience');
    equal(await browser.evaluate("HealingPathAuth.request('/api/profile').then(p=>JSON.stringify(p))"),stored,'Effective values do not overwrite profile');
    for(const width of [1440,390,320]){
      await browser.call('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width<768});
      const result=await submit(combined.text);
      check(await browser.evaluate('document.documentElement.scrollWidth<=innerWidth'),'Text-assisted results have no horizontal overflow');
      await browser.call('Page.captureScreenshot',{captureBeyondViewport:true}).then(shot=>fs.writeFileSync(path.join(output,width+'-results.png'),Buffer.from(shot.data,'base64')));
      await browser.click('.detail-button');await browser.wait("!document.querySelector('.detail-screen').hidden");
      equal(await browser.evaluate('document.querySelector("#detail-spot-name").textContent'),result.body.recommendations[0].spot_name,'Real CTA opens correct detail');
      const explanation=await browser.evaluate('document.querySelector("#detail-explanation").textContent');
      check(explanation.includes(result.body.user_need_vector[1].toFixed(2))&&explanation.includes(result.body.recommendations[0].spot_vector[1].toFixed(2)),'Detail rationale uses actual need vector and spot annotation');
      check((await browser.evaluate('document.querySelector("#detail-analysis-summary").textContent')).includes('水辺の希望を0.50から0.75'),'Detail explains actual profile delta');
      check(await browser.evaluate('document.documentElement.scrollWidth<=innerWidth'),'Text-assisted detail has no horizontal overflow');
      await browser.call('Page.captureScreenshot',{captureBeyondViewport:true}).then(shot=>fs.writeFileSync(path.join(output,width+'-detail.png'),Buffer.from(shot.data,'base64')));
    }
    await browser.click('#detail-access-cta');await browser.wait("!document.querySelector('.screen:nth-child(4)').hidden");
    await browser.wait("!document.getElementById('activity-panel').hidden");
    await browser.click('#journey-reflection');await browser.wait("!document.querySelector('.screen:nth-child(5)').hidden");
    await browser.click('.screen:nth-child(5) .primary-btn');await browser.wait("!document.querySelector('.screen:nth-child(1)').hidden");
    equal(await browser.evaluate('document.querySelector("#emotion-text").value'),'','New experience clears raw text');
    check(await browser.evaluate('currentAnalysis===null&&currentUserNeedVector.length===0&&document.querySelector("#analysis-summary").hidden&&document.querySelector("#detail-analysis-summary").hidden'),'New experience clears transient analysis');
    const count=posts.length;
    await browser.evaluate('document.querySelector("#emotion-text").value="あ".repeat(1001)');await require('./browser_site_helpers.cjs').selectResearchReference(browser);await browser.click('#recommendation-button');
    await browser.wait("!!document.querySelector('#recommendation-error').textContent");
    check((await browser.evaluate('document.querySelector("#recommendation-error").textContent')).includes('1000'),'Overlength text has usable field error');
    equal(posts.length,count,'Overlength text not submitted');
    await browser.evaluate('document.querySelector("#emotion-text").value="遅延解析の合成テスト。"');
    await require('./browser_site_helpers.cjs').selectResearchReference(browser);await browser.click('#recommendation-button');
    await require('./browser_site_helpers.cjs').reflectionShortcut(browser);
    await browser.click('.screen:nth-child(5) .primary-btn');
    await browser.wait("!document.querySelector('#recommendation-button').disabled");
    check(await browser.evaluate('cur===0&&currentAnalysis===null&&document.querySelector("#analysis-summary").hidden'),'Late response cannot restore analysis after a new experience starts');
    check(!routingError,'Offline test transport completed without leaking calls to production');
    equal(errors,[],'No production JS exceptions or console error logging');
    console.log('Phase 4.3B production text flow: PASS ('+checks+' checks)');
    console.log('Synthetic request: '+JSON.stringify(registered.request));
    console.log('Synthetic analysis metadata: '+JSON.stringify(registered.body.analysis));
    console.log('Screenshots: '+output);
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
