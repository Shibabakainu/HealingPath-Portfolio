// Real responsive navigation targets; no direct renderer/state/provider calls.
async function openMenuIfNeeded(browser){
 if(await browser.evaluate('getComputedStyle(document.getElementById("site-menu-toggle")).display!=="none"&&document.getElementById("site-menu-toggle").getAttribute("aria-expanded")!=="true"'))await browser.click('#site-menu-toggle');
}
async function clickNavigation(browser,key){await openMenuIfNeeded(browser);await browser.click('[data-nav="'+key+'"]');}
async function clickSignout(browser){
 if(await browser.evaluate('document.querySelector(".logout-btn").getClientRects().length>0'))await browser.click('.logout-btn');
 else{await openMenuIfNeeded(browser);await browser.click('.mobile-signout');}
}
async function reflectionShortcut(browser){
 // The existing 1–5 keyboard navigation remains, without decorative phone dots.
 await browser.click('#mechanism-overview summary');
 await browser.call('Input.dispatchKeyEvent',{type:'keyDown',key:'5',code:'Digit5',windowsVirtualKeyCode:53});
 await browser.call('Input.dispatchKeyEvent',{type:'keyUp',key:'5',code:'Digit5',windowsVirtualKeyCode:53});
}
async function selectResearchReference(browser){
 // Legacy policy fixtures must opt in explicitly; public entry now asks for a station.
 await browser.wait('typeof authReady!=="undefined"&&authReady&&document.getElementById("departure-origin").options.length>2');
 await browser.evaluate(`document.getElementById('destination-region').value='kobe';document.getElementById('destination-region').dispatchEvent(new Event('change',{bubbles:true}));document.getElementById('departure-origin').value='legacy_reference';document.getElementById('departure-origin').dispatchEvent(new Event('change',{bubbles:true}));`);
}
module.exports={clickNavigation,clickSignout,reflectionShortcut,selectResearchReference};
