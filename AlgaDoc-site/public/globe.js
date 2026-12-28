'use strict';
// All angles used by the projection are radians. Texture rows run north to south.
const $=id=>document.getElementById(id), rad=Math.PI/180, {sin,cos,exp,log,min,max,abs,hypot}=Math;
const clamp=(v,a=0,b=1)=>min(b,max(a,v)), lerp=(a,b,t)=>a+(b-a)*t;
const smooth=(a,b,t)=>{const x=clamp((t-a)/(b-a));return x*x*(3-2*x)};
const wrap=x=>Math.atan2(sin(x),cos(x));
const data=[
 ['kinneret','Lake Kinneret','Israel',35.59,32.82,.58,6, -216, 36,50],
 ['geneva','Lake Geneva','France · Switzerland',6.57,46.45,1.33,4,371,-66,51],
 ['garda','Lake Garda','Italy',10.69,45.66,1.12,4,61,66,61],
 ['tahoe','Lake Tahoe','United States',-120.04,39.095,.84,6,1898,0,48],
 ["baikal","Lake Baikal","Russia",108,53.5,11.8,28,449,-19,30]
].map(([id,name,country,x,y,span,amp,base,dx,dy],i)=>({id,name,country,x,y,lon:x*rad,lat:y*rad,span:span*rad*cos(y*rad),amp,base,dx,dy,i}));
// The offline terrain deck and the set of stations eligible for Explore differ.
const exploreSites=[...data];
const regionNames=['levant','alps','tahoe','baikal'];
const positions=[[36,33],[8,46],[-120.04,39.095],[108,53.5]];
const canvas=$('earth'),gl=canvas.getContext('webgl2',{alpha:false,antialias:true,depth:true,preserveDrawingBuffer:false});
const small=matchMedia('(max-width:800px) and ((max-width:559px) or (min-height:541px))'),reduced=matchMedia('(prefers-reduced-motion:reduce)');
let width,height,cx,cy,scale,dpr,spanPx,now=performance.now(),raf;
let style=2,layer=6,lon=23*rad,lat=23*rad,zoom=1,target=1,zoomLocal=1,localTarget=1,yaw=-.31,pitch=.84;
let reveal=1,showStatus=true,waterState=0,signalIn=1;
let bridge=null,homeView=null;
let vx=0,vy=0,chosen=null,phase=0,direction=0,from,after=null,hover=-1,isReady=false;
const POINTS=257, images={}, meshes={};
const vertex=`#version 300 es
out vec2 v;
void main(){
 vec2 p=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2));
 v=p;gl_Position=vec4(2.*p-1.,0.,1.);
}`;
const pixel=`#version 300 es
precision highp float;
in vec2 v;
out vec4 frag;
uniform vec2 size,center,focus,regCenter,detailCenter,detailSize;
uniform float radius,factor,fade,zoom,cloudShift,detailAmount;
uniform int style;
uniform sampler2D albedo,clouds,night,regional,detailMap;
const float pi=3.14159265359;
float hash(vec2 p){
 vec3 p3=fract(vec3(p.xyx)*vec3(.1031,.11369,.13787));
 p3+=dot(p3,p3.yzx+19.19);
 return fract((p3.x+p3.y)*p3.z);
}
vec3 bg(vec2 px, float r) {
 vec3 ink=vec3(.0196,.043,.0627);
 if(style==1){
    float sh=exp(-max(0.,r-1.)*16.)*.108*(1.-fade);
    return vec3(.949,.933,.878)-sh+(hash(px)-.5)*.018;
 }
 vec2 s=(px+vec2(focus.x*16.,focus.y*8.))*.19;
 vec2 id=floor(s);
 float amplitude=hash(id);
 float dust=(.07+.34*hash(id+5.))*exp(-88.*dot(fract(s)-.5,fract(s)-.5))*step(.985,amplitude);
 return ink+vec3(.013,.025,.025)*exp(-1.25*r*r)+dust*vec3(.79,.92,1.)*(1.-fade);
}
void main(){
 vec2 px=v*size;
 vec2 xy=(px-center)/radius;
 float r=length(xy);
 vec3 space=bg(px,r);
 if(fade>=.9999){frag=vec4(space,1);return;}
 vec3 sun=style==2?normalize(vec3(-1.,.20,-.14)):normalize(vec3(-.60,.53,.77));
 float a=clamp(.40+.60*dot(vec3(xy,0),sun),.0,1.);
 if(r>1.){
   vec3 halo=(vec3(.20,.52,.85)*exp(-(r-1.)*154.)+vec3(.046,.162,.25)*exp(-(r-1.)*32.))*a;
   frag=vec4(space+(style==1?vec3(0.):halo)*(1.-fade),1.);return;
 }
 vec3 n=vec3(xy,sqrt(max(0.,1.-r*r)));
 float cs=cos(focus.y),sn=sin(focus.y);
 vec2 ll=vec2(focus.x+atan(n.x,n.z*cs-n.y*sn),asin(clamp(n.y*cs+n.z*sn,-1.,1.)));
 vec2 uv=vec2(ll.x/(2.*pi)+.5,.5-ll.y/pi);
 vec2 du=dFdx(uv),dv=dFdy(uv);
 du.x-=round(du.x);dv.x-=round(dv.x);
 vec3 tex=textureGrad(albedo,uv,du,dv).rgb;
 float polar=smoothstep(1.417,1.567,abs(ll.y));
 tex=mix(tex,vec3(.87,.908,.925),polar*.85);
 vec2 delta=(uv-vec2(.5))*vec2(360.,-180.)-regCenter;
 delta.x=mod(delta.x+180.,360.)-180.;
 vec2 loc=delta/vec2(20.,-16.)+.5;
 float boundary=max(abs(loc.x-.5),abs(loc.y-.5));
 float tile=smoothstep(2.6,7.8,zoom)*(1.-smoothstep(.32,.499,boundary));
 if(tile>0.) tex=mix(tex,texture(regional,loc).rgb,tile);
 if(detailAmount>0.){
   // Compute latitude relative to the camera. Avoid loss of precision at high zoom.
   float east=atan(n.x,n.z*cs-n.y*sn);
   float north=asin(clamp(n.y*cs+n.z*sn,-1.,1.))-focus.y;
   if(zoom>100.){
     float side=n.z*cs-n.y*sn;
     float meridian=n.x*n.x/(length(vec2(side,n.x))+side);
     north=atan(n.y-sn*meridian,n.z+cs*meridian);
   }
   vec2 offset=detailCenter+vec2(east,north)*(180./pi);
   vec2 coord=offset/detailSize+.5;
   float border=max(abs(coord.x-.5),abs(coord.y-.5));
   tex=mix(tex,texture(detailMap,coord).rgb,detailAmount*(1.-smoothstep(.45,.5,border)));
 }
 float ocean=smoothstep(.017,.092,tex.b-tex.r)*smoothstep(.0,.04,tex.b-tex.g);
 float lum=dot(tex,vec3(.26,.65,.09));
 vec3 earth;
 if(style==1){
   vec3 land=mix(vec3(.102,.224,.158),vec3(.784,.762,.588),smoothstep(.0,.56,lum));
   land=mix(land,vec3(.988,.969,.862),smoothstep(.52,.93,lum));
   land+=.42*(tex-vec3(lum));
   vec3 sea=mix(vec3(.034,.18,.19),vec3(.53,.72,.63),clamp((tex.b-.04)*1.3,0.,1.));
   earth=mix(land,sea,ocean);
   earth=earth*(.74+.33*max(0.,dot(n,sun)))+vec3(.04,.065,.052)*pow(1.-n.z,2.);
   earth+=(hash(px)-.5)*.022;
 }else{
   vec3 sea=tex*vec3(.57,.74,.72)+vec3(.008,.080,.093);
   vec3 land=pow(tex,vec3(.87))*vec3(1.09,1.12,1.095);
   vec3 surface=mix(land,sea,ocean);
   float contrast=1.-smoothstep(1.4,6.,zoom);
   vec2 cuv=uv+vec2(cloudShift,0);
   float cover=textureGrad(clouds,cuv,du,dv).r*contrast*(1.-polar);
   float shadow=textureGrad(clouds,cuv-vec2(.00063,.0012),du,dv).r*contrast*(1.-polar);
   surface*=1.-.25*shadow;
   surface=mix(surface,vec3(.995,.988,.966),clamp(cover*1.37,0.,.96));
   float incidence=dot(n,sun);
   float day=smoothstep(-.16,.22,incidence);
   vec3 direct=surface*(.51+.66*sqrt(max(incidence,0.)));
   float glint=pow(max(0.,dot(n,normalize(sun+vec3(0.,0.,1.)))),41.);
   direct+=vec3(.39,.31,.20)*glint*ocean*(1.-cover);
   float lights=textureGrad(night,uv,du,dv).r;
   vec3 dark=vec3(.016,.043,.076)+vec3(.09,.145,.18)*lum+vec3(.91,.596,.246)*pow(lights,.64)*1.65;
   earth=mix(dark,direct,day);
   earth+=vec3(.108,.236,.36)*pow(1.-n.z,2.2)*(.22+.8*day);
   earth+=vec3(.30,.655,.91)*exp(-n.z*9.8)*(.12+.88*a);
   if(style==2)earth+=vec3(.133,.045,.005)*exp(-abs(incidence-.08)*10.);
   earth=mix(earth,surface,smoothstep(1.4,6.,zoom));
 }
 float limb=smoothstep(0.,1.25,(1.-r)*radius*factor);
 frag=vec4(mix(space,earth,limb*(1.-fade)),1.);
}`;
// Local orthographic relief. Vertex coordinates are east, south, altitude in metres.
// The last scalar distinguishes the vertical section walls from the mapped surface.
const meshVertex=`#version 300 es
precision highp float;
layout(location=0) in vec4 a;
layout(location=1) in vec2 gradient;
uniform vec2 size,center;
uniform float scale,yaw,pitch,vertical,base,lift,floorZ;
uniform sampler2D shore;
uniform int mode;
out vec2 uv;
out vec3 world;
out vec3 slope;
out float h,wall;
void main(){
 uv=a.xy; wall=a.w;h=a.z;
 float z=(a.z-base)*vertical*lift;
 if(mode==5||mode==6)z*=.31*(1.-textureLod(shore,uv,1.).r);
 if(a.w>1.5)z=floorZ*lift;
 vec2 p=uv-.5;
 vec2 xy=mat2(cos(yaw),sin(yaw),-sin(yaw),cos(yaw))*p;
 vec2 grad=mat2(cos(yaw),sin(yaw),-sin(yaw),cos(yaw))*gradient;
 slope=vec3(-grad*vertical*lift,1.);
 float yy=xy.y*cos(pitch)-z*sin(pitch);
 float depth=xy.y*sin(pitch)+z*cos(pitch);
 world=vec3(xy,z);
 float w=1.-depth*.22*lift;
 vec2 projected=center+vec2(xy.x,-yy)*scale/w;
 gl_Position=vec4((2.*projected/size-1.)*w,-depth*.7*w,w);
}`;
const meshPixel=`#version 300 es
precision highp float;
in vec2 uv;
in vec3 world;
in vec3 slope;
in float h,wall;
uniform sampler2D local,shore,bathy,earlier,later;
uniform float splitX;
uniform highp int comparisonMode,leftStatus,fiction;
uniform float depthSteps;
uniform float strength,deploy,contour,low,high,baseLevel,transfer,signalIn;
uniform int outlineOnly;
uniform highp int mode,style,baseStatus;
out vec4 frag;
float rule(float x,float width){
 float aa=max(fwidth(x),.00001);
 return (1.-smoothstep(.0,width*aa,abs(fract(x+.5)-.5)))*clamp(.43/aa,0.,1.);
}
void main(){
 vec3 n=normalize(cross(dFdx(world),dFdy(world)));
 if(n.z<0.)n=-n;
 n=normalize(mix(n,normalize(slope),.91));
 vec3 tex=texture(local,uv).rgb;
 float levelMask=1.-smoothstep(42.,105.,abs(h-baseLevel));
 float blue=smoothstep(.002,.026,tex.b-tex.r)*smoothstep(-.08,-.026,tex.b-tex.g);
 vec3 mask=texture(shore,uv).rgb;
 float water=max(mask.r,blue*levelMask);
 float l=dot(tex,vec3(.29,.61,.1));
 vec3 land=pow(tex,vec3(.81))*vec3(1.05,1.08,1.03);
 vec3 sea=vec3(.028,.16,.213)+tex*vec3(.10,.48,.54);
 if(style==1) {land=mix(vec3(.13,.25,.19),vec3(.99,.92,.70),smoothstep(.0,.65,l));sea=vec3(.075,.29,.275)+tex*.52;}
 if(style==2){land*=vec3(.95,.81,.80);sea*=vec3(.7,.74,.95);}
 float shade=dot(n,normalize(vec3(-.66,-.46,.67)));
 vec3 base=mix(land*(.58+.60*max(.0,shade)),sea,water);
 vec2 g=uv*64.;
 float lines=max(rule(g.x,.94),rule(g.y,.94));
 float edges=max(rule(g.x/4.,1.18),rule(g.y/4.,1.18));
 float diag=rule(g.x-g.y,.72);
 float iso=rule(h/contour,1.12);
 float big=rule(h/(contour*5.),1.56);
 float sweep=1.-smoothstep(deploy*1.55-.24,deploy*1.55,.64*uv.x+.36*uv.y);
 float height=clamp((h-low)/(high-low),0.,1.);
 float sun=dot(n,normalize(vec3(-.81,-.4,.37)));
 float bands=sin(h*.17)*.018+sin(h*.081)*.018;
 vec3 clay=mix(vec3(.135,.125,.147),vec3(.70,.335,.17),smoothstep(-.14,.48,sun+bands));
 clay=mix(clay,vec3(1.,.80,.53),smoothstep(.49,1.,sun+bands));
 clay*=.51+l*1.1;
 vec3 stone=mix(clay,vec3(.047,.091,.13)+.6*tex,water);
 if(mode!=0)base=mix(base,stone,1.-sweep);
 if(mode==1){
   float grid=max(max(lines*.46,diag*.22),edges*.64)*(1.-water*.86);
   base=mix(base,vec3(.91,.98,.81),grid*sweep);
   base+=vec3(.3,.28,.12)*max(0.,1.-abs((.64*uv.x+.36*uv.y)-deploy*1.55+.09)*12.)*lines;
 }else if(mode==4){
   base=stone;
 }else if(mode==2){
   vec3 relief=mix(vec3(.009,.029,.078),vec3(.35,.075,.035),smoothstep(.05,.33,height));
   relief=mix(relief,vec3(1.,.322,.036),smoothstep(.26,.65,height));
   relief=mix(relief,vec3(1.,.77,.28),smoothstep(.62,1.,height));
   relief*=.69+.42*max(.0,shade)+l*.21;
   vec3 ink=mix(vec3(.112,.635,1.),vec3(.96,.985,1.),big*.81+height*.19);
   relief+=ink*max(iso*.76,big*.91);
   relief=mix(relief,vec3(.011,.078,.124),water);
   base=mix(base,relief,sweep);
 }else if(mode==3){
   vec3 tone=mix(vec3(.047,.332,.885),vec3(.018,.928,.90),smoothstep(.0,.19,height));
   tone=mix(tone,vec3(.34,1.,.39),smoothstep(.18,.41,height));
   tone=mix(tone,vec3(1.,.764,.115),smoothstep(.37,.57,height));
   tone=mix(tone,vec3(.993,.229,.117),smoothstep(.55,.78,height));
   tone=mix(tone,vec3(1.,.61,.84),smoothstep(.76,.97,height));
   vec2 cell=uv*184.;
   float dist=length(fract(cell+.5)-.5);
   float point=1.-smoothstep(.12,.395,dist);
   float detail=1.-smoothstep(.30,.7,max(fwidth(cell.x),fwidth(cell.y)));
   float glow=.102+exp(-dist*dist*9.)*.24;
   vec3 light=tone*(mix(.44,point,detail)+glow)*(.94+.49*max(.0,shade));
   base=mix(base,light,sweep);
 }else if(mode==6){
   // A low-saturation relief keeps water observations readable at every scale.
   float lit=.12+.88*max(0.,shade);
   vec3 rock=vec3(.026,.055,.069)+vec3(.33,.34,.337)*(.14+l)*lit;
   rock+=vec3(.058,.07,.074)*(big+.32*iso);
   if(outlineOnly==1)rock=vec3(.024,.049,.066)+vec3(.016,.048,.056)*exp(-mask.g*5.);
   float shoreFade=exp(-mask.g*3.1);
   vec3 pool=mix(vec3(.014,.082,.149),vec3(.045,.28,.378),shoreFade);
   pool+=vec3(.046,.097,.126)*rule(mask.g*3.98,.98)*shoreFade;
   if(depthSteps>=0.){
     vec3 b=texture(bathy,uv).rgb;
     float band=depthSteps==0.?b.g:rule(b.r*depthSteps,1.3);
     pool+=vec3(.036,.133,.19)*b.b*((1.-b.r)*.55+band*.64);
   }
   base=mix(base,mix(rock,pool,mask.r),sweep);
 }else if(mode==5){
   vec3 b=texture(bathy,uv).rgb;
   float z=b.r;
   float isoline=depthSteps==0.?b.g:rule(z*depthSteps,1.18);
   vec3 basin=mix(vec3(.29,.91,.81),vec3(.04,.49,.76),smoothstep(0.,.48,z));
   basin=mix(basin,vec3(.017,.108,.318),smoothstep(.38,1.,z));
   basin=mix(basin,vec3(.75,1.,1.),.59*isoline);
   vec3 rock=vec3(.027,.053,.069)+vec3(.235,.242,.247)*l*max(.16,.48+shade);
   rock+=vec3(.07,.088,.087)*big;
   base=mix(base,mix(rock,basin,mask.r*b.b),sweep);
 }
 // The boundary carries the assessment for the whole lake. Interior bands
 // follow the shore and do not imply a location or concentration of algae.
 float distanceToShore=mask.g*44.;
 float aa=clamp(fwidth(uv.x)*500.+fwidth(uv.y)*500.,.52,4.);
 float line=1.-smoothstep(.25,.82+aa,distanceToShore);
 float glow=exp(-distanceToShore*.095);
 int status=comparisonMode==2&&gl_FragCoord.x<splitX?leftStatus:baseStatus;
 if(comparisonMode==1){
   vec4 observation=gl_FragCoord.x<splitX?texture(earlier,uv):texture(later,uv);
   vec3 gap=vec3(.055,.092,.124)+.036*rule((uv.x+uv.y)*68.,1.3);
   base=mix(gap,observation.rgb,observation.a)+vec3(.14,.27,.28)*line;
 }else if(status>0&&status<=3){
   vec3 tint=status==3?vec3(1.,.32,.245):status==2?vec3(1.,.685,.202):vec3(.33,.93,.69);
   float rings=rule((distanceToShore+.3)/11.,1.18)*glow;
   float wave=exp(-abs(distanceToShore-signalIn*43.)*.38)*(1.-signalIn);
   vec3 surface=mix(vec3(.012,.072,.113),tint,.045+.39*glow+.70*rings+.46*wave);
   if(mode!=5)base=mix(base,surface,mask.r*(mode==6?.29:mode==0?.65:.94));
   if(status==3&&fiction==1){
     // The B channel contains the explicitly simulated Garda polygon.
     float patchMask=smoothstep(.42,.85,mask.b)*mask.r;
     float stripe=rule((uv.x+uv.y)*66.,2.8);
     base=mix(base,tint,(mode==5?.46*stripe:.18+.61*stripe)*patchMask);
     float second=1.-smoothstep(.22,.73+aa,abs(distanceToShore-4.7));
     line=max(line,second*mask.r);
   }
   base=mix(base,tint,line*.98)+tint*(glow*.145+line*.06);
 }else if(status==4){
   base=mix(base,vec3(.43,.7,.76),line*.64);
 }else if(status==0){
   float dash=smoothstep(.02,.19,mask.b);
   base=mix(base,vec3(.016,.043,.067),line*.46);
   base=mix(base,vec3(.72,.81,.84),line*(.16+.84*dash));
 }
 if(wall>.5){
   float line=rule(world.z*185.,.75);
   base=mix(vec3(.028,.048,.076),vec3(.13,.19,.22),clamp((world.z+.08)*5.,0.,1.));
   base+=vec3(.26,.21,.16)*line*.34;
 }
 vec2 edge=min(uv,1.-uv);
 float soft=smoothstep(0.,.12,min(edge.x,edge.y));
 frag=vec4(mix(tex,base,transfer),strength*mix(soft,mode==6?smoothstep(0.,.16,min(edge.x,edge.y)):1.,transfer));
}`;


function compile(stage,source){
 const s=gl.createShader(stage);gl.shaderSource(s,source);gl.compileShader(s);
 if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(s));
 return s;
}
function program(v,f){
 const p=gl.createProgram();
 gl.attachShader(p,compile(gl.VERTEX_SHADER,v));gl.attachShader(p,compile(gl.FRAGMENT_SHADER,f));gl.linkProgram(p);
 if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(p));
 const locations={};
 for(let i=0;i<gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);i++){
   const {name,type}=gl.getActiveUniform(p,i);locations[name]=[gl.getUniformLocation(p,name),type];
 }
 return settings=>{
   gl.useProgram(p);
   for(const key in settings){
     const val=settings[key],item=locations[key];if(!item)continue;
     const [loc,t]=item;
     if(t===gl.FLOAT_VEC2)gl.uniform2f(loc,...val);
     else if(t===gl.FLOAT)gl.uniform1f(loc,val);
     else if(t===gl.INT)gl.uniform1i(loc,val);
     else if(t===gl.SAMPLER_2D){
       gl.activeTexture(gl.TEXTURE0+val[0]);gl.bindTexture(gl.TEXTURE_2D,images[val[1]]);gl.uniform1i(loc,val[0]);
     }
   }
 };
}
let earthProgram,terrainProgram;
const anisotropy=gl?.getExtension('EXT_texture_filter_anisotropic');
const maxAnisotropy=anisotropy?Math.min(4,gl.getParameter(anisotropy.MAX_TEXTURE_MAX_ANISOTROPY_EXT)):1;
async function loadMap(file,repeat,preview=false,priority='auto'){
 const name='assets/'+file+(preview?'.start.webp':'.jpg'),image=new Image();
 image.fetchPriority=priority;
 image.src=window.bundle?.[name]||name;
 try{await image.decode()}catch(err){if(preview)return loadMap(file,repeat,false);throw err}
 let src=image;
 const limit=min(8192,gl.getParameter(gl.MAX_TEXTURE_SIZE));
 if(image.width>limit){
    src=document.createElement('canvas');src.width=limit;src.height=Math.round(limit*image.height/image.width);
    src.getContext('2d').drawImage(image,0,0,src.width,src.height);
 }
 putTexture(file,src,repeat);
}
function putTexture(file,src,repeat=false){
 if(images[file])gl.deleteTexture(images[file]);
 const texture=gl.createTexture();
 gl.bindTexture(gl.TEXTURE_2D,texture);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,repeat?gl.REPEAT:gl.CLAMP_TO_EDGE);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
 if(anisotropy&&(repeat||file==='detail'||file.startsWith('relief/')||file.startsWith('regional/'))){
   gl.texParameterf(gl.TEXTURE_2D,anisotropy.TEXTURE_MAX_ANISOTROPY_EXT,maxAnisotropy);
 }
 gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,src);
 gl.generateMipmap(gl.TEXTURE_2D);images[file]=texture;
}
async function makeTerrain(site,dem){
 if(!dem){
   const key='assets/relief/'+site.id+'.bin';
   const raw=window.bundle?Uint8Array.from(atob(window.bundle[key]),c=>c.charCodeAt(0)).buffer:await (await fetch(key)).arrayBuffer();
   dem=new Int16Array(raw);
 }
 if(dem.length!==POINTS*POINTS)throw new Error('Invalid elevation grid');
 const shore=shoreTexture(site);
 putTexture('shore/'+site.id,shore.canvas);
 if(site.i===-1){
   // Use a robust lake reference level only for the vertical origin and shading.
   const levels=[];
   for(let i=0;i<dem.length;i++){
     const x=min(1023,4*(i%POINTS)),y=min(1023,4*Math.floor(i/POINTS));
     if(shore.pixels[4*(y*1024+x)]>127)levels.push(dem[i]);
   }
   levels.sort((a,b)=>a-b);
   site.base=levels[levels.length>>1]??dem[dem.length>>1];
 }
 const vao=gl.createVertexArray();gl.bindVertexArray(vao);
 const verts=[],tri=[],N=POINTS-1,gradients=new Float32Array((POINTS*POINTS+8*POINTS)*2);
 let lo=Infinity,hi=-Infinity;
 for(let y=0;y<=N;y++)for(let x=0;x<=N;x++){
   const i=y*POINTS+x,h=dem[i];lo=min(lo,h);hi=max(hi,h);
   gradients[2*i]=(dem[x<N?i+1:i]-dem[x>0?i-1:i])*N*.5;
   gradients[2*i+1]=(dem[y<N?i+POINTS:i]-dem[y>0?i-POINTS:i])*N*.5;
   verts.push(x/N,y/N,h,0);
   if(x<N&&y<N)tri.push(i,i+1,i+POINTS+1,i,i+POINTS+1,i+POINTS);
 }
 const land=tri.length;
 for(const edge of [i=>i,i=>i*POINTS+N,i=>POINTS*POINTS-1-i,i=>(N-i)*POINTS]){
   for(let i=0;i<=N;i++){
     const v=edge(i),ix=verts.length/4;
     verts.push(verts[4*v],verts[4*v+1],dem[v],1,verts[4*v],verts[4*v+1],dem[v],2);
     if(i)tri.push(ix-2,ix-1,ix+1,ix-2,ix+1,ix);
   }
 }
 const buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(verts),gl.STATIC_DRAW);
 gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,4,gl.FLOAT,false,16,0);
 const normals=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,normals);gl.bufferData(gl.ARRAY_BUFFER,gradients,gl.STATIC_DRAW);
 gl.enableVertexAttribArray(1);gl.vertexAttribPointer(1,2,gl.FLOAT,false,8,0);
 const index=gl.createBuffer();gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,index);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint32Array(tri),gl.STATIC_DRAW);
 gl.bindVertexArray(null);
 if(site.i===-1){
   const range=max(1,hi-lo);
   site.amp=clamp(Math.round(site.span*6371000*.152/range*10)/10,.1,55);
   site.interval=[1,2,5,10,20,25,50,100,200,250,500,1000].find(n=>n>=range/32)||1000;
 }
 meshes[site.id]={vao,buffers:[buffer,normals,index],total:tri.length,land,lo,hi};
}
function pinLocations(){
 const visible=[],markers=[],full=$('atlas').classList.contains('map-only');
 for(const s of [...exploreSites,...monitor.pins]){
   if(!monitor.onlySaved&&s.item&&!s.item.isConnected){s.pin.hidden=true;continue}
   if(monitor.onlySaved&&!s.pin.classList.contains('saved')){s.pin.hidden=true;continue}
   const x=cos(s.lat)*sin(s.lon-lon),z=cos(s.lat)*cos(s.lon-lon),y=sin(s.lat);
   const viewZ=z*cos(lat)+y*sin(lat), px=cx+scale*zoom*x,py=cy-scale*zoom*(y*cos(lat)-z*sin(lat));
   const behindPanel=!full&&(small.matches?py>height*.50:px<width*(width<=800?.375:.31));
   const on=!behindPanel&&viewZ>.03&&px>0&&py>0&&px<width&&py<height&&phase<.55&&(!phase||chosen===s);
   s.pin.hidden=!on;if(!on)continue;
   s.pin.style.left=px+'px';s.pin.style.top=py+'px';
   if(s.pin.classList.contains('lake-pin'))markers.push({pin:s.pin,px,py});
   s.pin.style.opacity=(1-smooth(.32,.53,phase))*smooth(.03,.12,viewZ);
   const top=full?36:small.matches?(height<=660?76:height<760?85:92):height<530?78:max(height*.049+86,110);
   const half=min(100,16+s.pin.querySelector('.flag').textContent.length*(small.matches?3.1:4));
   const dx=s.dx*(small.matches||height<530?.73:1);
   let dy=s.dy*(small.matches?(height<=660?.60:.72):height<530?.55:1);
   if(small.matches&&s.pin.classList.contains('lake-pin')&&py>=top)dy=min(dy,py-top);
   const covered=py-dy<top-.01||px+dx+half>width-6||px+dx-half<(small.matches||full?6:width*.30);
   const place=x=>{
     const offset=x-px;
     s.pin.style.setProperty('--dx',offset+'px');s.pin.style.setProperty('--dy',dy+'px');
     s.pin.style.setProperty('--angle',Math.atan2(offset,dy)+'rad');s.pin.style.setProperty('--length',hypot(offset,dy)+'px');
   };
   place(px+dx);
   s.pin.classList.toggle('dot',covered);
   if(!covered)visible.push({s,x:px+dx,y:py-dy,w:half*2,place,px});
 }
 // Keep the full label clickable. Split overlapping hit areas at the midpoint of nearby dots.
 for(const marker of markers){
   let diameter=small.matches?9:11;
   const edges=[0,0,0,0];
   for(const other of markers){
     if(other===marker)continue;
     const dx=other.px-marker.px,dy=other.py-marker.py;
     const gap=max(abs(dx),abs(dy));
     if(gap>=22)continue;
     const side=abs(dx)>abs(dy)?(dx>0?1:3):(dy>0?2:0);
     edges[side]=max(edges[side],11-gap/2);
     diameter=min(diameter,hypot(dx,dy)-1);
   }
   marker.pin.style.setProperty('--dot-size',max(5,Math.floor(diameter))+'px');
   marker.pin.style.setProperty('--hit-inset',edges.join('px ')+'px');
 }
 visible.sort((a,b)=>a.s.i===hover?-1:b.s.i===hover?1:0);
 const used=[];
 for(const item of visible){
    const fits=x=>!used.some(p=>abs(x-p.x)<(p.w+item.w)*.5+6&&abs(item.y-p.y)<(small.matches?28:36));
    if(fits(item.x)){used.push(item);continue}
    // Try the other side of the anchor before collapsing a mobile label.
    const alternative=small.matches&&item.s.pin.classList.contains('lake-pin')?
      [30,-30,48,-48].map(d=>item.px+d).find(x=>x>item.w/2+6&&x<width-item.w/2-6&&fits(x)):undefined;
    if(alternative!==undefined){item.x=alternative;item.place(alternative);used.push(item)}
    else item.s.pin.classList.add('dot');
 }
}
function resize(){
 width=canvas.clientWidth;height=canvas.clientHeight;dpr=min(devicePixelRatio||1,2,3200/width);
 canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr);gl.viewport(0,0,canvas.width,canvas.height);
 const narrow=width<=1110;
 cx=width*(small.matches?.5:width<=800?.69:narrow?.663:.619);cy=height*(small.matches?.288:.50);
 scale=small.matches?min(width*.432,height*.201):min(width*(width<=800?.223:narrow?.271:.304),height*.403);
 spanPx=small.matches?min(width*.693,height*.329):min(width*(narrow?.42:.464),height*.643);
 wake();
}
function render(){
 const size=[width,height],center=[cx,height-cy],lift=smooth(.70,.974,phase),fade=smooth(.69,.87,phase);
 let p=0,best=Infinity;
 positions.forEach(([x,y],i)=>{const d=hypot(wrap(lon-x*rad),lat-y*rad);if(d<best){best=d;p=i}});
 gl.disable(gl.DEPTH_TEST);gl.disable(gl.BLEND);gl.bindVertexArray(null);
 const m=atlasNavigation.detail();
 earthProgram({size,center,radius:scale*zoom,focus:[lon,lat],regCenter:positions[p],zoom,factor:dpr,style,fade,cloudShift:0,
   detailAmount:m?smooth(2.6,4,zoom)*(m.opacity??1):0,detailCenter:m?[wrap(lon-m.x*rad)/rad,lat/rad-m.y]:[0,0],
   detailSize:m?[m.w,-m.h]:[1,1],detailMap:[6,m?.texture||(m?'detail':'earth')],
   albedo:[0,'earth'],clouds:[1,'clouds'],night:[2,'night'],regional:[3,'regional/'+regionNames[p]]});
 gl.drawArrays(gl.TRIANGLES,0,3);
 pinLocations();drawPicker();positionTag();positionStation();showDepthReading();atlasNavigation.render();fieldTools.render();
 if(chosen&&phase>.60){
   const mesh=meshes[chosen.id],meters=chosen.span*6371000;
   gl.enable(gl.DEPTH_TEST);gl.clear(gl.DEPTH_BUFFER_BIT);
   gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);
   gl.bindVertexArray(mesh.vao);
   terrainProgram({size,center,scale:zoomLocal*scale*zoom*chosen.span,yaw:yaw*lift,pitch:pitch*lift,vertical:chosen.amp/meters,base:chosen.base,lift,
    style,mode:layer,outlineOnly:chosen.outlineOnly?1:0,local:[4,'relief/'+chosen.id],strength:smooth(.60,.72,phase),deploy:min(reveal,smooth(.77,1,phase)),contour:chosen.interval,
    floorZ:min(-.077,(mesh.lo-chosen.base)*chosen.amp/meters-.025),
    bathy:[7,chosen.bathy?'depth/'+chosen.id:'shore/'+chosen.id],depthSteps:chosen.bathy?.steps??-1,
    shore:[5,'shore/'+chosen.id],baseStatus:showStatus?waterState:-1,signalIn,fiction:monitor.simulated(chosen)?1:0,...timeline.uniforms(chosen),
    low:mesh.lo,high:max(mesh.lo+1,mesh.hi),baseLevel:chosen.base,transfer:smooth(.68,.84,phase)});
   gl.drawElements(gl.TRIANGLES,layer===3?mesh.land:mesh.total,gl.UNSIGNED_INT,0);gl.bindVertexArray(null);
 }
 const shade=zoom>1.17&&(phase<.86||zoomLocal>1.22||layer===6);
 $('atlas').classList.toggle('zoomed',shade);
 $('atlas').classList.toggle('flying',phase>0&&phase<.82);
}
function wake(){if(!raf&&isReady)raf=requestAnimationFrame(frame)}
function frame(t){
 raf=0;
 if(small.matches){
   const raised=chosen&&!fieldTools.active&&direction>=0&&$('atlas').classList.contains('readout');
   cy=height*(raised?.211:fieldTools.active?.288:chosen?.253:.288);
   spanPx=min(width*.693,height*(raised?.225:fieldTools.active?.329:.29));
   if(chosen&&height<690&&!raised&&!fieldTools.active&&layer===6)spanPx=min(spanPx,max(76,(cy-(height<=660?87:96))*2.38));
 }
 atlasNavigation.layout();
 const dt=min(.05,max(.001,(t-now)/1000));now=t;
 reveal=min(1,reveal+dt*1.45);
 signalIn=min(1,signalIn+dt*.85);
 if(direction){
   phase=clamp(phase+(reduced.matches?1:dt/(bridge?(direction>0?1.55:1.32):(direction>0?3.3:2.35)))*direction);
   if(phase===0||phase===1)direction=0;
 }
 if(chosen){
   const spin=smooth(0,.48,phase),dive=smooth(.22,.965,phase);
   lon=from.lon+wrap(chosen.lon-from.lon)*spin;
   lat=lerp(from.lat,chosen.lat,spin);
   const stop=spanPx/(scale*chosen.span);
   const nearby=abs(wrap(from.lon-chosen.lon))*cos(chosen.lat)+abs(from.lat-chosen.lat)<2/from.zoom;
   const cruise=nearby?from.zoom:min(from.zoom,1);
   zoom=exp(lerp(log(from.zoom),log(cruise),smooth(0,.20,phase))*(1-dive)+log(stop)*dive);
   if(phase===1&&bridge&&!direction){
     from=homeView;bridge=homeView=null;
   }
   if(phase===0&&!direction){
     cancelPick();
     chosen.photoRequest?.abort();chosen.depthRequest?.abort();chosen.fieldDepth?.abort();chosen.fieldDepth=null;
     if(layer===5)layer=6;
     chosen=null;target=zoom=from.zoom;setDetail(null);
     if(after){const then=after;after=null;then();}
   }
 }else{
   zoom=lerp(zoom,target,1-exp(-dt*11));
   followAnchor();
   if(!touch.size){
     lon=wrap(lon+vx*dt);lat=clamp(lat+vy*dt,-1.54,1.54);vx*=exp(-dt*5.2);vy*=exp(-dt*5.2);
   }
 }
 const framing=layer===6&&direction>0?lerp(1,localTarget,smooth(.71,1,phase)):localTarget;
 zoomLocal=reduced.matches?framing:lerp(zoomLocal,framing,1-exp(-dt*12));
 if(depthFlight)animateDepth(dt);
 render();
 // Start the viewport image while wheel zoom is still settling.
 if(!chosen&&!touch.size&&zoom>=3&&abs(target-zoom)>.0001&&abs(target-zoom)<zoom*.055&&!regionTimer)queueRegion();
 if(direction||depthFlight||signalIn<1||reveal<1||(!chosen&&((abs(vx)+abs(vy))*zoom>.0005||abs(target-zoom)>.0001))||abs(localTarget-zoomLocal)>.0001)wake();
 else if(!chosen)queueRegion();
}


function focusLake(s){
 if(!isReady)return;
 cancelPick();stopRegion();stopSearch();anchor=null;
 if(chosen){if(chosen===s){direction=1;after=null;wake();return}
   // Lift to a shared regional view, then descend without rotating home.
   if(phase===1&&!reduced.matches){
     const arc=wrap(s.lon-chosen.lon),mid=(s.lat+chosen.lat)*.5;
     const distance=hypot(arc*cos(mid),s.lat-chosen.lat);
     homeView=homeView||from;
     bridge={lon:wrap(chosen.lon+arc*.5),lat:mid,zoom:clamp(.92/max(.01,distance),1,24)};
     from=bridge;
   }
   after=()=>focusLake(s);leave(true);return}
 vx=vy=0;hover=-1;
 from={lon,lat,zoom};chosen=s;phase=0;direction=1;yaw=-.38;pitch=.84;zoomLocal=localTarget=1;
 if(s.outlineOnly)layer=6;
 if(layer===6)focusSignal(true);
 setDetail(s);wake();
}
function leave(keep=false){
 if(!chosen){cancelPick();return}
 cancelPick();depthFlight=null;probe=null;
 fieldTools.close();
 clearTimeout(tapTimer);
 if(!keep){after=null;bridge=homeView=null}
 localTarget=1;direction=-1;wake();
}
function reset(){
 vx=vy=0;anchor=null;cancelPick();stopRegion();
 if(chosen){depthFlight=null;yaw=-.38;pitch=.84;localTarget=1;if(layer===5)focusDepth();else if(layer===6)focusSignal()}
 else {target=1;lon=23*rad;lat=23*rad;clearSearch();updateSource(null)}
 wake();
}
function magnify(f,px=cx,py=cy){
 if(chosen){
   if(direction)return;
   if(localTarget<.74&&f<.99){leave();return}
   localTarget=clamp(localTarget*f,.68,3.2);
 }else{
   cancelPick();stopRegion();vx=vy=0;
   const point=pointAt(px,py);anchor=point?{px,py,point}:null;
   target=clamp(target*f,.69,18000);
   if(target<3)updateSource(null);
 }
 wake();
}
function rotate(dx,dy){
 if(chosen){depthFlight=null;probe=null;yaw+=dx*.008;pitch=clamp(pitch+dy*.006,.01,1.36)}
 else {anchor=null;cancelPick();stopRegion();lon=wrap(lon-dx/(scale*zoom*max(.12,cos(lat))));lat=clamp(lat+dy/(scale*zoom),-1.54,1.54)}
 wake();
}
const touch=new Map();
let tapStart=null,tapTimer=0;
function spread(){const [p,q]=[...touch.values()];return hypot(p.x-q.x,p.y-q.y)}
canvas.addEventListener('pointerdown',e=>{
 if(e.button!==0)return;
 clearTimeout(tapTimer);
 tapStart=touch.size?null:[e.clientX,e.clientY];
 canvas.setPointerCapture(e.pointerId);vx=vy=0;touch.set(e.pointerId,{x:e.clientX,y:e.clientY,t:e.timeStamp});
});
canvas.addEventListener('pointermove',e=>{
 if(layer===5&&!touch.size){probe=[e.clientX,e.clientY];showDepthReading()}
 const last=touch.get(e.pointerId);if(!last)return;
 const dist=touch.size===2?spread():0;
 const dx=e.clientX-last.x,dy=e.clientY-last.y;
 touch.set(e.pointerId,{x:e.clientX,y:e.clientY,t:e.timeStamp});
 if(tapStart&&hypot(e.clientX-tapStart[0],e.clientY-tapStart[1])>5)tapStart=null;
 if(dist){
   const [p,q]=[...touch.values()];
   magnify(spread()/dist,(p.x+q.x)/2,(p.y+q.y)/2);return
 }
 if(tapStart)return;
 rotate(dx,dy);
 if(!chosen&&!reduced.matches){
   const dt=max(.014,(e.timeStamp-last.t)*.001),k=1/(dt*scale*zoom);
   vx=lerp(vx,clamp(-dx*k/max(.12,cos(lat)),-4,4),.51);vy=lerp(vy,clamp(dy*k,-4,4),.51);
 }
});
function release(e){
 const last=touch.get(e.pointerId);if(!last)return;
 if(e.timeStamp-last.t>75)vx=vy=0;
 if(tapStart&&chosen&&layer===5&&e.type==='pointerup')probe=[e.clientX,e.clientY];
 if(tapStart&&chosen&&phase===1&&layer===6&&e.type==='pointerup'&&!$('atlas').classList.contains('map-only')){
   const s=chosen,pt=waterPoint(s,e.clientX,e.clientY);
   if(fieldTools.active)fieldTools.tap(pt);
   else if(pt)tapTimer=setTimeout(()=>{
     if(chosen===s&&layer===6&&!direction)fieldTools.tap(pt);
   },220);
 }
 if(tapStart&&!chosen&&e.type==='pointerup'){
   const point=pointAt(e.clientX,e.clientY);
   if(point)tapTimer=setTimeout(()=>AlgaDocCoastal.picking()?AlgaDocCoastal.point(...point):selectPoint(point),220);
   else cancelPick();
 }
 touch.delete(e.pointerId);tapStart=null;wake();
}
for(const event of ['pointerup','pointercancel','lostpointercapture']) canvas.addEventListener(event,release);
canvas.addEventListener('pointerleave',e=>{if(e.pointerType==='mouse'){probe=null;showDepthReading()}});
canvas.addEventListener('wheel',e=>{e.preventDefault();clearTimeout(tapTimer);magnify(exp(clamp(-e.deltaY*(e.deltaMode?.06:e.ctrlKey?.015:.002),-.45,.45)),e.clientX,e.clientY)},{passive:false});
canvas.addEventListener('dblclick',e=>{if(fieldTools.active)return;clearTimeout(tapTimer);magnify(2.8,e.clientX,e.clientY)});
// Native validation messages follow the browser locale even on an English page.
document.addEventListener('invalid',event=>{
 const field=event.target,v=field.validity;
 if(!v||v.customError)return;
 const required={pointName:'Enter a name.',actionKind:'Select an action.',actionNote:'Enter a note.'};
 let message;
 if(field.type==='date'){
   message=v.rangeUnderflow?'Choose a date on or after '+field.min+'.':
     v.rangeOverflow?'Choose a date on or before '+field.max+'.':'Enter a valid date.';
 }else if(field.type==='number'){
   message=v.rangeUnderflow?'Enter a value of at least '+field.min+'.':'Enter a valid number.';
 }else if(v.valueMissing)message=required[field.id]||'Complete this field.';
 if(!message)return;
 field.setCustomValidity(message);
 // A different field in the same form can change the date range or required fields.
 (field.form||field).addEventListener('input',()=>field.setCustomValidity(''),{once:true});
},true);
window.addEventListener('keydown',e=>{
 if(document.querySelector('dialog[open]')||e.target.type==='range'&&e.key!=='Escape'||e.metaKey||e.ctrlKey||e.altKey)return;
 if(e.key==='Escape'&&AlgaDocCoastal.picking()){AlgaDocCoastal.cancel();return}
 if(e.target===$('query')){
   if(e.key==='Escape'){clearSearch();cancelPick();$('query').blur()}
   return;
 }
 if(e.key==='Escape'&&fieldTools.active){fieldTools.close();return}
 if(e.target.matches('input,select,textarea'))return;
 const keys={ArrowUp:[0,-23],ArrowDown:[0,23],ArrowRight:[23,0],ArrowLeft:[-23,0]};
 if(keys[e.key]){e.preventDefault();rotate(...keys[e.key])}
 if(e.key==='Escape'){clearTimeout(tapTimer);leave();if(!chosen)clearSearch()}
 if(['+','='].includes(e.key))magnify(1.38);
 if(e.key==='-')magnify(1/1.38);
 if(e.key==='Home')reset();
 if(e.key>='1'&&e.key<='5'&&e.key.length===1)focusLake(data[Number(e.key)-1]);
});
function eventAt(k){monitor.setTime(k,true)}
function setDetail(s){
 fieldTools.close();$('fieldBar').hidden=!s?.rings.length;
 $('index').hidden=!!s;$('detail').hidden=$('layers').hidden=!s;
 updateSource(s);
 $('hint').textContent='';
 if(!s){monitor.open(null);return}
 $('place').textContent=s.country;$('name').textContent=s.name;
 $('coords').textContent=formatPoint(s.x,s.y,s.i===-1?4:3);
 $('adjacent').hidden=!s.item;
 if(s.item){
   for(const [id,delta] of [['prev',-1],['next',1]]){
     const other=data[(s.i+delta+data.length)%data.length];
     $(id).title=other.name;
     $(id).setAttribute('aria-label',(delta<0?'Previous lake, ':'Next lake, ')+other.name);
     $(id).onclick=()=>focusLake(other);
   }
 }
 $('extent').textContent=(s.span*6371).toFixed(1)+' km';
 $('exaggeration').textContent='×'+s.amp;
 $('height').hidden=!!s.outlineOnly;
 $('model').firstElementChild.textContent=s.outlineOnly?'Map width':'Terrain width';
 for(const btn of document.querySelectorAll('[data-layer]')){
   if([1,2,3,4].includes(Number(btn.dataset.layer)))btn.hidden=!!s.outlineOnly;
 }
 $('signal').hidden=!s.rings.length;
 $('depth').hidden=!(s.depth>0);
 $('depth').firstElementChild.textContent=s.volumeSource===3?'Mean depth · est.':'Mean depth';
 $('depth').lastElementChild.textContent=s.depth>0?'≈ '+s.depth.toFixed(1)+' m':'';
 $('depth').title='HydroLAKES · '+(s.volumeSource===3?'Modelled volume':'Reported volume')+' divided by lake area';
 $('depthMap').hidden=!canShowDepth(s);
 $('depthMap').disabled=false;
 if(layer===5)layer=6;
 s.reliefPose=null;
 monitor.open(s);
 $('detail').scrollTop=0;updateLayer();
}
function updateLayer(){
 document.querySelectorAll('[data-layer]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.layer)===layer));
 if(chosen&&$('legend')){
   const m=meshes[chosen.id];
   $('legend').hidden=layer!==2&&layer!==3;
   $('legend').className='mono '+(layer===3?'dots':'iso');
   $('min').textContent=m.lo+' m';$('max').textContent=m.hi+' m';
   $('meaning').textContent=layer===2?'Elevation · '+chosen.interval+' m contours':'Elevation';
   $('depthNote').hidden=layer!==5;
   $('detail').classList.toggle('readingDepth',layer===5);
   if(layer===5)depthLegend(chosen);
   $('hint').textContent=layer===5?'Hover over water to see depth':'';
 }
 wake();
}
function chooseStyle(name){
 style=['day','paper','dusk'].indexOf(name);document.body.dataset.theme=name;
 for(const btn of document.querySelectorAll('[data-mode]'))btn.setAttribute('aria-pressed',btn.dataset.mode===name);
 wake();
}
function setup(profiles){
 for(const s of exploreSites){
   const shape=profiles[s.id]||s.profile,pin=s.pin=document.createElement('button'),item=s.item=document.createElement('button');
   pin.className='pin lake-pin';pin.setAttribute('aria-label','Fly to '+s.name);pin.hidden=true;
   pin.innerHTML='<i aria-hidden="true"></i><span class="stem"></span><span class="flag">'+s.name.replace(/^Lake /,'')+'</span>';
   item.className='site';item.innerHTML='<svg aria-hidden="true" class="profile" viewBox="0 0 '+shape.w+' '+shape.h+'"><path d="'+shape.d+'"/></svg>'+
   '<span class="copy"><b>'+s.name+'</b><small>'+s.country+'</small></span><svg class="go" viewBox="0 0 24 24"><path d="m8 5 7 7-7 7"/></svg>';
   for(const btn of [pin,item]){
     btn.onclick=()=>monitor.visit(s);
     btn.onpointerenter=()=>{hover=s.i;pin.classList.add('lit');item.classList.add('lit');wake()};
     btn.onpointerleave=()=>{hover=-1;pin.classList.remove('lit');item.classList.remove('lit');wake()};
   }
   $('pins').append(pin);
 }
 $('plus').onclick=()=>magnify(1.42);$('minus').onclick=()=>magnify(1/1.42);
 $('reset').onclick=reset;$('back').onclick=()=>leave();$('home').onclick=()=>chosen?leave():reset();
 $('credits').onclick=()=>$('sources').showModal();$('close').onclick=()=>$('sources').close();
 $('sources').querySelectorAll('a').forEach(a=>{a.target='_blank';a.rel='noopener'});
 document.querySelectorAll('[data-mode]').forEach(btn=>btn.onclick=()=>chooseStyle(btn.dataset.mode));
 document.querySelectorAll('[data-layer]').forEach(btn=>btn.onclick=()=>{fieldTools.close();switchLayer(Number(btn.dataset.layer))});
 document.querySelectorAll('#times button').forEach((btn,i)=>btn.onclick=()=>eventAt(i));
 window.addEventListener('resize',resize);
}
function openView(){
 const [id,mode]=location.hash.slice(1).split('/');
 const s=data.find(d=>d.id===id);
 if(!s){if(chosen)leave();return}
 if(chosen&&chosen!==s){after=openView;leave(true);return}
 fieldTools.close();
 focusLake(s);
 if(mode==='compare'||mode==='demo-compare'){
   
   fieldTools.open('timeline');
   $('rgbTime')?.click();
   $('compareTime')?.click();
 }
 else if(mode==='depth')switchLayer(5);
 else if(mode==='watch'){switchLayer(6);monitor.changeView('overview')}
 else if(mode==='signal'){switchLayer(6);monitor.changeView('overview')}
 else if(mode==='live'){switchLayer(6);monitor.changeView('overview');monitor.setMode(false)}
 else if(['point','zone','saved','timeline'].includes(mode))fieldTools.open(mode);
 else if(['water','weather','history'].includes(mode))monitor.changeView(mode);
}
async function init(){
 if(!gl)throw new Error('WebGL 2 is unavailable. Enable hardware acceleration and reopen the atlas.');
 if(!window.bundle&&location.protocol==='file:')throw new Error('Open the standalone AlgaDoc.html, or serve this folder with a local web server.');
 earthProgram=program(vertex,pixel);terrainProgram=program(meshVertex,meshPixel);
 // Start decoding Earth alongside the catalog. A deep link gets its own full relief on the first frame.
 const progressive=!!window.AlgaDocProgressive;
 const save=!!navigator.connection?.saveData;
 const direct=data.find(s=>s.id===location.hash.slice(1).split('/')[0]);
 const maps=[...['earth','clouds','night'].map(f=>[f,true]),...regionNames.map(n=>['regional/'+n,false]),...data.map(site=>['relief/'+site.id,false])];
 const upgrades=[];
 const textures=Promise.all(maps.map(async ([file,repeat])=>{
   if(!progressive)return loadMap(file,repeat);
   const critical=file==='earth'||file==='night'||(direct&&file==='relief/'+direct.id);
   if(critical&&!save){
     try{await loadMap(file,repeat,false,'high');return}
     catch{/* If the full map is offline, use the small bundled mip. */}
   }
   await loadMap(file,repeat,true);
   if(!save)upgrades.push([file,repeat]);
 }));
 const [profiles,rows,shores,depths,contours,models,samples]=await Promise.all(['assets/lakes.json','assets/world.json','shorelines.json','assets/depths.json','assets/kinneret-depth.json','assets/bathymetry/index.json','assets/observations.json'].map(async key=>window.atlasFiles?.[key]||await (await fetch(key)).json()).concat(textures));
 initWorld(rows,shores,depths);
 initExplore(samples);
 initDepth(contours,models);
 setup(profiles);
 if(!window.atlasFiles)window.atlasFiles={'assets/lakes.json':profiles,'assets/depths.json':depths};
 fieldTools.init();atlasNavigation.init();
 await Promise.all([monitor.init(samples),
   ...data.filter(site=>site.i!==0&&depthCatalog[site.lakeId]).map(site=>modelDepth(site,new AbortController().signal,false).catch(()=>{})),
   ...data.map(site=>makeTerrain(site)),document.fonts.ready]);
 isReady=true;resize();$('loading').hidden=true;
 // Bound simultaneous decodes and prioritize the region of the current camera.
 const upgrade=async()=>{
   while(upgrades.length){
     const cost=([f])=>{
       if(chosen&&f==='relief/'+chosen.id)return -2;
       if(f==='clouds'&&!chosen&&zoom<2)return -1;
       const region=regionNames.indexOf(f.split('/')[1]);
       if(f.startsWith('regional/')&&region>=0){
         const [x,y]=positions[region];return hypot(wrap(lon-x*rad),lat-y*rad);
       }
       return f.startsWith('relief/')?4:5;
     };
     upgrades.sort((a,b)=>cost(a)-cost(b));
     const [file,repeat]=upgrades.shift();
     try{await loadMap(file,repeat,false);wake()}catch{/* Keep the available mip. */}
   }
 };
 if(upgrades.length){upgrade();upgrade();upgrade()}
 window.addEventListener('hashchange',openView);
 if(location.hash)openView();
}
init().catch(err=>{console.error(err);$('loading').textContent=err.message;});

