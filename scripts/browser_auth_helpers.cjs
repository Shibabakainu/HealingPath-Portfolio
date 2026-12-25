// Test-only setup: real backend registration/session, synthetic account, RAM only.
async function registerProfile(browser,profile){
  const username="test-"+require("node:crypto").randomBytes(8).toString("hex");
  const result=await browser.evaluate('HealingPathAuth.write("/api/auth/register",'+JSON.stringify({participant_username:username,password:'synthetic test passphrase',consent_version:'study-test-v1',initial_profile:profile})+')');
  const destination=await browser.evaluate('HealingPathAuth.setDemo(false);authReady=false;new URL("HealingPath_Prototype.html",location.href).href');
  await browser.call('Page.navigate',{url:destination});
  await browser.wait('typeof authReady!=="undefined"&&authReady&&(!window.HealingPathNavigation||HealingPathNavigation.isReady())');return result;
}
module.exports={registerProfile};
