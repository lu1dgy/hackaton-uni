// node pack.mjs /path/to/AlgaDoc.html — portable atlas with five offline sites.
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const dir=fileURLToPath(new URL('.',import.meta.url));
const output=path.resolve(process.argv[2] || path.join(dir,'../AlgaDoc.html'));
process.chdir(dir);
const read=file=>fs.readFileSync(file,'utf8');
const encode=file=>fs.readFileSync(file).toString('base64');
const data={};
function walk(folder){
 for(const item of fs.readdirSync(folder,{withFileTypes:true})){
   const file=folder+'/'+item.name;
   if(item.isDirectory()) walk(file);
   else if(file.endsWith('.jpg')) data[file]='data:image/jpeg;base64,'+encode(file);
   else if(file.endsWith('.png')) data[file]='data:image/png;base64,'+encode(file);
   else if(file.endsWith('.bin')) data[file]=encode(file);
 }
}
walk('assets');
const css=read('fonts/latin.css').replace(/url\((.*?\.woff2)\)/g,(_,file)=>'url(data:font/woff2;base64,'+encode('fonts/'+file)+')');
const license=fs.readdirSync('fonts').filter(n=>n.endsWith('OFL.txt')).map(n=>read('fonts/'+n)).join('\n');
const html=read('index.html').replace('<link rel="stylesheet" href="fonts/latin.css">',()=>'<style>'+css+'</style>\n<!--'+license+'-->')
 .replace(/<link rel="stylesheet" href="([\w-]+\.css)">/g,(_,file)=>'<style>'+read(file)+'</style>')
 .replace('</main>',()=>'</main>\n<script>window.bundle='+JSON.stringify(data)+';window.atlasFiles='+
   JSON.stringify(Object.fromEntries(['assets/lakes.json','assets/world.json','shorelines.json','assets/depths.json','assets/kinneret-depth.json','assets/bathymetry/index.json','assets/observations.json','assets/AlgaDoc-taxa.json','assets/AlgaDoc-occurrences.json','assets/AlgaDoc-outlook.json','assets/AlgaDoc-weather-history.json','assets/AlgaDoc-satellite-history.json','assets/scenes/index.json'].map(file=>[file,JSON.parse(read(file))]))).replaceAll('<','\\u003c')+';</script>')
 .replace(/<script src="([\w-]+\.js)"><\/script>/g,(_,file)=>'<script>'+read(file)+'</script>');
fs.writeFileSync(output,html);console.log(output,Math.round(html.length/1024)+' KiB');
