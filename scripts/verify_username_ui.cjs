// Actual registration/login UI, isolated backend/DB; no live providers or invitations.
const assert=require('node:assert/strict'),crypto=require('node:crypto'),fs=require('node:fs');
const {openBrowser}=require('./browser_cdp.cjs');
let checks=0;const check=(v,s)=>{assert(v,s);checks++;};
(async()=>{const b=await openBrowser('C:/Program Files/Google/Chrome/Application/chrome.exe');
 const transport=await require('./browser_loopback.cjs').loopback(b);await b.call('Network.setBlockedURLs',{urls:['https://*']});
 await b.call('Page.addScriptToEvaluateOnNewDocument',{source:'window.HEALINGPATH_API_BASE_URL="http://127.0.0.1:8001"'});
 const run=s=>b.evaluate(s),username='Demo_'+crypto.randomBytes(6).toString('hex'),password='synthetic test passphrase';
 async function open(page){await b.call('Page.navigate',{url:'http://127.0.0.1:5500/'+page});await b.wait('document.readyState==="complete"');}
 async function fill(name){await run(`(()=>{const f=document.getElementById('registerForm');f.elements.participant_username.value=${JSON.stringify(name)};f.elements.password.value=${JSON.stringify(password)};f.elements.passwordConfirmation.value=${JSON.stringify(password)};f.elements.green_pref.value='high';f.elements.water_pref.value='medium';f.elements.open_pref.value='low';f.elements.travel_time.value='60';f.elements.transport_mode.value='public_transport';f.elements.consent.checked=true})()`);}
 try{
  await open('register.html');await run('HealingPathI18n.setLocale("en")');
  check(await run('!document.getElementById("invitation_token")&&document.querySelector("label[for=participant_username]").textContent==="Username"'),'username registration, no invitation field');
  check(await run('!/[\\u3040-\\u9fff]/.test(document.getElementById("username-help").textContent)'),'English username guidance');
  await fill('bad name');await b.click('#registerForm button');check(await run('!document.getElementById("registerForm").checkValidity()&&document.getElementById("registration-success").hidden'),'invalid username stays on form');
  await fill(username);await b.click('#registerForm button');await b.wait('!document.getElementById("registration-success").hidden');check(await run('document.getElementById("participant-created").textContent')===username.toLowerCase(),'chosen username normalized');
  check(await run('!document.getElementById("password").value&&!document.getElementById("passwordConfirmation").value'),'password fields cleared');
  await b.click('#id-acknowledged');await b.click('#registration-continue');await b.wait('typeof authReady!=="undefined"&&authReady&&HealingPathNavigation.isReady()');
  check(await run('!HealingPathAuth.demo()&&document.getElementById("participant-label").textContent')===username.toLowerCase(),'registered app uses chosen identity');
  const profile=await run('HealingPathAuth.request("/api/profile")'),learning=await run('HealingPathAuth.request("/api/personalization")');
  check(profile.green_pref===.75&&profile.water_pref===.5&&profile.open_pref===.25,'chosen profile belongs to new account');check(!!learning,'personalization available to username account');
  await open('register.html');await fill(username.toUpperCase());await b.click('#registerForm button');await b.wait('document.getElementById("registerError").textContent.length>0');
  check(await run('document.getElementById("registration-success").hidden'),'duplicate username rejected through UI');
  await run('HealingPathAuth.write("/api/auth/logout")');await open('login.html');
  await run(`document.getElementById('participant_username').value=${JSON.stringify(username.toUpperCase())};document.getElementById('password').value=${JSON.stringify(password)}`);await b.click('#loginForm button');await b.wait('typeof authReady!=="undefined"&&authReady&&HealingPathNavigation.isReady()');
  check(await run('document.getElementById("participant-label").textContent')===username.toLowerCase(),'case-insensitive username login');
  check(JSON.stringify(await run('HealingPathAuth.request("/api/profile")'))===JSON.stringify(profile),'profile retained after login');
  check(JSON.stringify(await run('HealingPathAuth.request("/api/personalization")'))===JSON.stringify(learning),'personalization retained after login');
  await open('register.html');await run('HealingPathI18n.setLocale("en")');await b.call('Emulation.setDeviceMetricsOverride',{width:390,height:950,mobile:true,deviceScaleFactor:1});check(await run('document.documentElement.scrollWidth<=innerWidth'),'registration mobile layout');
  fs.mkdirSync('build/username-auth',{recursive:true});const shot=await b.call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});fs.writeFileSync('build/username-auth/register-mobile.png',Buffer.from(shot.data,'base64'));
  transport();console.log('Username UI PASS ('+checks+' checks; isolated accounts, no invitation or live providers)');
 }finally{await b.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
