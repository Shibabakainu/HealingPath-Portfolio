/* Local, reviewed presentation assets only. Never reads/writes experience state. */
(function(root){
 'use strict';
 const manifest=typeof SPOT_IMAGES!=='undefined'?SPOT_IMAGES:(typeof require==='function'?require('./spot-images.js').spots:{});
 const expansion=typeof EXPANSION_SPOT_IMAGES!=='undefined'?EXPANSION_SPOT_IMAGES:(typeof require==='function'?require('./spot-images.js').expansion:{});
 const recordFor=id=>manifest[id]||expansion?.[id];
 const secureLink=value=>typeof value==='string'&&/^https:\/\/[^\s]+$/.test(value);
 function validImage(image){
  return !!image&&(/^assets\/(?:spots|home)\/[a-z0-9-]+\.(?:jpg|jpeg|png|webp)$/.test(image.src)||/^assets\/researcher_photos\/public\/(?:kappa_bridge|kamikochi_swing|mountain_sunset)\.webp$/.test(image.src))&&
   typeof image.alt_ja==='string'&&!!image.alt_ja&&typeof image.alt_en==='string'&&!!image.alt_en&&
   ['author','license','usage_rights_note'].every(k=>typeof image[k]==='string'&&!!image[k])&&
   (image.rights_type==='researcher-original'?
    typeof image.source==='string'&&!!image.source&&(!image.licenseUrl||secureLink(image.licenseUrl)):
    image.rights_type==='licensed'&&secureLink(image.source)&&secureLink(image.licenseUrl));
 }
 function imagesFor(id){const record=recordFor(id);return record&&Array.isArray(record.images)?record.images.filter(validImage):[];}
 function node(parent,tag,cls,text){const e=document.createElement(tag);e.className=cls||'';if(text!==undefined)e.textContent=text;if(parent)parent.appendChild(e);return e;}
 function label(key,params){return root.HealingPathI18n.t(key,params);}
 const refreshers=new Set();
 if(root.addEventListener)root.addEventListener('healingpath:localechange',()=>{for(const entry of refreshers){if(!entry[0].isConnected)refreshers.delete(entry);else entry[1]();}});
 // Only connected figures are retained; old image callbacks are guarded by version.
 function figureFor(images,theme,recommendation,isHero){
  const figure=node(null,'figure','spot-figure'+(isHero?' spot-gallery':''));
  const media=node(figure,'div','spot-media theme-'+(['forest','water','open'].includes(theme)?theme:'forest')+(isHero?' hero-media':''));
  if(!isHero)node(media,'span','rank-badge','#'+recommendation.rank+(recommendation.rank===1?' おすすめ':''));
  const placeholder=node(media,'span','image-placeholder-label','写真準備中 · イメージイラスト');
  const credit=node(figure,'figcaption','image-credit','イメージイラスト（現地写真ではありません）');
  let index=0,version=0,image=null,prev,next,count;
  if(isHero&&images.length){
   const controls=node(figure,'div','gallery-controls');controls.setAttribute('role','group');
   if(images.length>1){prev=node(controls,'button','gallery-previous','←');prev.type='button';}
   count=node(controls,'span','gallery-count');count.setAttribute('role','status');count.setAttribute('aria-live','polite');count.setAttribute('aria-atomic','true');
   if(images.length>1){
   next=node(controls,'button','gallery-next','→');next.type='button';
   prev.addEventListener('click',()=>show((index-1+images.length)%images.length));
   next.addEventListener('click',()=>show((index+1)%images.length));
   controls.addEventListener('keydown',event=>{if(event.key==='ArrowLeft'||event.key==='ArrowRight'){event.preventDefault();show((index+(event.key==='ArrowRight'?1:images.length-1))%images.length);}else if(event.key==='Home'||event.key==='End'){event.preventDefault();show(event.key==='Home'?0:images.length-1);}});
   }
  }
  function refresh(){
   const record=images[index];
   if(image&&record)image.alt=record[root.HealingPathI18n.getLocale()==='en'?'alt_en':'alt_ja'];
   const changes=credit.querySelector('.image-changes');
   if(changes&&record)changes.textContent=' · '+(isHero?record[root.HealingPathI18n.getLocale()==='en'?'modification_en':'modification_ja']:label('product.photo.changes'));
   if(prev){prev.setAttribute('aria-label',label('gallery.previous'));next.setAttribute('aria-label',label('gallery.next'));}
   if(count){count.parentElement.setAttribute('aria-label',label('gallery.navigation'));count.textContent=label('gallery.count',{current:index+1,total:images.length});}
  }
  function show(value){
   index=value;figure.dataset.galleryIndex=String(index);if(isHero&&figure.isConnected)root.dispatchEvent?.(new CustomEvent('healingpath:gallerychange'));const token=++version,record=images[index];
   if(image){image.onload=image.onerror=null;image.remove();image=null;}
   placeholder.hidden=false;credit.textContent='イメージイラスト（現地写真ではありません）';
   if(!record)return;
   const current=node(media,'img','spot-photo');image=current;
   current.loading=isHero?'eager':'lazy';current.decoding='async';
   current.onload=()=>{
    if(token!==version||image!==current)return;
    current.hidden=false;placeholder.hidden=true;credit.replaceChildren();
    const source=node(credit,secureLink(record.source)?'a':'span','',(isHero&&record.title?record.title+' — ':'')+record.author+' / '+(record.rights_type==='researcher-original'?'研究者の許可により使用':record.license));
    if(record.title)source.title=record.title;
    if(secureLink(record.source)){source.href=record.source;source.target='_blank';source.rel='noopener noreferrer';}
    if(secureLink(record.licenseUrl)){credit.appendChild(document.createTextNode(' · '));const license=node(credit,'a','','ライセンス');license.href=record.licenseUrl;license.target='_blank';license.rel='noopener noreferrer';}
    if(record.modification_ja&&record.modification_en){node(credit,'span','image-changes').setAttribute('data-i18n-ignore','');refresh();}
   };
   current.onerror=()=>{if(token!==version||image!==current)return;current.hidden=true;current.removeAttribute('src');placeholder.hidden=false;credit.textContent='イメージイラスト（現地写真ではありません）';};
   refresh();current.src=record.src;
  }
  show(0);
  if(!images.length){media.hidden=true;placeholder.hidden=true;credit.textContent="No verified destination photograph available / 現地写真は未掲載";}
  if(images.length){const entry=[figure,refresh];refreshers.add(entry);for(const old of refreshers)if(old!==entry&&!old[0].isConnected)refreshers.delete(old);}
  return figure;
 }
 function create(recommendation,isHero){return figureFor(imagesFor(recommendation.spot_id),recordFor(recommendation.spot_id)?.theme,recommendation,isHero);}
 function createHero(image=typeof HOMEPAGE_IMAGE!=='undefined'?HOMEPAGE_IMAGE:null){return validImage(image)?figureFor([image],'forest',null,true):null;}
 const api={validImage,imagesFor,create,createHero};root.HealingPathGallery=api;
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
