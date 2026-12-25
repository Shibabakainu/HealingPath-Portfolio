/* Public presentation only: no auth/profile fetch and no automatic redirect. */
(function(){
 'use strict';
 document.getElementById('home-demo').addEventListener('click',function(){
  HealingPathAuth.setDemo(true);location.assign('HealingPath_Prototype.html');
 });
 const photos=window.HealingPathResearcherPhotos;
 const photo=HealingPathGallery.createHero(photos?.hero);
 if(photo){document.getElementById('home-photo').appendChild(photo);document.getElementById('home-art-note').hidden=true;}
 for(const [slot,key]of [['home-rest-photo','rest'],['home-future-photo','possibilities']]){
  const image=HealingPathGallery.createHero(photos?.[key]);if(image)document.getElementById(slot)?.appendChild(image);
 }
})();
