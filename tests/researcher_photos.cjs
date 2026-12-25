const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),crypto=require('node:crypto');
const photos=require('../researcher-photos.js'),{validImage}=require('../spot-gallery.js');
const hashes={kappa_bridge:'34a4d0e52da70286e0bcdf04e3fb7c3c88be047898216371628399a344b25452',kamikochi_swing:'fe827dde25de578fa0d9ec5a8b420aa8f48413530db9589231dda5fa2979b610',mountain_sunset:'c65a3aa6f9f681c81b5eb501a087058d2123e8fcc115b223792201c37332cc03'};
test('three authorized homepage delivery images, bridge is primary; no EXIF/XMP chunks',()=>{
 assert(photos.hero.src.endsWith('kappa_bridge.webp'));assert.equal(Object.keys(photos).length,3);
 for(const image of Object.values(photos)){
  assert(validImage(image));assert(image.src.startsWith('assets/researcher_photos/public/'));
  const bytes=fs.readFileSync(image.src);assert.equal(bytes.toString('ascii',8,12),'WEBP');
  for(let o=12;o+8<=bytes.length;){const kind=bytes.toString('ascii',o,o+4);assert(!['EXIF','XMP '].includes(kind));const n=bytes.readUInt32LE(o+4);o+=8+n+(n%2);}
 }
});
test('available private originals remain byte-identical; never required in clean public checkout',()=>{
 for(const [name,hash]of Object.entries(hashes)){const file='assets/spots/resercher_photos/originals/'+name+'.jpg';if(fs.existsSync(file))assert.equal(crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'),hash);}
});
