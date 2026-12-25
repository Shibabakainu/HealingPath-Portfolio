// Tests the REAL app at top level. Never opens the fixture or calls renderers.
// Start python -m scripts.serve_frontend and uvicorn healingpath.api:app first.
// node scripts/verify_demo_ui.cjs [output-directory] [chromium-executable]
// Installed Chromium + built-in Node modules; no new dependencies.
const {openBrowser}=require('./browser_cdp.cjs');
const fs=require('node:fs'), os=require('node:os'), path=require('node:path'), crypto=require('node:crypto');
const output=path.resolve(process.argv[2]||fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-ui-')));
const executable=process.argv[3]||'C:/Program Files/Google/Chrome/Application/chrome.exe';
const frontend=(process.env.HEALINGPATH_FRONTEND_URL||'http://127.0.0.1:5500').replace(/\/$/,'');
const production=frontend+'/HealingPath_Prototype.html';
fs.mkdirSync(output,{recursive:true});

// Measurements only: never inject styles, cards or rendering/navigation calls.
function measureResults(){
  const grid=document.querySelector('#recommendations-container'),s=getComputedStyle(grid),rect=e=>e.getBoundingClientRect().toJSON();
  return {url:location.href,width:innerWidth,height:innerHeight,shell:rect(document.querySelector('.app-shell')),
    grid:{...rect(grid),display:s.display,columns:s.gridTemplateColumns.split(' ').length,gap:parseFloat(s.columnGap)},
    scrollWidth:document.documentElement.scrollWidth,overflow:getComputedStyle(document.querySelector('.results-screen')).overflowY,
    wrapperOverflow:getComputedStyle(document.querySelector('.screen-wrap')).overflowY,visibleScreens:document.querySelectorAll('.screen.is-active:not([hidden])').length,
    cards:[...grid.children].map(c=>{
      const media=c.querySelector('.spot-media'),img=c.querySelector('img'),s=getComputedStyle(c);
      return {id:c.dataset.spotId,classes:c.className,rect:rect(c),scrollWidth:c.scrollWidth,clientWidth:c.clientWidth,
        background:s.backgroundColor,border:parseFloat(s.borderTopWidth),radius:parseFloat(s.borderTopLeftRadius),
        padding:parseFloat(getComputedStyle(c.querySelector('.recommendation-card-content')).paddingTop),
        rank:c.querySelector('.rank-badge').textContent,title:c.querySelector('.spot-title').textContent,area:c.querySelector('.spot-area').textContent,
        description:c.querySelector('.spot-description').textContent,facts:c.querySelector('.spot-facts').textContent,
        explanation:c.querySelector('.recommendation-explanation').textContent,button:!!c.querySelector('.detail-button'),
        scores:[...c.querySelectorAll('progress')].map(p=>p.value),labels:[...c.querySelectorAll('.score-label strong')].map(e=>e.textContent),
        media:rect(media),placeholderVisible:!media.querySelector('.image-placeholder-label').hidden,
        photo:img?{rect:rect(img),loaded:img.complete,naturalWidth:img.naturalWidth,hidden:img.hidden,objectFit:getComputedStyle(img).objectFit,loading:img.loading}:null};
    })};
}
function measureDetail(){
  const layout=document.querySelector('.detail-layout'),hero=document.querySelector('.detail-hero'),image=hero.querySelector('img'),rect=e=>e.getBoundingClientRect().toJSON();
  return {width:innerWidth,scrollWidth:document.documentElement.scrollWidth,display:getComputedStyle(layout).display,
    columns:getComputedStyle(layout).gridTemplateColumns.split(' ').length,image:rect(hero),media:rect(hero.querySelector('.spot-media')),
    info:rect(document.querySelector('.detail-info')),title:document.querySelector('#detail-spot-name').textContent,area:document.querySelector('#detail-area').textContent,
    rank:document.querySelector('#detail-rank').textContent,rankInsideInfo:!!document.querySelector('.detail-info #detail-rank'),
    scores:[...document.querySelectorAll('#detail-scores progress')].map(p=>p.value),
    vector:[...document.querySelectorAll('#detail-vector strong')].map(e=>e.textContent),
    facts:document.querySelector('#detail-facts').textContent,explanation:document.querySelector('#detail-explanation').textContent,
    photo:image?{loaded:image.complete,naturalWidth:image.naturalWidth,hidden:image.hidden,rect:rect(image),objectFit:getComputedStyle(image).objectFit}:null,
    placeholderVisible:!hero.querySelector('.image-placeholder-label').hidden,overflow:getComputedStyle(document.querySelector('.detail-screen')).overflowY};
}
async function scenario(name,width,height){
  const browser=await openBrowser(executable),report={status:'RUNNING',entrypoint:production,viewport:{width,height},checks:[],errors:[],responses:[]};
  await browser.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(process.env.HEALINGPATH_TEST_BACKEND_URL||'http://127.0.0.1:8001')});
  let apiResponse,apiRequest;
  const assert=(v,label)=>{if(!v)throw new Error(label);report.checks.push(label);};
  const equalScores=(scores,r)=>scores.length===3&&scores.every((v,i)=>Math.abs(v-[r.match_score,r.feasibility,r.final_score][i])<1e-12);
  const measure=fn=>browser.evaluate('('+fn.toString()+')()');
  browser.listen(e=>{
    const p=e.params||{};
    if(e.method==='Runtime.exceptionThrown')report.errors.push(p.exceptionDetails);
    if(e.method==='Runtime.consoleAPICalled'&&p.type==='error')report.errors.push(p.args);
    if(e.method==='Log.entryAdded'&&p.entry.level==='error'&&!(p.entry.url&&p.entry.url.endsWith('/api/auth/me')&&p.entry.text.includes('401')))report.errors.push(p.entry);
    if(e.method==='Network.loadingFailed')report.errors.push(p);
    if(e.method==='Network.requestWillBeSent'&&p.request.url.endsWith('/api/recommendations')&&p.request.method==='POST')apiRequest=p.request;
    if(e.method==='Network.responseReceived'){
      const r=p.response;report.responses.push({url:r.url,status:r.status,fromDiskCache:r.fromDiskCache,fromServiceWorker:r.fromServiceWorker});
      if(r.url.endsWith('/api/recommendations')&&r.status===200&&p.type==='Fetch')apiResponse=p.requestId;
      if(r.status>=400&&!(r.status===401&&r.url.endsWith('/api/auth/me')))report.errors.push({url:r.url,status:r.status});
    }
  });
  async function screenshot(suffix){
    await browser.evaluate('window.scrollTo(0,0)');
    for(const full of [false,true]){
      const shot=await browser.call('Page.captureScreenshot',{captureBeyondViewport:full});
      fs.writeFileSync(path.join(output,name+'-'+suffix+(full?'-full':'')+'.png'),Buffer.from(shot.data,'base64'));
    }
  }
  try{
    await browser.call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<768});
    await browser.call('Page.navigate',{url:production});
    await browser.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");
    assert((await browser.evaluate('location.pathname')).endsWith('/login.html'),'App entrypoint redirects to real login');
    await browser.click('#demo-entry');
    await browser.wait("typeof authReady!=='undefined'&&authReady&&!!document.querySelector('#recommendation-button')");
    assert(await browser.evaluate('location.href')===production,'Login form returns to the real app');
    await require('./browser_site_helpers.cjs').selectResearchReference(browser);await browser.click('#recommendation-button');
    await browser.wait("document.querySelectorAll('.recommendation-card').length===6&&!document.querySelector('.results-screen').hidden");
    assert(apiRequest&&apiResponse,'Screen 1 issued a real successful API POST');
    report.request=JSON.parse(apiRequest.postData);
    const body=await browser.call('Network.getResponseBody',{requestId:apiResponse});
    const results=JSON.parse(body.base64Encoded?Buffer.from(body.body,'base64').toString():body.body).recommendations.slice(0,6);
    assert(results.length===6,'Real API supplied six results');
    // Native scrolling/loading: NO forcing eager or unhiding images.
    for(let i=0;i<6;i++){
      await browser.evaluate('document.querySelectorAll(".recommendation-card")['+i+'].scrollIntoView({block:"center"})');
      await browser.wait('(()=>{const i=document.querySelectorAll(".recommendation-card")['+i+'].querySelector("img");return !i||(i.complete&&i.naturalWidth>0&&!i.hidden);})()');
    }
    await browser.evaluate('window.scrollTo(0,0)');
    const m=report.results=await measure(measureResults),columns=width>=1200?3:width>=768?2:1;
    assert(m.url===production,'Results are top-level production, not a fixture');
    assert(m.visibleScreens===1&&m.cards.length===6,'Exactly six distinct cards on the only visible screen');
    assert(m.grid.display==='grid'&&m.grid.columns===columns,'Computed grid has '+columns+' column(s)');
    assert(m.grid.gap>=16,'Nonzero computed card gap');
    assert(m.scrollWidth<=m.width,'No Screen 2 horizontal document overflow');
    assert(m.overflow==='visible'&&m.wrapperOverflow==='visible','Normal page scrolling, not an inner viewport');
    assert(width<768||m.shell.width>650,'Wide desktop/tablet shell');
    m.cards.forEach((c,i)=>{
      const r=results[i],label='Card '+r.rank;
      assert(c.id===r.spot_id&&c.rank.startsWith('#'+r.rank),label+' preserves API rank/order');
      assert(c.background==='rgb(255, 255, 255)'&&c.border>=1&&c.radius>=12&&c.padding>=16,label+' has its own white padded rounded surface');
      assert(c.title===r.spot_name&&c.area===r.area&&c.description===r.description&&c.explanation&&c.button,label+' contains complete information and CTA');
      assert(c.facts.includes(r.travel_time_min+'分')&&c.facts.includes(r.difficulty+'/10'),label+' preserves travel/difficulty');
      assert(equalScores(c.scores,r)&&c.labels.every((v,j)=>v===Math.round([r.match_score,r.feasibility,r.final_score][j]*100)+'%'),label+' displays original API scores');
      assert(Math.abs(c.media.width/c.media.height-16/9)<.02&&c.media.width<=c.rect.width&&c.media.height<=250,label+' has a bounded contained 16:9 image area');
      assert(c.scrollWidth<=c.clientWidth,label+' has no horizontal overflow');
      assert(!c.photo||(c.photo.loaded&&c.photo.naturalWidth>0&&!c.photo.hidden&&c.photo.objectFit==='cover'&&c.photo.rect.width<=c.media.width+.1),label+' real photo loads naturally and fits its card');
      assert(c.photo||c.placeholderVisible,label+' has visible photo or fallback');
    });
    assert(m.cards.every(c=>Math.abs(c.media.height-m.cards[0].media.height)<1),'Same image geometry for all six, including #1 and fallback');
    if(columns>1){
      assert(m.cards[1].rect.left>m.cards[0].rect.right&&Math.abs(m.cards[1].rect.top-m.cards[0].rect.top)<1,'Cards visually occupy multiple columns');
      assert(m.cards.slice(0,columns).every(c=>Math.abs(c.rect.height-m.cards[0].rect.height)<1),'Consistent card height within a grid row');
    }
    await screenshot('results');report.details=[];
    for(let i=0;i<6;i++){
      await browser.click('.recommendation-card:nth-child('+(i+1)+') .detail-button');
      await browser.wait("!document.querySelector('.detail-screen').hidden");
      await browser.wait('(()=>{const i=document.querySelector("#detail-image img");return !i||(i.complete&&i.naturalWidth>0&&!i.hidden);})()');
      const d=await measure(measureDetail),r=results[i];report.details.push(d);
      assert(d.title===r.spot_name&&d.area===r.area&&d.rank.startsWith('#'+r.rank),'Actual CTA '+r.rank+' opens matching detail');
      assert(d.rankInsideInfo&&d.explanation&&equalScores(d.scores,r)&&d.vector.every((v,j)=>v===r.spot_vector[j].toFixed(2)),'Detail '+r.rank+' groups rank/explanation and preserves scores/annotations');
      assert(d.facts.includes(r.travel_time_min+'分')&&d.facts.includes(r.difficulty+'/10'),'Detail '+r.rank+' preserves travel/difficulty');
      assert(d.display==='grid'&&d.columns===(width>=900?2:1),'Detail '+r.rank+' has correct computed columns');
      if(width>=900){
        assert(d.info.left>d.image.right&&Math.abs(d.info.top-d.image.top)<1,'Detail '+r.rank+' image-left/info-right');
        assert(d.media.height<=440&&d.image.width<=m.shell.width*.55,'Detail '+r.rank+' desktop image bounded by the product gallery target');
      }else assert(d.info.top>=d.image.bottom&&d.media.height<=250,'Detail '+r.rank+' stacks bounded image then info');
      assert(d.scrollWidth<=d.width&&d.overflow==='visible','Detail '+r.rank+' no horizontal overflow/inner scrolling');
      if(i===0)await screenshot('detail');
      if(!d.photo){assert(d.placeholderVisible,'Real no-photo detail uses visible same-size fallback');await screenshot('fallback');}
      await browser.click('.back-link');await browser.wait("!document.querySelector('.results-screen').hidden");
    }
    await browser.click('.recommendation-card:nth-child(6) .detail-button');
    await browser.click('#detail-access-cta');await browser.wait("!document.querySelector('.screen:nth-child(4)').hidden");
    await browser.wait("!document.querySelector('#journey-official').hidden");
    await browser.wait("!document.querySelector('#activity-panel').hidden");
    assert(await browser.evaluate("!document.querySelector('.step-item')&&!!document.querySelector('#journey-locate')"),'Screen 4 presents Journey instead of generic activities');
    await browser.click('#journey-reflection');await browser.wait("!document.querySelector('.screen:nth-child(5)').hidden");
    assert(await browser.evaluate("document.querySelector('#reflection-spot-name').textContent.includes("+JSON.stringify(results[5].spot_name)+")"),'Screen 5 retains selected destination');
    await browser.call('Page.reload',{ignoreCache:false});
    await browser.wait("typeof authReady!=='undefined'&&authReady&&!!document.querySelector('#recommendation-button')&&!document.querySelector('#recommendation-button').disabled");
    await require('./browser_site_helpers.cjs').selectResearchReference(browser);await browser.click('#recommendation-button');await browser.wait("document.querySelectorAll('.recommendation-card').length===6&&!document.querySelector('.results-screen').hidden");
    assert((await measure(measureResults)).grid.columns===columns,'Normal warm-cache reload retains grid');
    const stylesheet=await browser.evaluate('document.querySelector("link[rel=stylesheet]").href');
    assert(report.responses.some(r=>r.url===stylesheet&&r.status===200),'Versioned production CSS actually loaded');
    assert(report.errors.length===0,'No console/JS/network/resource errors from initial navigation');
    report.status='PASS';console.log(name+': PASS ('+report.checks.length+' checks; '+columns+' result columns)');
  }catch(error){report.status='FAIL';report.failure=error.message;throw error;}
  finally{fs.writeFileSync(path.join(output,name+'.json'),JSON.stringify(report,null,2)+'\n');await browser.close();}
}
async function verifySources(){
  const sources={};
  const cssQuery=fs.readFileSync(path.resolve(__dirname,'..','HealingPath_Prototype.html'),'utf8').match(/href="styles\.css(\?[^\"]+)"/)[1];
  for(const [file,query] of [['HealingPath_Prototype.html',''],['styles.css',cssQuery],['spot-images.js','?v=20261009-runtime2']]){
    const url=frontend+'/'+file+query,response=await fetch(url);
    if(!response.ok)throw new Error('Resource unavailable: '+url);
    const served=crypto.createHash('sha256').update(Buffer.from(await response.arrayBuffer())).digest('hex');
    const local=crypto.createHash('sha256').update(fs.readFileSync(path.resolve(__dirname,'..',file))).digest('hex');
    if(served!==local)throw new Error('Server serves different '+file+' from this workspace');
    sources[file]={url,servedHash:served,localHash:local,headers:Object.fromEntries(response.headers)};
  }
  fs.writeFileSync(path.join(output,'served-sources.json'),JSON.stringify(sources,null,2)+'\n');
}
async function edgeCases(){
  // Exercise a real photo decode failure through the network, not an injected
  // figure or a direct call to createSpotImage. Main screenshots remain clean.
  const browser=await openBrowser(executable),report={checks:[],entrypoint:production};
  await browser.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(process.env.HEALINGPATH_TEST_BACKEND_URL||'http://127.0.0.1:8001')});
  const assert=(value,label)=>{if(!value)throw new Error(label);report.checks.push(label);};
  try{
    await browser.call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
    let interceptionError;
    browser.listen(event=>{
      if(event.method==='Fetch.requestPaused')browser.call('Fetch.fulfillRequest',{
        requestId:event.params.requestId,responseCode:200,
        responseHeaders:[{name:'Content-Type',value:'image/jpeg'}],
        body:Buffer.from('invalid photo bytes').toString('base64')
      }).catch(error=>interceptionError=error);
    });
    await browser.call('Fetch.enable',{patterns:[{urlPattern:'*/assets/spots/sorakuen-garden.jpg',resourceType:'Image'}]});
    await browser.call('Page.navigate',{url:production});
    await browser.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");
    await browser.click('#demo-entry');await browser.wait("typeof authReady!=='undefined'&&authReady&&!!document.querySelector('#recommendation-button')");
    await require('./browser_site_helpers.cjs').selectResearchReference(browser);await browser.click('#recommendation-button');await browser.wait("document.querySelectorAll('.recommendation-card').length===6");
    await browser.wait("(()=>{const i=document.querySelector('.recommendation-card img');return i&&i.hidden&&!i.hasAttribute('src');})()");
    report.failedPhoto=await browser.evaluate('('+measureResults.toString()+')()');
    const first=report.failedPhoto.cards[0];
    assert(first.photo.hidden&&first.placeholderVisible,'Actual failed card photo displays the existing fallback');
    assert(Math.abs(first.media.height-report.failedPhoto.cards[1].media.height)<1,'Photo failure does not change card media geometry');
    await browser.click('.detail-button');
    await browser.wait("(()=>{const i=document.querySelector('#detail-image img');return i&&i.hidden&&!i.hasAttribute('src');})()");
    report.failedDetail=await browser.evaluate('('+measureDetail.toString()+')()');
    assert(report.failedDetail.placeholderVisible&&report.failedDetail.media.height<=440&&report.failedDetail.columns===2,'Actual failed detail photo retains bounded two-column product layout');
    assert(!interceptionError,'Photo failure interception completed');
    await browser.call('Fetch.disable');
    // Local-file mode cannot use this API's existing CORS policy. Check that
    // its real login flow now leads to a helpful message, not a silent fetch.
    const fileURL=require('node:url').pathToFileURL(path.resolve(__dirname,'..','HealingPath_Prototype.html')).href;
    await browser.call('Page.navigate',{url:fileURL});
    await browser.wait("document.readyState==='complete'&&!!document.querySelector('#loginForm')");
    await browser.click('#demo-entry');await browser.wait("typeof authReady!=='undefined'&&authReady&&!!document.querySelector('#recommendation-button')");
    await require('./browser_site_helpers.cjs').selectResearchReference(browser);await browser.click('#recommendation-button');
    report.fileMode=await browser.evaluate("({url:location.href,message:document.querySelector('#recommendation-error').textContent})");
    assert(report.fileMode.message.includes('http://127.0.0.1:5500/HealingPath_Prototype.html'),'Real file:// mode explains the supported HTTP entrypoint');
    report.status='PASS';console.log('edge-cases: PASS ('+report.checks.length+' checks)');
  }catch(error){report.status='FAIL';report.failure=error.message;throw error;}
  finally{fs.writeFileSync(path.join(output,'edge-cases.json'),JSON.stringify(report,null,2)+'\n');await browser.close();}
}
(async()=>{
  await verifySources();
  for(const v of [['desktop',1440,900],['tablet',900,1000],['mobile',390,844],['narrow',320,844]])await scenario(...v);
  await edgeCases();
  console.log('REAL app screenshots/reports: '+output);
})().catch(error=>{console.error(error);process.exitCode=1;});
