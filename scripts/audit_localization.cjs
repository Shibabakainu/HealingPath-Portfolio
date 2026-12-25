// Source inventory only. Never reads browser input, credentials or runtime data.
const fs=require('node:fs'),path=require('node:path');
const i18n=require('../localization.js'),cjk=/[\u3040-\u9fff]/;
const pages=['index.html','login.html','register.html','HealingPath_Prototype.html'];
const modules=['maps-ui.js','navigation-state.js','site-ui.js','origin-ui.js','auth-client.js','auth-pages.js','profile-state.js','experience-state.js','feedback.js','personalization-ui.js','explanation.js','activity.js','journey.js','homepage.js','spot-gallery.js','engagement-ui.js','engagement-guidance.js'];
modules.push('directions.js');
modules.push('access-map.js');
function literals(source){
 const values=[];let i=0;
 while(i<source.length){
  if(source.slice(i,i+2)==='//'){i=source.indexOf('\n',i);if(i<0)break;continue;}
  if(source.slice(i,i+2)==='/*'){const end=source.indexOf('*/',i+2);i=end<0?source.length:end+2;continue;}
  const quote=source[i++];if(quote!=="'"&&quote!=='"')continue;
  let value='';while(i<source.length){const c=source[i++];if(c==='\\'){value+=source[i++]||'';continue;}if(c===quote)break;value+=c;}values.push(value);
 }return values;
}
function audit(){
 const sources=Object.values(i18n.catalog).map(pair=>pair[0]),missing=[],counts={static:0,dynamic:0,spots:0};
 function check(value,file,full){
  value=value.trim();if(!value||!cjk.test(value))return;
  counts[full?'static':'dynamic']++;
  if(full?cjk.test(i18n.translateText(value,'en')):!sources.some(s=>s.includes(value)))missing.push({file,value});
 }
 for(const file of pages){
  const html=fs.readFileSync(path.resolve(__dirname,'..',file),'utf8');
  for(const m of html.matchAll(/<script>([\s\S]*?)<\/script>/g))for(const v of literals(m[1]))check(v,file,false);
  const markup=html.replace(/<!--[^]*?-->/g,'').replace(/<script[^>]*>[^]*?<\/script>/g,'').replace(/<div[^>]*data-i18n-ignore[^>]*>[^]*?<\/div>/g,'');
  for(const v of markup.split(/<[^>]*>/))check(v,file,true);
  for(const m of markup.matchAll(/(?:aria-label|title|placeholder|alt)="([^"]*)"/g))check(m[1],file,true);
 }
 for(const file of modules)for(const value of literals(fs.readFileSync(path.resolve(__dirname,'..',file),'utf8')))check(value,file,false);
 const spots=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../data/spots.json'),'utf8'));
 for(const spot of spots){
  const display=i18n.spots[spot.spot_id];if(!display){missing.push({file:'spot-display.js',value:spot.spot_id});continue;}
  for(const [key,field]of [['name','spot_name'],['description','description'],['area','area']])if(display.ja[key]!==spot[field]||!display.en[key]||cjk.test(display.en[key]))missing.push({file:'spot-display.js',value:spot.spot_id+'.'+key});
  counts.spots++;
 }
 for(const file of ['data/journey_metadata.json','data/activity_metadata.json']){
  const records=JSON.parse(fs.readFileSync(path.resolve(__dirname,'..',file),'utf8'));
  const walk=v=>{if(typeof v==='string'&&cjk.test(v)&&cjk.test(i18n.translateText(v,'en')))missing.push({file,value:v});else if(v&&typeof v==='object')Object.values(v).forEach(walk);};walk(records);
 }
 return {counts,keys:Object.keys(i18n.catalog).length,missing};
}
module.exports={audit,literals};
if(require.main===module){const result=audit();console.log(JSON.stringify(result,null,2));if(result.missing.length)process.exitCode=1;}
