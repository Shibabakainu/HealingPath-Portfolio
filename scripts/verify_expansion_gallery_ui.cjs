// Real production gallery, twelve actual delivery files. Staged records are
// mounted only by this test; no fabricated recommendation/selection is sent.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {openBrowser}=require('./browser_cdp.cjs');
const records=JSON.parse(fs.readFileSync('data/spot_expansion_catalog.json','utf8')).spots;
const front='http://127.0.0.1:5500',api='http://127.0.0.1:8001';let checks=0;
const check=(v,label)=>{assert(v,label);checks++;};
(async()=>{
 check((await(await fetch(api+'/api/test-auth')).json()).backend==='isolated-auth','isolated offline API');
 const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 const output=fs.mkdtempSync(path.join(os.tmpdir(),'HealingPath-expansion-gallery-'));
 let external=0,errors=0;
 b.listen(e=>{if(e.method==='Runtime.exceptionThrown')errors++;if(e.method==='Network.requestWillBeSent'&&/^https?:/.test(e.params.request.url)&&!e.params.request.url.startsWith(front)&&!e.params.request.url.startsWith(api))external++;});
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL='+JSON.stringify(api)});
 const run=s=>b.evaluate(s);
 try{
  await b.call('Page.navigate',{url:front+'/'});await b.wait('document.readyState==="complete"&&!!document.getElementById("home-demo")');await b.click('#home-demo');await b.wait('typeof authReady!=="undefined"&&authReady');
  await b.click('#recommendation-button');await b.wait('cur===1&&!document.getElementById("recommendation-button").disabled');
  const before=await run('JSON.stringify([currentRecommendations,recommendationContext])');
  check(await run('currentRecommendations.length===6&&currentRecommendations.every(r=>!EXPANSION_SPOT_IMAGES[r.spot_id])'),'staged IDs absent from real Top 6');
  await run('window.expansionFixture=document.createElement("section");expansionFixture.style.cssText="position:relative;width:min(100%,640px);margin:0 auto;background:white";document.body.prepend(expansionFixture)');
  for(const spot of records){
   await run('expansionFixture.replaceChildren(HealingPathGallery.create({spot_id:'+JSON.stringify(spot.spot_id)+',rank:1},true))');
   await b.wait('expansionFixture.querySelector("img")?.naturalWidth>0&&!!expansionFixture.querySelector(".image-changes")');
   const dimensions=await run('(()=>{const i=expansionFixture.querySelector("img");return [i.naturalWidth,i.naturalHeight]})()');
   check(dimensions.every(v=>v>100&&v<=1280)&&Math.max(...dimensions)===1280,'actual WebP decoding and dimensions '+spot.spot_id);
   for(const locale of ['ja','en']){
    await run('HealingPathI18n.setLocale('+JSON.stringify(locale)+')');
    const actual=await run('(()=>{const r=HealingPathGallery.imagesFor('+JSON.stringify(spot.spot_id)+')[0],f=expansionFixture;return {alt:f.querySelector("img").alt,expected:r["alt_'+locale+'"],credit:f.querySelector(".image-credit").textContent,author:r.author,title:r.title,license:r.license,source:f.querySelector(".image-credit a").href,sourceExpected:r.source,changes:f.querySelector(".image-changes").textContent,changesExpected:r["modification_'+locale+'"]}})()');
    check(actual.alt===actual.expected,'bilingual photo alt '+spot.spot_id+'/'+locale);
    check(actual.credit.includes(actual.author)&&actual.credit.includes(actual.title)&&actual.credit.includes(actual.license),'visible full attribution '+spot.spot_id+'/'+locale);
    check(decodeURI(actual.source)===decodeURI(actual.sourceExpected),'individual file-page link '+spot.spot_id+'/'+locale);
    check(actual.changes.includes(actual.changesExpected),'visible bilingual modification credit '+spot.spot_id+'/'+locale);
    for(const width of [320,1440]){
     await b.call('Emulation.setDeviceMetricsOverride',{width,height:1000,mobile:width<768,deviceScaleFactor:1});
     check(await run('document.documentElement.scrollWidth<=innerWidth'),'no overflow '+spot.spot_id+'/'+locale+'/'+width);
    }
   }
   await run('expansionFixture.scrollIntoView()');
   const shot=await b.call('Page.captureScreenshot');fs.writeFileSync(path.join(output,spot.spot_id+'.png'),Buffer.from(shot.data,'base64'));
  }
  // Exercise the same staged namespace with zero/multiple images; use only an
  // existing licensed file, not an invented claim of additional photo coverage.
  const id=records[0].spot_id;
  await run('window.stagedEntry=EXPANSION_SPOT_IMAGES['+JSON.stringify(id)+'];window.savedImages=stagedEntry.images;stagedEntry.images=[];expansionFixture.replaceChildren(HealingPathGallery.create({spot_id:'+JSON.stringify(id)+',rank:1},true))');
  check(await run('!expansionFixture.querySelector("img")&&!expansionFixture.querySelector(".image-placeholder-label").hidden'),'staged zero-image fallback');
  await run('stagedEntry.images=[savedImages[0],{...savedImages[0]}];expansionFixture.replaceChildren(HealingPathGallery.create({spot_id:'+JSON.stringify(id)+',rank:1},true))');
  await b.wait('expansionFixture.querySelector("img")?.naturalWidth>0');await b.click('.gallery-next');
  await b.wait('expansionFixture.querySelector(".gallery-count").textContent.includes("2 / 2")');
  check(await run('expansionFixture.querySelectorAll("button").length===2'),'multiple-image controls');
  await run('stagedEntry.images=savedImages;expansionFixture.remove()');
  check(await run('JSON.stringify([currentRecommendations,recommendationContext])')===before,'gallery never mutates canonical recommendation');
  check(await run('Object.keys(localStorage).length===0&&Object.keys(sessionStorage).every(k=>["healingPathMode","healingPathLocale"].includes(k))'),'no sensitive storage');
  for(const name of ['data/spot_expansion_catalog.json','build/prepare_49b.py','assets/spots/resercher_photos/originals/kappa_bridge.jpg'])check((await fetch(front+'/'+name)).status===404,'private path denied '+name);
  check(external===0&&errors===0,'no external provider/resources or JavaScript exceptions');
  console.log('Expansion production gallery: PASS ('+checks+' checks). Screenshots: '+output);
 }finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
