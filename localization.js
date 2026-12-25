/* Presentation adapter for the existing renderers. No API, state or value writes. */
(function(root){
 'use strict';
 const messages=root.HealingPathMessages||(typeof require==='function'?require('./localization-messages.js'):{});
 const display=root.HealingPathSpotDisplay||(typeof require==='function'?require('./spot-display.js'):{messages:{},spots:{}});
 const catalog={...messages,...display.messages},storageKey='healingPathLocale';
 const validLocale=value=>value==='en'?'en':'ja';
 let locale='ja';try{locale=validLocale(root.sessionStorage.getItem(storageKey));}catch{}
 const exact=new Map(),templates=[];
 const escape=s=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
 for(const [key,pair]of Object.entries(catalog)){
  const [ja,en]=pair;if(!ja||!en)throw new Error('Incomplete translation: '+key);
  const fields=[...ja.matchAll(/\{(\w+)\}/g)].map(m=>m[1]);
  if(!fields.length){if(!exact.has(ja))exact.set(ja,en);continue;}
  let pattern='',last=0;
  for(const m of ja.matchAll(/\{(\w+)\}/g)){pattern+=escape(ja.slice(last,m.index))+'(.+?)';last=m.index+m[0].length;}
  pattern+=escape(ja.slice(last));
  templates.push({key,en,fields,pattern:new RegExp('^'+pattern+'$'),weight:ja.replace(/\{\w+\}/g,'').length});
 }
 templates.sort((a,b)=>b.weight-a.weight);
 const fragments=new RegExp([...exact.keys()].sort((a,b)=>b.length-a.length).map(escape).join('|'),'g');
 const prefixes=[...exact.keys()].filter(s=>s.length>=8).sort((a,b)=>b.length-a.length);
 const numeric=new Set(['n','match','feasibility','score','limit','time','difficulty','distance','penalty','base','adjustment','effective','before','after','need','value']);
 const dimensions=new Set(['緑','水辺','樹木密度','木々の多さ','緑の多さ','静けさ','開放感']);
 function english(source,depth=0){
  if(depth>24||!source)return source;
  if(source.trim()!==source){const p=source.match(/^(\s*)([\s\S]*?)(\s*)$/);return p[1]+english(p[2],depth+1)+p[3];}
  if(exact.has(source))return exact.get(source);
  for(const rule of templates){
   const match=source.match(rule.pattern);if(!match)continue;
   const params=Object.fromEntries(rule.fields.map((k,i)=>[k,match[i+1]]));
   if(rule.fields.some(k=>numeric.has(k)&&!/^[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?$/i.test(params[k])))continue;
   if(rule.fields.some(k=>(k==='dimension'||k==='spot_dimension')&&!dimensions.has(params[k])))continue;
   if(params.kind&&!['今回の必要度','場所の特徴'].includes(params.kind))continue;
   return rule.en.replace(/\{(\w+)\}/g,(_,k)=>k==='changes'?params[k].split('、').map(v=>english(v,depth+1)).join(', '):english(params[k],depth+1));
  }
  for(const prefix of prefixes)if(source.startsWith(prefix))return exact.get(prefix)+' '+english(source.slice(prefix.length),depth+1);
  // Existing renderers concatenate complete messages/reason sentences. Resolve
  // those catalogued pieces without touching the underlying canonical objects.
  return source.replace(fragments,part=>exact.get(part)).replace(/、/g,', ');
 }
 function translateText(source,language=locale){
  if(language!=='en'||typeof source!=='string')return source;
  const parts=source.match(/^(\s*)([\s\S]*?)(\s*)$/);
  return parts[1]+english(parts[2])+parts[3];
 }
 function t(key,params={}){
  const pair=catalog[key];if(!pair)throw new Error('Unknown translation key: '+key);
  return pair[locale==='en'?1:0].replace(/\{(\w+)\}/g,(_,k)=>{
   if(!(k in params))throw new Error('Missing translation parameter: '+key+'.'+k);return String(params[k]);
  });
 }
 const texts=new WeakMap(),attributes=new WeakMap(),validation=new WeakMap();
 const excluded='script,style,textarea,[data-i18n-ignore],[data-i18n-external]';
 const attrNames=['aria-label','title','placeholder','alt'];let observer=null;
 function renderText(node){
  if(!node.parentElement||node.parentElement.closest(excluded))return;
  let record=texts.get(node);
  if(!record||node.data!==record.rendered)record={source:node.data,rendered:null};
  const value=translateText(record.source);if(node.data!==value)node.data=value;
  record.rendered=value;texts.set(node,record);
 }
 function renderAttributes(element){
  if(element.closest('script,style,[data-i18n-ignore]')||element.parentElement?.closest('[data-i18n-external]'))return;
  let records=attributes.get(element)||{};
  for(const name of attrNames){
   if(!element.hasAttribute(name)){delete records[name];continue;}
   const value=element.getAttribute(name);let record=records[name];
   if(!record||value!==record.rendered)record={source:value};
   const translated=translateText(record.source);if(value!==translated)element.setAttribute(name,translated);
   record.rendered=translated;records[name]=record;
  }
  attributes.set(element,records);
 }
 function validationMessage(input){
  if(validation.has(input))input.setCustomValidity('');
  const v=input.validity;let key=null,params={};
  if(v.valueMissing)key='validation.required';
  else if(v.rangeUnderflow){key='validation.min';params.n=input.min;}
  else if(v.rangeOverflow){key='validation.max';params.n=input.max;}
  else if(v.tooShort){key='validation.short';params.n=input.minLength;}
  else if(v.tooLong){key='validation.long';params.n=input.maxLength;}
  else if(!v.valid&&!v.customError)key='validation.value';
  if(key){input.setCustomValidity(t(key,params));validation.set(input,true);}else validation.delete(input);
 }
 function observe(){observer?.observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:attrNames});}
 function render(){
  if(!root.document)return;observer?.disconnect();
  const walker=document.createTreeWalker(document.documentElement,NodeFilter.SHOW_TEXT);let node;
  while((node=walker.nextNode()))renderText(node);
  document.querySelectorAll('[aria-label],[title],[placeholder],[alt]').forEach(renderAttributes);
  document.documentElement.lang=locale;document.documentElement.dir='ltr';
  document.querySelectorAll('[data-locale-selector]').forEach(s=>{s.value=locale;});
  document.querySelectorAll('input,select,textarea').forEach(input=>{if(validation.has(input))validationMessage(input);});
  observe();
 }
 function setLocale(value){
  locale=validLocale(value);try{root.sessionStorage.setItem(storageKey,locale);}catch{}
  render();root.dispatchEvent?.(new root.CustomEvent('healingpath:localechange',{detail:{locale}}));return locale;
 }
 function untranslated(){
  if(!root.document)return [];
  const found=[],walker=document.createTreeWalker(document.documentElement,NodeFilter.SHOW_TEXT);let n;
  while((n=walker.nextNode()))if(n.parentElement&&!n.parentElement.closest(excluded)&&/[\u3040-\u9fff]/.test(n.data))found.push(n.data.trim());
  document.querySelectorAll('[aria-label],[title],[placeholder],[alt]').forEach(e=>{if(!e.closest('script,style,[data-i18n-ignore]')&&!e.parentElement?.closest('[data-i18n-external]'))for(const a of attrNames){const v=e.getAttribute(a);if(v&&/[\u3040-\u9fff]/.test(v))found.push(v);}});
  return [...new Set(found)].filter(Boolean);
 }
 const api={t,translateText,setLocale,render,untranslated,getLocale:()=>locale,catalog,spots:display.spots};
 root.HealingPathI18n=api;if(typeof module!=='undefined'&&module.exports)module.exports=api;
 if(root.document){
  document.documentElement.lang=locale;
  function start(){
   document.querySelectorAll('[data-locale-selector]').forEach(s=>s.addEventListener('change',()=>setLocale(s.value)));
   document.addEventListener('invalid',event=>{if(event.target.setCustomValidity)validationMessage(event.target);},true);
   document.addEventListener('input',event=>{if(validation.has(event.target)){event.target.setCustomValidity('');validation.delete(event.target);}},true);
   // Refresh our own message before native submit validation. This also handles
   // programmatic/autofill corrections that did not emit an input event.
   function refresh(form){form?.querySelectorAll('input,select,textarea').forEach(input=>{if(validation.has(input))validationMessage(input);});}
   document.addEventListener('click',event=>{const button=event.target.closest('button[type=submit],button:not([type]),input[type=submit]');if(button)refresh(button.form);},true);
   document.addEventListener('keydown',event=>{if(event.key==='Enter')refresh(event.target.closest('form'));},true);
   root.addEventListener('pageshow',event=>{
    if(!event.persisted)return;
    try{locale=validLocale(root.sessionStorage.getItem(storageKey));}catch{}
    render();root.dispatchEvent(new root.CustomEvent('healingpath:localechange',{detail:{locale}}));
   });
   observer=new MutationObserver(render);render();
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start,{once:true});else start();
 }
})(typeof window!=='undefined'?window:globalThis);
