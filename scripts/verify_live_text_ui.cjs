// Explicit, synthetic-only LIVE production verification: exactly one text-assisted request.
// Start the real configured backend on 8000 and frontend on 5500.
// node scripts/verify_live_text_ui.cjs --live
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto');
const {openBrowser}=require('./browser_cdp.cjs');
const root=path.resolve(__dirname,'..'),frontend='http://127.0.0.1:5500',api='http://127.0.0.1:8000';
if(!process.argv.includes('--live')){console.error('Pass --live to deliberately permit one synthetic provider call.');process.exit(2);}
const sample=JSON.parse(fs.readFileSync(path.join(root,'tests/fixtures/text_interpretation_ja.json'),'utf8')).find(r=>r.id==='combined');
let count=0;
const report={status:'RUNNING',checks:[],errors:[],synthetic_case:sample.id,requests:[]};
const check=(v,label)=>{assert.ok(v,label);count++;report.checks.push(label);};
const equal=(v,w,label)=>{assert.deepEqual(v,w,label);count++;report.checks.push(label);};
(async()=>{
  check((await fetch(api+'/api/health')).ok,'Real backend is healthy');
  equal((await fetch(api+'/api/test-text-analyzer')).status,404,'Fake backend identity route is absent');
  const source=await (await fetch(frontend+'/HealingPath_Prototype.html')).text();
  const hash=s=>crypto.createHash('sha256').update(s).digest('hex');
  equal(hash(source),hash(fs.readFileSync(path.join(root,'HealingPath_Prototype.html'))),'Served production HTML matches repository');
  check(!/OPENAI_API_KEY|Bearer\s|api\.openai\.com/.test(source),'Frontend has no provider credentials or direct provider endpoint');
  const browser=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
  const screenshotDir=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-live-ui-'));
  let responseId;
  browser.listen(event=>{
    const p=event.params||{};
    if(event.method==='Runtime.exceptionThrown'||(event.method==='Runtime.consoleAPICalled'&&p.type==='error'))report.errors.push(event.method);
    if(event.method==='Network.requestWillBeSent'){
      if(/api\.openai\.com/.test(p.request.url))report.errors.push('Unexpected browser provider request');
      if(Object.keys(p.request.headers||{}).some(k=>/authorization|api[-_]?key/i.test(k)))report.errors.push('Unexpected browser credential header');
      if(p.request.method==='POST'&&p.request.url.endsWith('/api/recommendations'))report.requests.push(JSON.parse(p.request.postData));
    }
    if(event.method==='Network.responseReceived'&&p.response.url.endsWith('/api/recommendations')){
      check(p.response.status===200,'Real recommendation POST succeeds');responseId=p.requestId;
    }
  });
  async function submit(){
    responseId=null;
    await browser.click('#recommendation-button');
    await browser.wait("!document.querySelector('.results-screen').hidden&&!document.querySelector('#recommendation-button').disabled",20000);
    check(responseId,'Actual API response captured');
    const raw=await browser.call('Network.getResponseBody',{requestId:responseId});
    return JSON.parse(raw.base64Encoded?Buffer.from(raw.body,'base64').toString():raw.body);
  }
  async function screenshot(name){
    await browser.evaluate('window.scrollTo(0,0)');
    const shot=await browser.call('Page.captureScreenshot',{captureBeyondViewport:true});
    const target=path.join(screenshotDir,name+'.png');
    fs.writeFileSync(target,Buffer.from(shot.data,'base64'));return target;
  }
  try{
    await browser.call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
    await browser.call('Page.navigate',{url:frontend+'/HealingPath_Prototype.html'});
    await browser.wait("!!document.querySelector('#loginForm')");
    await browser.click('.auth-link a');await browser.wait("!!document.querySelector('#registerForm')");
    await browser.evaluate(`(()=>{const f=document.querySelector('#registerForm');f.elements.displayName.value='Synthetic live check';f.elements.email.value='live-check@example.test';f.elements.password.value='synthetic-only';f.elements.green_pref.value='medium';f.elements.water_pref.value='medium';f.elements.open_pref.value='high';f.elements.travel_time.value='60';f.elements.transport_mode.value='public_transport';})()`);
    await browser.click('#registerForm button');await browser.wait("!!document.querySelector('#recommendation-button')");
    const baselineStorage=await browser.evaluate('JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)])');
    await browser.evaluate('document.querySelector("#fatigue-slider").value=5;document.querySelector("#fatigue-slider").dispatchEvent(new Event("input",{bubbles:true}))');
    const blank=await submit();
    equal(blank.analysis.status,'not_requested','Blank text does not invoke analyzer');
    equal([blank.analysis.provider,blank.analysis.model],[null,null],'Blank analysis has no provider/model attribution');
    await require('./browser_site_helpers.cjs').clickNavigation(browser,'discover');await browser.wait("!document.querySelector('.screen:nth-child(1)').hidden");
    await browser.evaluate('document.querySelector("#emotion-text").value='+JSON.stringify(sample.text));
    const started=Date.now();
    const body=await submit();report.live_elapsed_ms=Date.now()-started;
    report.request=report.requests.at(-1);
    equal(report.request.state,{stress_level:7,cognitive_fatigue:5,social_need:0},'Known explicit state reaches API');
    equal(report.request.profile,{green_pref:.5,water_pref:.5,open_pref:.75},'Registered Phase 4.2 baseline reaches API');
    equal(report.request.emotion_text,sample.text,'Real textarea sends the synthetic text');
    equal(Object.keys(report.request).sort(),['emotion_text','max_accept_min','profile','state'],'No account identifiers sent');
    equal([body.analysis.provider,body.analysis.model],['openai','gpt-6-luna'],'Real configured OpenAI analyzer selected');
    equal(body.analysis.steps,sample.expected,'Live six-field interpretation matches the previously evaluated case');
    equal(body.analysis.status,'applied','Live text influence is applied');
    equal(body.analysis.effective_state,{stress_level:7,cognitive_fatigue:6,social_need:-1},'Actual state merge follows approved one-unit policy');
    equal(body.analysis.effective_profile,{green_pref:.5,water_pref:.75,open_pref:.75},'Actual preference merge follows approved quarter-step policy');
    equal(await browser.evaluate('document.querySelector("#fatigue-slider").value'),'5','Explicit slider display remains unchanged');
    equal(await browser.evaluate('JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)])'),baselineStorage,'Text analysis does not modify browser storage');
    check(!JSON.stringify(body).includes(sample.text),'API response does not echo raw text');
    check(!/"(?:api_key|password|email|displayName)"\s*:/.test(JSON.stringify(body)),'API response has no account or provider credentials');
    report.response=body;
    equal(await browser.evaluate('[...document.querySelectorAll(".recommendation-card")].map(c=>c.dataset.spotId)'),body.recommendations.slice(0,6).map(r=>r.spot_id),'Production Top 6 follows real engine result order');
    report.summary_text=await browser.evaluate('document.querySelector("#analysis-summary").textContent');
    check(report.summary_text.includes('疲労度を5から6')&&report.summary_text.includes('水辺の希望を0.50から0.75'),'Rendered summary describes actual effective deltas');
    check(await browser.evaluate('document.documentElement.scrollWidth<=innerWidth'),'Desktop live results fit viewport');
    report.desktop_results_screenshot=await screenshot('desktop-results');
    await browser.click('.detail-button');await browser.wait("!document.querySelector('.detail-screen').hidden");
    equal(await browser.evaluate('document.querySelector("#detail-spot-name").textContent'),body.recommendations[0].spot_name,'Detail matches selected live recommendation');
    equal(await browser.evaluate('[...document.querySelectorAll("#detail-scores progress")].map(p=>p.value)'),[body.recommendations[0].match_score,body.recommendations[0].feasibility,body.recommendations[0].final_score],'Detail shows actual match/feasibility/final scores');
    report.detail_explanation=await browser.evaluate('document.querySelector("#detail-explanation").textContent');
    check(report.detail_explanation.includes(body.user_need_vector[1].toFixed(2))&&report.detail_explanation.includes(body.recommendations[0].spot_vector[1].toFixed(2)),'Detail rationale is tied to actual need/spot vectors');
    await browser.call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
    check(await browser.evaluate('document.documentElement.scrollWidth<=innerWidth'),'Mobile live detail fits viewport');
    await browser.wait("(()=>{const i=document.querySelector('#detail-image img');return !i||(i.complete&&i.naturalWidth>0);})()");
    report.mobile_detail_screenshot=await screenshot('mobile-detail');
    await browser.click('.detail-activities .primary-btn');await browser.wait("!document.querySelector('.screen:nth-child(4)').hidden");
    await browser.click('.screen:nth-child(4) .primary-btn');await browser.wait("!document.querySelector('.screen:nth-child(5)').hidden");
    await browser.click('.screen:nth-child(5) .primary-btn');await browser.wait("!document.querySelector('.screen:nth-child(1)').hidden");
    equal(await browser.evaluate('document.querySelector("#emotion-text").value'),'','New experience clears synthetic raw text');
    check(await browser.evaluate('currentAnalysis===null&&currentUserNeedVector.length===0&&document.querySelector("#analysis-summary").hidden'),'New experience clears analysis UI state');
    equal(report.requests.length,2,'Only one blank and one live text request were issued');
    equal(report.errors,[],'No browser errors, key headers, or direct provider traffic');
    report.status='PASS';report.check_count=count;
    console.log('LIVE production text flow: PASS ('+count+' checks; one synthetic provider call)');
  }catch(error){
    report.status='FAIL';
    report.failure=error instanceof assert.AssertionError?error.message.split('\n')[0]:'Live verification request or browser operation failed';
    throw error;
  }finally{
    report.verified_at_utc=new Date().toISOString();
    fs.writeFileSync(path.join(root,'docs/phase_4_3c_live_browser.json'),JSON.stringify(report,null,2)+'\n');
    await browser.close();
  }
})().catch(()=>{console.error('LIVE production verification failed; inspect the synthetic-only report and backend configuration.');process.exitCode=1;});
