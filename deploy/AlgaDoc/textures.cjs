'use strict';
// Small initial mip levels let the atlas open before the high-resolution tiles arrive.
const sharp=require('sharp');
const path=require('node:path'),fs=require('node:fs/promises');
const assets=path.resolve(process.argv[2]);
(async()=>{
 let bytes=0;
 for(const [folder,width,quality]of [['',2048,88],['regional',768,83],['relief',640,86]]){
   for(const name of await fs.readdir(path.join(assets,folder))){
    if(!name.endsWith('.jpg')||(!folder&&!['earth.jpg','clouds.jpg','night.jpg'].includes(name)))continue;
    const dst=path.join(assets,folder,name.replace('.jpg','.start.webp'));
    const output=await sharp(path.join(assets,folder,name)).resize({width:name==='clouds.jpg'?1536:width,withoutEnlargement:true}).webp({quality:name==='clouds.jpg'?75:quality,effort:3}).toFile(dst);
    bytes+=output.size;
   }
 }
 console.log('First atlas textures',Math.ceil(bytes/1024),'KiB');
})().catch(e=>{console.error(e);process.exit(1)});
