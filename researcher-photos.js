// Researcher-supplied originals, authorized for this prototype. Homepage imagery only.
(function(root){
 const common={author:'HealingPath researcher',rights_type:'researcher-original',source:'Researcher-supplied original photograph',license:'Used with permission',licenseUrl:null,usage_rights_note:'Supplied by the researcher for homepage illustration in this prototype. Delivery copy resized and metadata stripped; original retained privately. No destination or safety claim.'};
 const photos={
  hero:{...common,src:'assets/researcher_photos/public/kappa_bridge.webp',alt_ja:'木々の間から見える川と橋、山々の風景（研究者撮影・ホームページのイメージ写真）',alt_en:'River, bridge and mountains framed by trees (researcher photograph, homepage imagery)'},
  rest:{...common,src:'assets/researcher_photos/public/kamikochi_swing.webp',alt_ja:'山々を望む木製のブランコ（研究者撮影・ホームページのイメージ写真）',alt_en:'A wooden swing overlooking mountains (researcher photograph, homepage imagery)'},
  possibilities:{...common,src:'assets/researcher_photos/public/mountain_sunset.webp',alt_ja:'山の稜線と雲の向こうに広がる夕空（研究者撮影・ホームページのイメージ写真）',alt_en:'Sunset over mountain ridges and clouds (researcher photograph, homepage imagery)'}
 };
 root.HealingPathResearcherPhotos=photos;if(typeof module!=='undefined'&&module.exports)module.exports=photos;
})(typeof window!=='undefined'?window:globalThis);
