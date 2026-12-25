const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),crypto=require('node:crypto');
const {spots,hero}=require('../spot-images.js'),gallery=require('../spot-gallery.js');
test('manifest covers exactly canonical IDs; licensed destination galleries, no invented photographs',()=>{
 const ids=JSON.parse(fs.readFileSync('data/spots.json','utf8')).map(s=>s.spot_id).sort();assert.deepEqual(Object.keys(spots).sort(),ids);
 assert.equal(hero,null);let total=0;
 for(const [id,entry]of Object.entries(spots)){
  assert(['forest','water','open'].includes(entry.theme));assert(Array.isArray(entry.images));
  for(const image of entry.images){assert(gallery.validImage(image),id);assert(fs.statSync(image.src).size>0);assert(image.alt_ja&&image.alt_en);assert(!/[\u3040-\u9fff]/.test(image.alt_en));total++;}
 }
 assert(total>=50);
});
test('local paths and complete rights metadata required; arbitrary URLs/traversal rejected',()=>{
 const base=spots['sorakuen-garden'].images[0];
 for(const src of ['https://example.invalid/a.jpg','//example.invalid/a.jpg','assets/spots/../private.jpg','assets/spots/%2e%2e.jpg','assets/spots/a.jpg?token=x','assets/.hidden/a.jpg','runtime/a.jpg','assets/spots/a.svg'])assert(!gallery.validImage({...base,src}),src);
 for(const key of ['alt_ja','alt_en','author','source','license','licenseUrl','usage_rights_note'])assert(!gallery.validImage({...base,[key]:''}),key);
 assert(!gallery.validImage({...base,source:'javascript:alert(1)'}));assert(!gallery.validImage({...base,licenseUrl:'http://example.invalid'}));
 assert(gallery.validImage({...base,src:'assets/home/hero.webp'}));
 assert(gallery.validImage({...base,rights_type:'researcher-original',source:'Researcher original; permission reviewed',licenseUrl:null}));
 assert(!gallery.validImage({...base,rights_type:'unknown'}));
});
test('zero/one/many image projection is presentation-only and preserves primary ordering',()=>{
 const id='sorakuen-garden',entry=spots[id],original=entry.images;
 const data=fs.readFileSync('data/spots.json'),before=crypto.createHash('sha256').update(data).digest('hex');
 try{
  assert.deepEqual(gallery.imagesFor('unknown'),[]);
  assert(gallery.imagesFor(id).length>=1);
  entry.images=[original[0],{...original[0]}, {...original[0]}];assert.equal(gallery.imagesFor(id).length,3);assert.strictEqual(gallery.imagesFor(id)[0],original[0]);
  entry.images.push({...original[0],src:'https://unapproved.invalid/a.jpg'});assert.equal(gallery.imagesFor(id).length,3);
 }finally{entry.images=original;}
 assert.equal(crypto.createHash('sha256').update(fs.readFileSync('data/spots.json')).digest('hex'),before);
});

test('reviewed hero ordering favors representative seasonal nature and retains licensed source hashes',()=>{
 const expansion=require('../spot-images.js').expansion;
 assert.equal(spots['kobe-forest-botanical-garden'].images[0].src,'assets/spots/kobe-forest-botanical-garden-gallery-2.jpg');
 assert.equal(spots['shukugawa-riverside-greenway'].images[0].title,'Shukugawa Park in spring.jpg');
 assert.equal(expansion['tokyo-mount-takao'].images[0].title,'Red maple leaves @ Momijidai @ Mount Takao (11094534005).jpg');
 // The original WebP entries retain pre-conversion source download hashes.
 for(const e of Object.values({...spots,...expansion}))for(const i of e.images)if(i.download_sha256&&i.src.endsWith('.jpg'))assert.equal(crypto.createHash('sha256').update(fs.readFileSync(i.src)).digest('hex'),i.download_sha256);
});
