const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {spots,expansion,hero}=require('../spot-images.js'),gallery=require('../spot-gallery.js');
const catalog=JSON.parse(fs.readFileSync('data/spot_expansion_catalog.json','utf8'));
test('staged image namespace exactly matches twelve bilingual records without activating originals',()=>{
 assert.equal(Object.keys(spots).length,18);assert.equal(hero,null);
 assert.deepEqual(Object.keys(expansion),catalog.spots.map(s=>s.spot_id));
 for(const spot of catalog.spots){
  assert(!spots[spot.spot_id]);const images=gallery.imagesFor(spot.spot_id);assert(images.length>=1);
  const image=images.find(i=>i.src==='assets/spots/'+spot.spot_id+'-01.webp');assert(image,'original provenance retained');
  for(const key of ['title','author','source','original_url','download_url','license','licenseUrl','alt_ja','alt_en','usage_rights_note','modification_ja','modification_en','required_attribution'])assert(image[key],spot.spot_id+'/'+key);
  assert.match(image.source,/^https:\/\/commons.wikimedia.org\/wiki\/File:/);
  assert.match(image.original_url,/^https:\/\/upload.wikimedia.org\/wikipedia\/commons\//);
  assert.match(image.license,/^CC BY(?:-SA)? (2\.0|2\.5|3\.0|4\.0)$/);
  const version=image.license.split(' ').at(-1),kind=image.license.includes('-SA')?'by-sa':'by';
  assert.equal(image.licenseUrl.replace(/\/$/,''),'https://creativecommons.org/licenses/'+kind+'/'+version);
  assert.match(image.download_sha256,/^[0-9a-f]{64}$/);assert.match(image.commons_original_sha1,/^[0-9a-f]{40}$/);
  assert(image.required_attribution.includes(image.author)&&image.required_attribution.includes(image.license));
  assert.match(image.modification_en,/WebP/);assert(!/[\u3040-\u9fff]/.test(image.alt_en));
  assert.match(image.alt_ja,/[\u3040-\u9fff]/);
 }
});
test('all twelve are real WebP files with no source EXIF/XMP; zero/one/many gallery support survives',()=>{
 for(const entry of Object.values(expansion))for(const image of entry.images){
  const bytes=fs.readFileSync(image.src);if(image.src.endsWith('.jpg')){assert.equal(bytes[0],255);assert.equal(bytes[1],216);assert(gallery.validImage(image));continue;}assert.equal(bytes.toString('ascii',0,4),'RIFF');assert.equal(bytes.toString('ascii',8,12),'WEBP');
  assert(bytes.length>10000&&bytes.length<750000);
  for(let offset=12;offset+8<=bytes.length;){const type=bytes.toString('ascii',offset,offset+4),size=bytes.readUInt32LE(offset+4);assert(!['EXIF','XMP '].includes(type));offset+=8+size+(size%2);assert(offset<=bytes.length);}
 }
 const id=Object.keys(expansion)[0],entry=expansion[id],original=entry.images;
 try{entry.images=[];assert.equal(gallery.imagesFor(id).length,0);entry.images=[original[0],{...original[0]}];assert.equal(gallery.imagesFor(id).length,2);assert.strictEqual(gallery.imagesFor(id)[0],original[0]);}finally{entry.images=original;}
});
