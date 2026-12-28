'use strict';
const atlasNavigation = (() => {
  let names, ruler, compass, needle, expand, offlineSource, previousSource;
  const features = [], shown = new Map();
  const fonts = ['500 11px "DM Sans"', '500 12px "DM Sans"', 'italic 16px Newsreader'];
  const kinds = ['nation','city','lake'];

  // Geography stays in the portable edition. Transform unit vectors once, then
  // project just the names visible at this scale using the globe's camera.
  function indexNames() {
    function add(kind, text, x, y, threshold) {
      const a=x*rad, b=y*rad;
      features.push({kind,text,threshold,x:cos(b)*sin(a),z:cos(b)*cos(a),y:sin(b)});
    }
    for (const [rank,name,x,y] of countries) add(0,name.toUpperCase(),x,y,1.27*1.45**(rank-2));
    for (const [rank,name,x,y] of cities) add(1,name,x,y,2.8*1.63**min(rank,7));
    for (const s of catalog) {
      if (!s.name || s.demo) continue;
      const b=s.bounds;
      const size=max((b.east-b.west)*cos(s.anchor[1]*rad),b.north-b.south);
      add(2,s.name,...s.anchor,clamp(9/size,2.5,170));
    }
    features.sort((a,b)=>a.threshold-b.threshold);
    const ctx=document.createElement('canvas').getContext('2d');
    const measure=()=>{
      for(const f of features) {
        ctx.font=fonts[f.kind];
        f.w=ctx.measureText(f.text).width+(f.kind===0?1.7*f.text.length:0);
      }
    };
    measure();
    document.fonts.ready.then(()=>{measure();wake()});
  }

  function labels() {
    const compact=small.matches, full=$('atlas').classList.contains('map-only');
    const radius=zoom*scale, level=1+(zoom-1)*clamp(scale/310,.85,1.45);
    const left=full||compact?14:max(width*.304,330), right=width-(compact?56:width*.048+58);
    const top=full?12:compact?70:max(76,height*.049+54);
    const bottom=full?height-48:compact?height*.474:height-max(95,height*.14);
    const boxes=[], visible=new Set();
    const limit=clamp(Math.floor((right-left)*(bottom-top)/22000),5,48);
    const sn=sin(lon),cs=cos(lon),st=sin(lat),ct=cos(lat);
    if(!chosen && level>1.26) {
      // The saved flags and their leader lines always have precedence.
      for(const pin of $('pins').children) {
        if(pin.hidden)continue;
        const x=parseFloat(pin.style.left),y=parseFloat(pin.style.top);
        boxes.push([x-13,y-13,x+13,y+13]);
        if(pin.classList.contains('dot'))continue;
        const u=x+parseFloat(pin.style.getPropertyValue('--dx'));
        const v=y-parseFloat(pin.style.getPropertyValue('--dy'));
        const half=pin.querySelector('.flag').textContent.length*(compact?3:4)+18;
        boxes.push([min(x,u-half),v-(compact?26:36),max(x,u+half),y]);
      }
      for(const f of features) {
        if(f.threshold>=level||visible.size>=limit)break;
        if(f.kind===0&&level>=20 || f.kind===1&&level>1800)continue;
        const meridian=f.x*sn+f.z*cs, depth=meridian*ct+f.y*st;
        if(depth<.28)continue;
        const px=cx+radius*(f.x*cs-f.z*sn), py=cy-radius*(f.y*ct-meridian*st);
        const x=px+(f.kind===1?8:-f.w/2), end=x+f.w;
        const inset=min(x-left,right-end,py-top, bottom-py);
        if(inset<0)continue;
        const opacity=smooth(f.threshold,f.threshold*1.32,level)*smooth(.28,.55,depth)*
          smooth(0,20,inset)*(f.kind===0?1-smooth(12,20,level):f.kind===1?1-smooth(1200,1800,level):1);
        if(opacity<.03 || boxes.some(([l,t,r,b])=>end+10>l&&x-15<r&&py+12>t&&py-12<b))continue;
        boxes.push([x-15,py-14,end+9,py+14]);
        visible.add(f);
        let node=shown.get(f);
        if(!node){
          node=document.createElement('span');node.className=kinds[f.kind];node.style.font=fonts[f.kind];
          node.textContent=f.text;names.append(node);shown.set(f,node);
        }
        node.style.transform='translate('+x.toFixed(2)+'px,'+py.toFixed(2)+'px) translateY(-50%)';
        node.style.opacity=opacity.toFixed(2);
      }
    }
    for(const [f,node] of shown)if(!visible.has(f)){node.remove();shown.delete(f)}
  }

  function scaleBar() {
    // Horizontal derivative at the camera centre, on the water plane. The
    // orthographic sphere and relief use the same scale at the end of a dive.
    const enabled=chosen ? phase===1 : zoom>1.28;
    ruler.hidden=!enabled;
    if(!enabled)return;
    const metres=6371000/(scale*zoom*(chosen?zoomLocal:1));
    const available=small.matches?83:width<1050?92:128;
    const distance=metres*available, unit=10**Math.floor(Math.log10(distance));
    const length=unit*(distance>=5*unit?5:distance>=2*unit?2:1);
    const text=length>=1000?(length/1000)+' km':length+' m';
    if(ruler.firstChild.textContent!==text)ruler.firstChild.textContent=text;
    ruler.lastChild.style.width=(length/metres).toFixed(1)+'px';
  }

  // Keep the lake textures available on the globe as well as the relief.
  // Avoid a square patch of different-coloured imagery. Fade in only once
  // the photo's four edges are outside the unobscured map viewport.
  function detail() {
    if(zoom<6 || chosen || (extraMap && zoom<extraMap.zoom*1.7 &&
        abs(wrap(lon-extraMap.x*rad))<extraMap.w*rad*.21 &&
        abs(lat-extraMap.y*rad)<extraMap.h*rad*.21))return extraMap;
    const full=$('atlas').classList.contains('map-only');
    const halfWidth=max(width-cx,cx*(full||small.matches?1:.66));
    const halfHeight=full||!small.matches?height*.51:cy;
    for(const s of data) {
      const dx=abs(wrap(lon-s.lon))*cos(s.lat),dy=abs(lat-s.lat);
      const coverage=min((s.span*.45-dx)/halfWidth,(s.span*.45-dy)/halfHeight)*scale*zoom;
      if(coverage<1)continue;
      return {x:s.x,y:s.y,w:s.span/(rad*cos(s.lat)),h:s.span/rad,
        texture:'relief/'+s.id,opacity:smooth(1,1.16,coverage),
        source:s.id==='baikal'?'NASA · Blue Marble':'EOX · Copernicus 2016'};
    }
    return extraMap;
  }

  function sourceLabel() {
    const photo=detail(),byline=$('byline');
    if(photo?.texture && !regionRequest){
      if(!offlineSource)previousSource=byline.textContent;
      offlineSource=photo.source;
      if(byline.textContent!==offlineSource)byline.textContent=offlineSource;
    } else if(offlineSource){
      if(!chosen && byline.textContent===offlineSource)byline.textContent=previousSource;
      offlineSource=null;
    }
  }

  function describe(button,label) {
    if(button.title===label)return;
    button.title=label;button.setAttribute('aria-label',label);
  }
  function render() {
    if(!names)return;
    labels();scaleBar();sourceLabel();
    const turn=chosen?Math.atan2(sin(yaw),cos(yaw)*cos(pitch)):0;
    needle.style.transform='rotate('+turn+'rad)';
    compass.disabled=!!direction;
    describe(compass,chosen?'Align north up · Drag to rotate':'Pan north · Drag to rotate');
  }
  function north() {
    if(direction)return;
    if(chosen) {
      probe=null;
      depthFlight={yaw:0,pitch,zoom:localTarget};
    } else {
      // The globe already faces north. Move along its central meridian.
      anchor=null;vx=vy=0;stopRegion();cancelPick();
      const step=min(.45,.47/zoom);
      if(reduced.matches)lat=min(1.54,lat+step);
      else vy=step*4.9;
    }
    wake();
  }

  function bindCompass(){
    let previous=null,drag=false;
    compass.onpointerdown=e=>{
      if(e.button!==0 || !e.isPrimary || direction)return;
      compass.setPointerCapture(e.pointerId);
      previous={x:e.clientX,y:e.clientY,id:e.pointerId};
      drag=false;
    };
    compass.onpointermove=e=>{
      if(previous?.id!==e.pointerId || direction)return;
      const dx=e.clientX-previous.x,dy=e.clientY-previous.y;
      if(!drag&&hypot(dx,dy)<4)return;
      drag=true;vx=vy=0;
      rotate(dx*2,dy);
      previous.x=e.clientX;previous.y=e.clientY;
    };
    compass.onlostpointercapture=()=>{previous=null};
    compass.onclick=e=>{if(!drag||e.detail===0)north()};
    describe(compass,'Pan north · Drag to rotate');
  }

  // In embedded viewers that disallow browser fullscreen, give the entire
  // available frame to the map. Keep the exit button and Escape usable.
  function layout() {
    if(!$('atlas').classList.contains('map-only'))return;
    cx=width*.5;cy=height*(chosen?.46:.5);
    scale=min(width,height)*.43;
    spanPx=min(width*.79,height*.69);
  }
  function screenState() {
    const active=!!document.fullscreenElement || $('atlas').classList.contains('map-only');
    expand.setAttribute('aria-pressed',String(active));
    describe(expand,active?'Exit full screen':'Full screen');
    resize();
  }
  async function toggleScreen() {
    const atlas=$('atlas');
    if(document.fullscreenElement) {
      await document.exitFullscreen().catch(screenState);
    } else if(atlas.classList.contains('map-only')) {
      atlas.classList.remove('map-only');screenState();
    } else {
      try {
        if(!document.fullscreenEnabled)throw new Error();
        await document.documentElement.requestFullscreen();
      } catch {
        atlas.classList.add('map-only');screenState();
      }
    }
  }
  function init() {
    if(names)return;
    names=document.createElement('div');names.id='mapNames';names.setAttribute('aria-hidden','true');
    $('pins').before(names);
    $('controls').insertAdjacentHTML('beforebegin',
      '<div id="mapScale" title="Approximate horizontal scale at map centre"><span></span><i></i></div>'+
      '<div id="mapTools"><button id="compass" type="button"><svg aria-hidden="true" viewBox="0 0 32 32">'+
        '<path d="M13.7 8V2l4.6 6V2" stroke-width="1.4"/>'+
        '<path d="M16 10 9.7 22 16 20l6.3 2Z" fill="#eb8750" stroke="none"/>'+
        '<path d="m16 30-6.3-8 6.3-2 6.3 2Z" fill="currentColor" stroke="none"/>'+
      '</svg></button>'+
      '<button id="expandMap" type="button" aria-pressed="false"><svg viewBox="0 0 24 24" aria-hidden="true">'+
        '<path d="M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5"/>'+
        '<path d="M4 9h5V4m6 0v5h5m0 6h-5v5m-6 0v-5H4"/>'+
      '</svg></button></div>');
    ruler=$('mapScale');ruler.hidden=true;
    compass=$('compass');needle=compass.firstChild;
    bindCompass();
    expand=$('expandMap');expand.onclick=toggleScreen;describe(expand,'Full screen');
    document.addEventListener('fullscreenchange',screenState);
    window.addEventListener('keydown',e=>{
      if(e.key!=='Escape'||document.querySelector('dialog[open]'))return;
      if(document.fullscreenElement||$('atlas').classList.contains('map-only')){
        e.stopImmediatePropagation();toggleScreen();
      }
    },true);
    indexNames();
  }

  // Natural Earth v5, public domain. Label anchors (110m admin-0) and selected
  // 10m populated places, [label/scale rank, name, longitude, latitude].
  const countries = [
    [2,"Argentina",-64.1733,-33.5012],[2,"Australia",134.0497,-24.1295],[2,"Belgium",4.8004,50.7854],[2,"Brazil",-49.5594,-12.0987],
    [2,"Canada",-101.9107,60.3243],[2,"Chile",-72.3189,-38.1518],[2,"China",106.3373,32.4982],[2,"Colombia",-73.1743,3.3731],
    [2,"Dem. Rep. Congo",23.4588,-1.8582],[2,"Egypt",29.4458,26.1862],[2,"Ethiopia",39.0886,8.0328],[2,"France",2.5523,46.6961],
    [2,"Germany",9.6783,50.9617],[2,"India",79.3581,22.6869],[2,"Indonesia",101.8929,-0.9544],[2,"Iran",54.9315,32.1662],
    [2,"Italy",11.0769,44.7325],[2,"Japan",138.4422,36.1425],[2,"Kenya",37.9076,0.549],[2,"Mexico",-102.2894,23.92],
    [2,"New Zealand",172.787,-39.759],[2,"Nigeria",7.5032,9.4398],[2,"Pakistan",68.5456,29.3284],[2,"Papua New Guinea",143.9102,-5.6953],
    [2,"Peru",-72.9002,-12.9767],[2,"Philippines",122.465,11.198],[2,"Portugal",-8.2718,39.6067],[2,"Russia",44.6865,58.2494],
    [2,"Saudi Arabia",44.6996,23.8069],[2,"South Africa",23.6657,-29.7088],[2,"South Korea",128.1295,36.3849],[2,"Spain",-3.4647,40.091],
    [2,"Turkey",34.5083,39.3454],[2,"United Kingdom",-2.1163,54.4027],[2,"United States",-97.4826,39.5385],[2,"Vietnam",105.3873,21.7154],
    [3,"Afghanistan",66.4966,34.1643],[3,"Algeria",2.8082,27.3974],[3,"Angola",17.9842,-12.1828],[3,"Bangladesh",89.685,24.215],
    [3,"Bolivia",-64.5934,-16.666],[3,"Burkina Faso",-1.3639,12.673],[3,"Cambodia",104.5049,12.6476],[3,"Cameroon",12.4735,4.585],
    [3,"Chad",18.645,15.143],[3,"Cuba",-77.9759,21.334],[3,"Côte d'Ivoire",-5.5686,7.4914],[3,"Ecuador",-78.1884,-1.2591],
    [3,"Finland",27.2764,63.2524],[3,"Ghana",-1.0369,7.7176],[3,"Greece",21.7257,39.4928],[3,"Greenland",-39.3353,74.3194],
    [3,"Guatemala",-90.4971,14.9821],[3,"Guinea",-10.0164,10.6185],[3,"Iceland",-18.6737,64.7793],[3,"Iraq",43.2618,33.094],
    [3,"Ireland",-7.7986,53.0787],[3,"Kazakhstan",68.6855,49.0541],[3,"Libya",18.011,26.6389],[3,"Madagascar",46.7042,-18.6283],
    [3,"Malaysia",113.8371,2.5287],[3,"Mali",-2.0385,18.6927],[3,"Mauritania",-9.7403,19.5871],[3,"Mongolia",104.1504,45.9975],
    [3,"Morocco",-7.1873,31.6507],[3,"Mozambique",37.8379,-13.9432],[3,"Myanmar",95.8045,21.5739],[3,"Namibia",17.1082,-20.5753],
    [3,"Nepal",83.6399,28.2979],[3,"New Caledonia",165.084,-21.0647],[3,"Niger",9.5044,17.4462],[3,"North Korea",126.4445,39.8853],
    [3,"Norway",9.68,61.3571],[3,"Poland",19.4905,51.9903],[3,"Romania",24.9726,45.7332],[3,"Rwanda",30.1039,-1.8972],
    [3,"S. Sudan",30.3902,7.2305],[3,"Senegal",-14.7786,15.1381],[3,"Solomon Is.",159.1705,-8.0295],[3,"Sri Lanka",80.7048,7.5811],
    [3,"Sudan",29.2607,16.3307],[3,"Sweden",19.0171,65.8592],[3,"Syria",38.2778,35.0066],[3,"Taiwan",120.8682,23.6524],
    [3,"Tanzania",34.9592,-6.0519],[3,"Thailand",101.0732,15.4597],[3,"Tunisia",9.0079,33.6873],[3,"Uganda",32.9486,1.9726],
    [3,"Ukraine",32.1409,49.7247],[3,"Uzbekistan",64.0054,41.6936],[3,"Venezuela",-64.5994,7.1825],[3,"Yemen",45.8744,15.3282],
    [3,"Zambia",26.3953,-14.6608],[3,"Zimbabwe",29.9254,-18.9116],[4,"Antarctica",35.8855,-79.8432],[4,"Austria",14.1305,47.5189],
    [4,"Bahamas",-77.1467,26.4018],[4,"Belarus",28.4177,53.8219],[4,"Botswana",24.1792,-22.1026],[4,"Bulgaria",25.1571,42.5088],
    [4,"Central African Rep.",20.9069,6.9897],[4,"Congo",15.9005,0.1423],[4,"Denmark",9.0182,55.967],[4,"Eq. Guinea",8.9902,2.333],
    [4,"Eritrea",38.2856,15.7874],[4,"Gabon",11.8359,-0.4377],[4,"Guyana",-58.9426,5.1243],[4,"Israel",34.8479,30.9111],
    [4,"Jamaica",-77.3188,18.1371],[4,"Jordan",36.376,30.805],[4,"Kyrgyzstan",74.5326,41.6685],[4,"Laos",102.5339,19.4318],
    [4,"Liberia",-9.4604,6.4472],[4,"Oman",57.3366,22.1204],[4,"Panama",-80.3521,8.722],[4,"Paraguay",-60.1464,-21.6745],
    [4,"Sierra Leone",-11.7637,8.6174],[4,"Suriname",-55.9109,4.144],[4,"Switzerland",7.464,46.7191],[4,"Tajikistan",72.5873,38.1998],
    [4,"Turkmenistan",58.6766,39.8552],[4,"United Arab Emirates",54.5473,23.4663],[4,"Uruguay",-55.9669,-32.9611],[4,"Vanuatu",166.9088,-15.3715],
    [4,"eSwatini",31.4673,-26.5337],[5,"Azerbaijan",47.211,40.4024],[5,"Benin",2.352,10.3248],[5,"Bhutan",90.0403,27.5367],
    [5,"Bosnia and Herz.",18.0684,44.0911],[5,"Costa Rica",-84.0779,10.0651],[5,"Cyprus",33.0842,34.9133],[5,"Czechia",15.3776,49.8824],
    [5,"Djibouti",42.4988,11.9763],[5,"Dominican Rep.",-70.654,19.1041],[5,"Falkland Is.",-58.7386,-51.6089],[5,"Georgia",43.7357,41.8701],
    [5,"Haiti",-72.2241,19.2638],[5,"Honduras",-86.8876,14.7948],[5,"Hungary",19.4479,47.0868],[5,"Latvia",25.4587,57.0669],
    [5,"Lebanon",35.9929,34.1334],[5,"Lithuania",24.0899,55.1037],[5,"Netherlands",5.6114,52.4222],[5,"Nicaragua",-85.0693,12.6707],
    [5,"Palestine",35.2913,32.0474],[5,"Puerto Rico",-66.4811,18.2347],[5,"Qatar",51.1435,25.2374],[5,"Serbia",20.788,44.1899],
    [5,"Somaliland",46.7316,9.4439],[5,"Timor-Leste",125.8547,-8.8037],[5,"Trinidad and Tobago",-60.9184,10.9989],[6,"Albania",20.1138,40.6549],
    [6,"Armenia",44.8006,40.4591],[6,"Belize",-88.713,17.2021],[6,"Brunei",114.5519,4.4483],[6,"Burundi",29.9171,-3.3328],
    [6,"Croatia",16.3724,45.8058],[6,"El Salvador",-88.8901,13.6854],[6,"Estonia",25.8671,58.7249],[6,"Fiji",177.9754,-17.8261],
    [6,"Fr. S. Antarctic Lands",69.1221,-49.3037],[6,"Gambia",-14.9983,13.6417],[6,"Guinea-Bissau",-14.5241,12.1637],[6,"Kosovo",20.8607,42.5936],
    [6,"Kuwait",47.314,29.4136],[6,"Lesotho",28.2466,-29.4802],[6,"Luxembourg",6.0776,49.7337],[6,"Malawi",33.6081,-13.3867],
    [6,"Moldova",28.4879,47.435],[6,"Montenegro",19.1437,42.8031],[6,"N. Cyprus",33.6924,35.2161],[6,"North Macedonia",21.5558,41.5582],
    [6,"Slovakia",19.0499,48.734],[6,"Slovenia",14.9153,46.0608],[6,"Somalia",45.1924,3.5689],[6,"Togo",1.0581,8.8072]
  ];
  const cities = [
    [0,"Beijing",116.3942,39.90172],[0,"Bogota",-74.08529,4.59837],[0,"Cairo",31.24802,30.05191],[0,"Cape Town",18.43304,-33.91806],
    [0,"Hong Kong",114.18306,22.30693],[0,"Istanbul",28.97428,41.0176],[0,"Jakarta",106.82749,-6.17247],[0,"Kolkata",88.36913,22.56958],
    [0,"Lagos",3.38958,6.44521],[0,"London",-0.11867,51.50194],[0,"Los Angeles",-118.23199,34.04922],[0,"Mexico City",-99.13293,19.44439],
    [0,"Moscow",37.61358,55.75411],[0,"Mumbai",72.87584,19.06841],[0,"Nairobi",36.81471,-1.2814],[0,"New York",-73.99572,40.72156],
    [0,"Paris",2.35299,48.85809],[0,"Rio de Janeiro",-43.21212,-22.90731],[0,"Riyadh",46.72049,24.6345],[0,"Rome",12.48131,41.8979],
    [0,"Santiago",-70.6505,-33.4402],[0,"Shanghai",121.43456,31.2184],[0,"Singapore",103.85388,1.29498],[0,"Sydney",151.21255,-33.87137],
    [0,"São Paulo",-46.62697,-23.55673],[0,"Tokyo",139.74946,35.68696],[0,"Washington, D.C.",-77.01136,38.90149],[1,"Addis Ababa",38.69806,9.03526],
    [1,"Amsterdam",4.91469,52.35191],[1,"Athens",23.73137,37.98527],[1,"Atlanta",-84.36764,33.73946],[1,"Auckland",174.76303,-36.84806],
    [1,"Baghdad",44.39192,33.34059],[1,"Bangkok",100.5147,13.75194],[1,"Bengaluru",77.55806,12.97194],[1,"Berlin",13.3996,52.52376],
    [1,"Buenos Aires",-58.43251,-34.61071],[1,"Caracas",-66.91898,10.50294],[1,"Casablanca",-7.61831,33.60192],[1,"Chengdu",104.06807,30.67195],
    [1,"Chicago",-87.63524,41.84796],[1,"Dakar",-17.47508,14.71778],[1,"Denver",-104.98596,39.74113],[1,"Dubai",55.28695,25.21491],
    [1,"Geneva",6.14003,46.21001],[1,"Houston",-95.34844,29.74127],[1,"Johannesburg",28.02806,-26.1681],[1,"Kabul",69.18131,34.51864],
    [1,"Kinshasa",15.31303,-4.32778],[1,"Kyiv",30.51468,50.43531],[1,"Lima",-77.05201,-12.04607],[1,"Madrid",-3.6853,40.40197],
    [1,"Manila",120.98027,14.6061],[1,"Melbourne",144.97307,-37.81809],[1,"Miami",-80.22605,25.78956],[1,"Monterrey",-100.33193,25.67194],
    [1,"New Delhi",77.19998,28.60002],[1,"San Francisco",-122.3996,37.78426],[1,"Seoul",126.99778,37.56829],[1,"Stockholm",18.0663,59.32413],
    [1,"Taipei",121.56833,25.03583],[1,"Tashkent",69.26882,41.30383],[1,"Tehran",51.4224,35.67389],[1,"Toronto",-79.38946,43.66465],
    [1,"Vancouver",-123.12359,49.27536],[1,"Vienna",16.36469,48.20196],[1,"Ürümqi",87.57306,43.80696],[1,"Ōsaka",135.50375,34.69109],
    [2,"Abidjan",-4.02021,5.32313],[2,"Accra",-0.21866,5.55198],[2,"Ahmedabad",72.57806,23.032],[2,"Aleppo",37.16807,36.23192],
    [2,"Alexandria",29.94805,31.20197],[2,"Algiers",3.04861,36.76501],[2,"Anchorage",-149.88745,61.214],[2,"Ankara",32.86245,39.92918],
    [2,"Bandung",107.56807,-6.94808],[2,"Baotou",109.82007,40.65415],[2,"Barcelona",2.18142,41.38524],[2,"Belém",-48.48197,-1.44806],
    [2,"Boston",-71.07196,42.33191],[2,"Brasília",-47.918,-15.78139],[2,"Brussels",4.33137,50.83526],[2,"Bucharest",26.098,44.43532],
    [2,"Budapest",19.08138,47.50195],[2,"Cali",-76.50191,3.40191],[2,"Changchun",125.33804,43.86695],[2,"Changsha",112.96805,28.20192],
    [2,"Chattogram",91.79802,22.33194],[2,"Chennai",80.27805,13.09193],[2,"Chongqing",106.59304,29.56692],[2,"Curitiba",-49.32194,-25.41807],
    [2,"Dallas",-96.79469,32.77196],[2,"Damascus",36.29805,33.50198],[2,"Dar es Salaam",39.2664,-6.79807],[2,"Delhi",77.22806,28.67194],
    [2,"Detroit",-83.05133,42.33356],[2,"Dhaka",90.40663,23.72501],[2,"Dongguan",113.75047,23.02154],[2,"Dublin",-6.25698,53.34673],
    [2,"Durban",31.01094,-29.86066],[2,"Edmonton",-113.50193,53.55197],[2,"Fortaleza",-38.58193,-3.74807],[2,"Frankfurt",8.67502,50.09998],
    [2,"Fuzhou",119.2981,26.08194],[2,"Goiânia",-49.30197,-16.71808],[2,"Guadalajara",-103.33198,20.67196],[2,"Guangzhou",113.26179,23.12472],
    [2,"Guayaquil",-79.92199,-2.21809],[2,"Guiyang",106.71809,26.58199],[2,"Hamburg",9.99805,53.55197],[2,"Hangzhou",120.16807,30.25192],
    [2,"Hanoi",105.84807,21.03527],[2,"Harbin",126.64804,45.75193],[2,"Havana",-82.36613,23.1339],[2,"Helsinki",24.93246,60.1638],
    [2,"Hiroshima",132.44097,34.38978],[2,"Ho Chi Minh City",106.70298,10.76212],[2,"Honolulu",-157.8583,21.30343],[2,"Hyderabad",78.47801,17.40193],
    [2,"Jaipur",75.80804,26.92308],[2,"Jeddah",39.21725,21.51883],[2,"Jinan",116.99307,36.67693],[2,"Kano",8.51809,12.00192],
    [2,"Kanpur",80.31805,26.46195],[2,"Karachi",66.98806,24.87194],[2,"Khartoum",32.53223,15.59002],[2,"Kuala Lumpur",101.6887,3.1398],
    [2,"Kunming",102.69744,25.04286],[2,"Kuwait City",47.97635,29.37166],[2,"København",12.56154,55.68051],[2,"Lahore",74.34808,31.56192],
    [2,"Lanzhou",103.79005,36.05797],[2,"Lisbon",-9.14681,38.72467],[2,"Luanda",13.23248,-8.83634],[2,"Makkah",39.81809,21.43197],
    [2,"Maracaibo",-71.66192,10.73192],[2,"Mashhad",59.56805,36.27197],[2,"Medan",98.64809,3.58192],[2,"Medellín",-75.57696,6.27695],
    [2,"Milan",9.20306,45.47192],[2,"Minneapolis",-93.25373,44.98192],[2,"Monrovia",-10.79966,6.31458],[2,"Montréal",-73.58524,45.50194],
    [2,"Munich",11.57305,48.13189],[2,"Nagpur",79.08805,21.17191],[2,"Nanchang",115.87805,28.68194],[2,"Nanjing",118.77803,32.05197],
    [2,"Nanning",108.3181,22.82193],[2,"Naples",14.24307,40.84197],[2,"New Orleans",-90.08837,29.96891],[2,"Oslo",10.74803,59.91864],
    [2,"Patna",85.12809,25.62691],[2,"Perth",115.83805,-31.95307],[2,"Philadelphia",-75.17984,39.94594],[2,"Phoenix",-112.06736,33.44832],
    [2,"Porto Alegre",-51.20196,-30.04807],[2,"Prague",14.42294,50.08697],[2,"Puebla",-98.20374,19.03259],[2,"Pune",73.85189,18.51639],
    [2,"Pyongyang",125.75275,39.02139],[2,"Recife",-34.90877,-8.06053],[2,"Salvador",-38.48193,-12.96803],[2,"San Diego",-117.15088,32.71891],
    [2,"Sanaa",44.20465,15.35668],[2,"Santo Domingo",-69.92974,18.47075],[2,"Sapporo",141.3381,43.07693],[2,"Seattle",-122.31532,47.60042],
    [2,"Shenyeng",123.44803,41.80692],[2,"Shenzhen",114.06115,22.5481],[2,"St. Louis",-90.24193,38.63696],[2,"St. Petersburg",30.31407,59.94096],
    [2,"Surabaya",112.74889,-7.24729],[2,"Surat",72.83809,21.20193],[2,"Taiyuan",112.54311,37.87696],[2,"Tampa",-82.46057,27.94893],
    [2,"Tel Aviv",34.76807,32.08194],[2,"Tianjin",117.19661,39.08277],[2,"Tripoli",13.18001,32.8925],[2,"Warsaw",21.00535,52.23087],
    [2,"Wuhan",114.26807,30.58198],[2,"Xian",108.89305,34.27697],[2,"Yangon",96.16473,16.7853],[2,"Zhengzhou",113.66315,34.75694],
    [2,"Zibo",117.99646,36.82137],[2,"Zürich",8.54806,47.38193],[3,"Abu Dhabi",54.36659,24.46668],[3,"Abuja",7.48951,9.05462],
    [3,"Abéché",20.82998,13.83999],[3,"Acapulco",-99.91598,16.84999],[3,"Adelaide",138.59806,-34.93304],[3,"Aden",45.00949,12.77972],
    [3,"Agadez",7.98281,16.99587],[3,"Alice Springs",133.88003,-23.701],[3,"Almaty",76.91309,43.32694],[3,"Amman",35.93135,31.95197],
    [3,"Amritsar",74.86805,31.64194],[3,"Anadyr",177.475,64.73699],[3,"Antananarivo",47.51468,-18.91469],[3,"Antofagasta",-70.4,-23.64999],
    [3,"Apia",-171.7686,-13.83572],[3,"Archangel",40.54501,64.57496],[3,"Arctic Bay",-85.16662,73.03331],[3,"Asansol",86.98139,23.68528],
    [3,"Ashgabat",58.3833,37.95],[3,"Asmara",38.93332,15.33334],[3,"Asunción",-57.62583,-25.29067],[3,"Atar",-13.04999,20.51664],
    [3,"Bahía Blanca",-62.26502,-38.74003],[3,"Baku",49.86027,40.39722],[3,"Bamako",-8.00198,12.65196],[3,"Bandar Seri Begawan",114.93328,4.88333],
    [3,"Bandjarmasin",114.58008,-3.32999],[3,"Banghazi",20.06478,32.11868],[3,"Bangui",18.55829,4.36664],[3,"Barnaul",83.74501,53.355],
    [3,"Beira",34.87001,-19.82005],[3,"Beirut",35.50776,33.87392],[3,"Belgrade",20.46605,44.82059],[3,"Belmopan",-88.76707,17.25203],
    [3,"Bergen",5.32452,60.391],[3,"Bethel",-161.7558,60.7933],[3,"Bhilai",81.37221,21.21126],[3,"Bhopal",77.40805,23.25193],
    [3,"Bhubaneswar",85.82541,20.27237],[3,"Bishkek",74.58326,42.87503],[3,"Bismarck",-100.78332,46.80832],[3,"Bissau",-15.59836,11.86502],
    [3,"Bloemfontein",26.22991,-29.11999],[3,"Boa Vista",-60.666,2.81609],[3,"Boise",-116.22749,43.60859],[3,"Bratsk",101.61503,56.157],
    [3,"Brazzaville",15.28274,-4.25724],[3,"Brisbane",153.03315,-27.45309],[3,"Buffalo",-78.88195,42.88192],[3,"Bulawayo",28.58,-20.17],
    [3,"Bumba",22.45996,2.18998],[3,"Calgary",-114.08194,51.08494],[3,"Campo Grande",-54.61857,-20.44809],[3,"Canberra",149.12903,-35.28303],
    [3,"Cancún",-86.83001,21.16996],[3,"Cartagena",-75.51634,10.40168],[3,"Caxias",-43.35003,-4.833],[3,"Cayenne",-52.33002,4.93299],
    [3,"Cebu",123.89813,10.32192],[3,"Charlottetown",-63.13132,46.24928],[3,"Cheyenne",-104.81971,41.14001],[3,"Chihuahua",-106.08693,28.64693],
    [3,"Chita",113.465,52.05503],[3,"Chișinău",28.85771,47.00502],[3,"Christchurch",172.63002,-43.53502],[3,"Churchill",-94.16599,58.76599],
    [3,"Cincinnati",-84.45887,39.16383],[3,"Ciudad Guayana",-62.61999,8.37002],[3,"Cleveland",-81.69694,41.47193],[3,"Coimbatore",76.94808,11.00191],
    [3,"Cold Bay",-162.71509,55.2],[3,"Colombo",79.85775,6.93197],[3,"Comodoro Rivadavia",-67.5,-45.87003],[3,"Conakry",-13.68218,9.53347],
    [3,"Concepción",-73.05002,-36.83001],[3,"Cotonou",2.40435,6.36298],[3,"Cruzeiro do Sul",-72.66997,-7.62999],[3,"Cusco",-71.97216,-13.52503],
    [3,"Córdoba",-64.18424,-31.39801],[3,"Darwin",130.85004,-12.42535],[3,"Davao",125.62805,7.11196],[3,"Des Moines",-93.61998,41.57998],
    [3,"Dikson",80.5451,73.50697],[3,"Dili",125.57946,-8.55939],[3,"Djenné",-4.54999,13.89999],[3,"Dongola",30.4833,19.16659],
    [3,"Dushanbe",68.77388,38.56003],[3,"Enugu",7.5,6.45003],[3,"Erdenet",104.11834,49.0533],[3,"Fairbanks",-147.71066,64.83698],
    [3,"Feira de Santana",-38.97001,-12.25002],[3,"Fez",-5.00232,34.05654],[3,"Florianópolis",-48.52197,-27.57804],[3,"Fort Good Hope",-128.63332,66.26661],
    [3,"Fort Severn",-87.64998,55.98334],[3,"Freetown",-13.23616,8.47196],[3,"Gaborone",25.91195,-24.64631],[3,"Georgetown",-58.16703,6.80197],
    [3,"Ghardaia",3.67,32.48999],[3,"Glasgow",-4.2391,55.86227],[3,"Gondar",37.46003,12.61004],[3,"Grootfontein",18.11656,-19.56662],
    [3,"Guatemala City",-90.52891,14.62308],[3,"Guilin",110.27808,25.28194],[3,"Halifax",-63.6,44.65002],[3,"Hami",93.51501,42.82698],
    [3,"Hamilton",-64.78394,32.29419],[3,"Harare",31.04276,-17.81584],[3,"Hargeisa",44.06531,9.56002],[3,"Helena",-112.03529,46.59275],
    [3,"Hobart",147.29503,-42.85001],[3,"Honiara",159.94977,-9.43799],[3,"Hotan",79.92695,37.09971],[3,"Huainan",116.97804,32.63193],
    [3,"Huambo",15.75806,-12.74804],[3,"Hyderabad",68.37304,25.38193],[3,"Ica",-75.72549,-14.06799],[3,"Iloilo",122.54502,10.70504],
    [3,"Iquique",-70.12997,-20.24999],[3,"Irkutsk",104.28387,52.2846],[3,"Isfahan",51.69809,32.70195],[3,"Islamabad",73.08063,33.68937],
    [3,"Jackson",-90.185,32.29881],[3,"Jamshedpur",86.19557,22.78948],[3,"Jerusalem",35.20663,31.77841],[3,"Ji-Paraná",-61.967,-10.83331],
    [3,"Jiayuguan",98.29998,39.82001],[3,"Juneau",-134.40071,58.30339],[3,"Kampala",32.58138,0.31861],[3,"Kandahar",65.69495,31.61002],
    [3,"Kaohsiung",120.2666,22.63331],[3,"Kashgar",75.96993,39.47634],[3,"Kassala",36.39002,15.45997],[3,"Kathmandu",85.3147,27.71864],
    [3,"Kazan",49.1244,55.75189],[3,"Kikwit",18.85,-5.03004],[3,"Kingston",-76.76743,17.97708],[3,"Kodiak",-152.40699,57.79],
    [3,"Kolwezi",25.47244,-10.71672],[3,"Kozhikode",75.76804,11.25238],[3,"Krasnoyarsk",92.86405,56.01593],[3,"La Paz",-68.15193,-16.49603],
    [3,"Las Vegas",-115.15136,36.16476],[3,"Leticia",-69.95526,-4.20121],[3,"Lhasa",91.10001,29.64502],[3,"Libreville",9.45796,0.38539],
    [3,"Lilongwe",33.7833,-13.9833],[3,"Lomé",1.22081,6.13388],[3,"Lubumbashi",27.47807,-11.67808],[3,"Lusaka",28.28138,-15.4147],
    [3,"Luxor",32.65004,25.70002],[3,"Lyon",4.82808,45.77195],[3,"Macapá",-51.05002,0.03301],[3,"Madurai",78.11808,9.92197],
    [3,"Magadan",150.81001,59.57498],[3,"Makassar",119.43008,-5.13801],[3,"Malabo",8.78328,3.75001],[3,"Malé",73.5089,4.17204],
    [3,"Managua",-86.27044,12.15496],[3,"Manaus",-60.00196,-3.09809],[3,"Maputo",32.58722,-25.95333],[3,"Mar del Plata",-57.57998,-38.00002],
    [3,"Marabá",-49.11598,-5.34997],[3,"Maroua",14.3247,10.59557],[3,"Marrakesh",-8.00193,31.63194],[3,"Maseru",27.48327,-29.31667],
    [3,"Matadi",13.45002,-5.81661],[3,"Mazatlán",-106.42,23.2211],[3,"Mbeya",33.43004,-8.89001],[3,"Memphis",-90.02878,35.1447],
    [3,"Mendoza",-68.81856,-32.88138],[3,"Menongue",17.69999,-14.66661],[3,"Milwaukee",-87.91667,43.02961],[3,"Minsk",27.56468,53.90192],
    [3,"Mitú",-70.17361,1.19831],[3,"Mogadishu",45.36473,2.06863],[3,"Mombasa",39.68797,-4.03808],[3,"Montevideo",-56.18682,-34.90538],
    [3,"Multan",71.45306,30.20192],[3,"Murmansk",33.10004,68.96999],[3,"Muscat",58.37831,23.58518],[3,"Mérida",-89.61858,20.96859],
    [3,"N'Djamena",15.0472,12.11504],[3,"N'Délé",20.65304,8.40914],[3,"Nacala",40.71502,-14.51861],[3,"Nagasaki",129.88503,32.76499],
    [3,"Nain",-61.68605,56.54735],[3,"Nashville",-86.78193,36.17192],[3,"Nassau",-77.35004,25.08339],[3,"Naujaat",-86.28293,66.52947],
    [3,"Naypyidaw",96.11667,19.7685],[3,"Newcastle",151.77025,-32.92951],[3,"Niamey",2.11471,13.51865],[3,"Nicosia",33.36664,35.16668],
    [3,"Nizhneyansk",136.06662,71.43333],[3,"Nizhny Novgorod",43.99815,56.33495],[3,"Nome",-165.40637,64.5061],[3,"Norfolk",-76.28001,36.84996],
    [3,"Nouakchott",-15.97534,18.08643],[3,"Novosibirsk",82.9581,55.03191],[3,"Nuku'alofa",-175.22056,-21.13851],[3,"Nur-Sultan",71.42777,51.18113],
    [3,"Nuuk",-51.73266,64.19828],[3,"Nyala",24.88999,12.05997],[3,"Obo",26.50003,5.39999],[3,"Oklahoma City",-97.52063,35.47199],
    [3,"Omaha",-96.00999,41.24],[3,"Oran",-0.62192,35.71195],[3,"Ottawa",-75.70196,45.41864],[3,"Ouagadougou",-1.52667,12.37226],
    [3,"Padang",100.35807,-0.95806],[3,"Palana",159.95002,59.084],[3,"Palembang",104.74808,-2.97809],[3,"Palermo",13.34808,38.12697],
    [3,"Panama City",-79.53498,8.96996],[3,"Paramaribo",-55.16703,5.83503],[3,"Perm",56.24805,58.00191],[3,"Peshawar",71.53306,34.00696],
    [3,"Petropavlovsk-Kamchatsky",158.62302,53.06199],[3,"Phnom Penh",104.91469,11.55198],[3,"Pierre",-100.35055,44.36834],[3,"Pingxiang",113.8481,27.62195],
    [3,"Pittsburgh",-80.00193,40.43194],[3,"Point Hope",-166.80802,68.34773],[3,"Port Elizabeth",25.59808,-33.96809],[3,"Port Moresby",147.1925,-9.46471],
    [3,"Port Sudan",37.21643,19.61579],[3,"Port Vila",168.31664,-17.73335],[3,"Port-Gentil",8.78002,-0.72002],[3,"Port-au-Prince",-72.33798,18.54297],
    [3,"Portland",-122.68194,45.52197],[3,"Posadas",-55.88511,-27.35783],[3,"Praia",-23.51669,14.9167],[3,"Pretoria",28.22748,-25.70498],
    [3,"Prince Rupert",-130.32999,54.31667],[3,"Prudhoe Bay",-148.66936,70.29218],[3,"Puerto Deseado",-65.89997,-47.75002],[3,"Puerto Montt",-72.92998,-41.46999],
    [3,"Punta Arenas",-70.94,-53.16499],[3,"Qaraghandy",73.11501,49.88498],[3,"Qiqihar",123.98805,47.34692],[3,"Quito",-78.502,-0.21304],
    [3,"Québec",-71.24561,46.83997],[3,"Rabat",-6.83641,34.02531],[3,"Raleigh",-78.64704,35.7727],[3,"Regina",-104.61701,50.45003],
    [3,"Resolute",-94.90001,74.68333],[3,"Reykjavík",-21.93655,64.14346],[3,"Riberalta",-66.10001,-10.98301],[3,"Riga",24.09997,56.95002],
    [3,"Río Gallegos",-69.21659,-51.6333],[3,"Sabha",14.43332,27.03327],[3,"Sacramento",-121.47198,38.57697],[3,"Salt Lake City",-111.932,40.77696],
    [3,"Samara",50.14935,53.19695],[3,"Samarkand",66.945,39.67002],[3,"San Antonio",-98.49269,29.41985],[3,"San Cristóbal",-72.24997,7.77],
    [3,"San Jose",-121.88818,37.33094],[3,"San José",-84.07881,9.93037],[3,"San Juan",-66.12998,18.44002],[3,"San Salvador",-89.21558,13.70328],
    [3,"Santa Cruz",-63.22794,-17.75197],[3,"Santa Fe",-105.93724,35.68693],[3,"Santarém",-54.69998,-2.43325],[3,"Sarajevo",18.383,43.85002],
    [3,"Saskatoon",-106.66998,52.17003],[3,"Semarang",110.41807,-6.96467],[3,"Sevastopol",33.52439,44.60392],[3,"Seville",-5.98001,37.40501],
    [3,"Shantou",116.66808,23.37195],[3,"Shiraz",52.56806,29.63191],[3,"Sofia",23.31471,42.6853],[3,"Sokoto",5.24003,13.06002],
    [3,"St. John's",-52.68101,47.58499],[3,"Stanley",-57.84997,-51.70001],[3,"Sucre",-65.25952,-19.04097],[3,"Surgut",73.42502,61.25994],
    [3,"Suva",178.44171,-18.13302],[3,"São Tomé",6.72965,0.33747],[3,"Tacna",-70.25001,-18.0],[3,"Tallinn",24.72804,59.43388],
    [3,"Tamanrasset",5.5228,22.785],[3,"Tampico",-97.87001,22.30002],[3,"Tarakan",117.63302,3.30002],[3,"Tbilisi",44.78885,41.72696],
    [3,"Tegucigalpa",-87.21948,14.10399],[3,"Thessaloniki",22.88305,40.69805],[3,"Thimphu",89.63901,27.47299],[3,"Thunder Bay",-89.27497,48.44615],
    [3,"Tijuana",-117.08194,32.50196],[3,"Tiksi",128.83497,71.62689],[3,"Timbuktu",-3.0166,16.76658],[3,"Tirana",19.81888,41.32754],
    [3,"Tomsk",84.97501,56.49499],[3,"Townsville",146.77,-19.24995],[3,"Tromsø",18.99203,69.63508],[3,"Trondheim",10.41667,63.41666],
    [3,"Trujillo",-79.01997,-8.12003],[3,"Tunis",10.17968,36.80278],[3,"Tuxtla Gutiérrez",-93.15001,16.75],[3,"Ufa",56.03809,54.79192],
    [3,"Ulaanbaatar",106.91467,47.91862],[3,"Utqiaġvik",-156.78858,71.29057],[3,"Valdez",-146.34829,61.136],[3,"Valdivia",-73.23311,-39.82165],
    [3,"Valencia",-67.98197,10.23193],[3,"Valencia",-0.40196,39.48696],[3,"Valletta",14.51471,35.89973],[3,"Valparaíso",-71.61703,-33.04774],
    [3,"Varanasi",82.99809,25.33194],[3,"Veracruz",-96.15998,19.17734],[3,"Victoria",-123.35,48.43328],[3,"Victoria",55.44999,-4.61663],
    [3,"Vientiane",102.59998,17.96669],[3,"Vilhena",-60.1166,-12.7166],[3,"Vilnius",25.31664,54.68337],[3,"Vishakhapatnam",83.21985,17.6829],
    [3,"Vladivostok",131.91003,43.13002],[3,"Volgograd",44.49802,48.71196],[3,"Wau",27.98996,7.69998],[3,"Wellington",174.7772,-41.29207],
    [3,"Whitehorse",-135.04998,60.71672],[3,"Windhoek",17.08355,-22.57001],[3,"Winnipeg",-97.16599,49.88299],[3,"Xining",101.76806,36.62194],
    [3,"Yakutsk",129.73502,62.03496],[3,"Yamoussoukro",-5.2755,6.81838],[3,"Yaoundé",11.5147,3.86865],[3,"Yekaterinburg",60.59801,56.85198],
    [3,"Yellowknife",-114.39698,62.44201],[3,"Yerevan",44.51161,40.1831],[3,"Yinchuan",106.27109,38.46992],[3,"Zagreb",16.0,45.80001],
    [3,"Zanzibar",39.20003,-6.16],[3,"Zinder",8.98332,13.8],[4,"Abakan",91.445,53.70369],[4,"Adana",35.31806,36.99694],
    [4,"Agra",78.01308,27.17237],[4,"Ahvaz",48.71807,31.28193],[4,"Akola",77.01002,20.70999],[4,"Al Jawf",23.28999,24.19998],
    [4,"Al-Ubayyid",30.2167,13.18329],[4,"Albany",117.8916,-35.01695],[4,"Albuquerque",-106.64133,35.10498],[4,"Aldan",125.38939,58.603],
    [4,"Aligarh",78.05984,27.89416],[4,"Allahabad",81.83806,25.45694],[4,"Alta Floresta",-55.90998,-9.90003],[4,"Altay",88.11663,47.8666],
    [4,"Alvorada",-49.082,-12.47],[4,"Amaravati",80.52432,16.53366],[4,"Amarillo",-101.83,35.22998],[4,"Ambarchik",162.3336,69.65101],
    [4,"Ambon",128.20002,-3.71669],[4,"Andijan",72.33997,40.79],[4,"Angarsk",103.92,52.56001],[4,"Ankang",109.02,32.67998],
    [4,"Annaba",7.75998,36.92001],[4,"Anshan",122.93809,41.11697],[4,"Antsiranana",49.31153,-12.2765],[4,"Aqtobe",57.16999,50.28002],
    [4,"Arequipa",-71.53196,-16.41805],[4,"Arica",-70.28998,-18.50002],[4,"Armidale",151.66748,-30.51231],[4,"Arusha",36.67,-3.36002],
    [4,"Arviat",-94.05861,61.10859],[4,"Assab",42.72999,13.01002],[4,"Astrakhan",48.05499,46.34866],[4,"Aswan",32.89891,24.08751],
    [4,"Asyut",31.17995,27.18998],[4,"Atakpamé",1.12002,7.53004],[4,"Atyrau",51.92002,47.11269],[4,"Augusta",-69.77999,44.31056],
    [4,"Aurangabad",75.32895,19.86169],[4,"Austin",-97.74472,30.2689],[4,"Ayoun el Atrous",-9.61666,16.66659],[4,"Baguio",120.56994,16.42999],
    [4,"Bahir Dar",37.38329,11.60005],[4,"Balikpapan",116.83002,-1.25002],[4,"Baltimore",-76.61458,39.28152],[4,"Bambari",20.6672,5.76196],
    [4,"Bamenda",10.15002,5.95998],[4,"Banda Aceh",95.32001,5.54998],[4,"Bandar Lampung",105.26805,-5.42807],[4,"Bandar-e-Abbas",56.27213,27.20406],
    [4,"Bandundu",17.37996,-3.30999],[4,"Banjul",-16.5917,13.45388],[4,"Baoshan",99.15001,25.11998],[4,"Bariloche",-71.3,-41.14996],
    [4,"Barranquilla",-74.80191,10.96193],[4,"Barreiras",-45.0,-12.14],[4,"Basra",47.81161,30.51547],[4,"Basseterre",-62.71701,17.30203],
    [4,"Batagay",134.63503,67.65599],[4,"Baton Rouge",-91.14016,30.45795],[4,"Battambang",103.20005,13.10001],[4,"Bei'an",126.5286,48.24626],
    [4,"Belfast",-5.92818,54.59425],[4,"Belo Horizonte",-43.91695,-19.91308],[4,"Bendigo",144.28002,-36.75999],[4,"Benguela",13.40723,-12.57826],
    [4,"Benin City",5.61806,6.34242],[4,"Berbera",45.01642,10.43555],[4,"Bern",7.46698,46.91668],[4,"Bhagalpur",86.98,25.23],
    [4,"Bilbao",-2.92999,43.24998],[4,"Billings",-108.54,45.7883],[4,"Birmingham",-1.92194,52.47692],[4,"Blagoveshchensk",127.53334,50.26661],
    [4,"Blantyre",34.98995,-15.79001],[4,"Blenheim",173.95496,-41.51352],[4,"Bobo Dioulasso",-4.28998,11.17998],[4,"Bordeaux",-0.59696,44.85196],
    [4,"Bose",106.61333,23.89972],[4,"Bouaké",-5.03001,7.68998],[4,"Brandon",-99.94998,49.83328],[4,"Bratislava",17.11698,48.15002],
    [4,"Brest",23.69999,52.09998],[4,"Bridgeport",-73.20191,41.18192],[4,"Bridgetown",-59.61653,13.102],[4,"Broken Hill",141.43311,-31.94995],
    [4,"Broome",122.23077,-17.96177],[4,"Bryansk",34.42998,53.25999],[4,"Bujumbura",29.36001,-3.37609],[4,"Bukachacha",116.91662,52.98334],
    [4,"Bukhara",64.43001,39.78001],[4,"Bur Said",32.29001,31.25999],[4,"Burlington",-73.21247,44.4758],[4,"Bursa",29.06805,40.20193],
    [4,"Busan",129.0081,35.097],[4,"Busselton",115.34866,-33.65641],[4,"Butembo",29.28001,0.13],[4,"Cairns",145.76333,-16.88784],
    [4,"Cambridge Bay",-105.03332,69.11696],[4,"Campeche",-90.49999,19.82999],[4,"Campinas",-47.05589,-22.9079],[4,"Casper",-106.32324,42.84687],
    [4,"Castries",-60.99287,14.00788],[4,"Catania",15.08,37.49997],[4,"Caxias do Sul",-51.17004,-29.17999],[4,"Chandigarh",76.77806,30.72194],
    [4,"Charleston",-81.63273,38.34974],[4,"Chelyabinsk",61.43672,55.15694],[4,"Chesterfield Inlet",-90.70008,63.33829],[4,"Chiang Mai",98.98005,18.79997],
    [4,"Chifeng",118.94804,42.27196],[4,"Chimbote",-78.57,-9.07],[4,"Chitungwiza",31.1,-18.0],[4,"Choibalsan",114.50602,48.06659],
    [4,"Chokurdakh",147.89458,70.61831],[4,"Ciudad del Este",-54.61606,-25.5167],[4,"Coihaique",-72.07,-45.57],[4,"Colima",-103.72001,19.22997],
    [4,"Colorado Springs",-104.79199,38.86296],[4,"Columbia",-81.03126,33.99686],[4,"Colíder",-55.45058,-10.81729],[4,"Constantine",6.59995,36.35999],
    [4,"Constanța",28.60997,44.20266],[4,"Copiapó",-70.32995,-27.37178],[4,"Corpus Christi",-97.40189,27.74281],[4,"Corumbá",-57.65001,-19.01601],
    [4,"Cottica",-54.23329,3.85001],[4,"Cuenca",-78.99999,-2.89999],[4,"Cuiabá",-56.08693,-15.56766],[4,"Culiacán",-107.38191,24.83194],
    [4,"Cuttack",85.88994,20.47],[4,"Córdoba",-4.77,37.88],[4,"Da Nang",108.24997,16.06004],[4,"Daejeon",127.42308,36.33749],
    [4,"Dalandzadgad",104.44028,43.58355],[4,"Dalian",121.62789,38.92478],[4,"Dalnegorsk",135.51725,44.53722],[4,"Daqing",124.99806,46.5819],
    [4,"David",-82.43332,8.43332],[4,"Dawson City",-139.41667,64.06664],[4,"Devonport",146.3311,-41.19267],[4,"Dhanbad",86.41804,23.80234],
    [4,"Dire Dawa",41.86002,9.59],[4,"Dispur",91.76664,26.14402],[4,"Djibouti",43.148,11.59501],[4,"Dnipro",34.99808,48.48192],
    [4,"Dodoma",35.75,-6.18331],[4,"Doha",51.53297,25.28656],[4,"Donetsk",37.82803,48.00195],[4,"Douala",9.70805,4.06236],
    [4,"Dresden",13.75,51.04997],[4,"Dubbo",148.59733,-32.25996],[4,"Dulan",98.2666,36.16659],[4,"Dund-Us",91.63326,48.01664],
    [4,"Dunedin",170.49102,-45.88542],[4,"Dunhuang",94.66201,40.14268],[4,"Durazno",-56.51005,-33.41002],[4,"East London",27.87002,-32.97004],
    [4,"Ebolowa",11.15001,2.90001],[4,"Ekibastuz",75.31994,51.72998],[4,"El Calafate",-72.30002,-50.33332],[4,"El Faiyum",30.83997,29.31003],
    [4,"El Paso",-106.51194,31.78193],[4,"Eldoret",35.26998,0.52001],[4,"Elko",-115.76199,40.83251],[4,"Eureka",-124.15037,40.79304],
    [4,"Fargo",-96.78943,46.87723],[4,"Faridabad",77.31472,28.43528],[4,"Fianarantsoa",47.08326,-21.43333],[4,"Flagstaff",-111.65051,35.1981],
    [4,"Florence",11.25,43.78],[4,"Formosa",-58.18282,-26.17283],[4,"Fort McMurray",-111.38331,56.73332],[4,"Fort Smith",-111.88334,60.00002],
    [4,"Fort St. John",-120.83328,56.24999],[4,"Franceville",13.58329,-1.6333],[4,"Francistown",27.50002,-21.17004],[4,"Freeport",-78.70001,26.53328],
    [4,"Fresno",-119.77298,36.74772],[4,"Ft. Worth",-97.34004,32.73998],[4,"Fukuoka",130.40807,33.59696],[4,"Gao",-0.05001,16.26659],
    [4,"Garoua",13.39002,9.30001],[4,"Gaza City",34.44502,31.53],[4,"Gdańsk",18.64004,54.35997],[4,"Gejiu",103.15008,23.37998],
    [4,"Geneina",22.44001,13.45002],[4,"General Santos",125.17473,6.11083],[4,"George",22.45004,-33.95003],[4,"George Town",100.32937,5.41361],
    [4,"Geraldton",114.59997,-28.76663],[4,"Ghaziabad",77.40645,28.66233],[4,"Gold Coast",153.44825,-28.0815],[4,"Golmud",94.88335,36.41663],
    [4,"Goma",29.22179,-1.6788],[4,"Goroka",145.38548,-6.08331],[4,"Gorontalo",123.07005,0.54998],[4,"Great Falls",-111.29999,47.50029],
    [4,"Griffith",146.04002,-34.29001],[4,"Grozny",45.6987,43.31869],[4,"Guaymas",-110.88999,27.93001],[4,"Gujranwala",74.18308,32.16237],
    [4,"Gulu",32.28003,2.78],[4,"Guwahati",91.76805,26.16196],[4,"Gwalior",78.1692,26.20003],[4,"Gwangju",126.90849,35.17291],
    [4,"Hailar",119.70002,49.19998],[4,"Haiphong",106.67815,20.83195],[4,"Hakodate",140.73998,41.79498],[4,"Hamadan",48.51501,34.79603],
    [4,"Hamilton",175.28958,-37.77827],[4,"Hammerfest",23.688,70.66128],[4,"Handan",114.47803,36.58192],[4,"Hefei",117.27807,31.85198],
    [4,"Hengyang",112.58807,26.88197],[4,"Herat",62.16999,34.33001],[4,"Hermosillo",-110.95406,29.09888],[4,"Hilo",-155.08154,19.70564],
    [4,"Hohhot",111.65805,40.82192],[4,"Houma",111.21,35.61998],[4,"Huaiyin",119.06597,33.58517],[4,"Huancayo",-75.20002,-12.08],
    [4,"Hubballi",75.12307,15.36192],[4,"Iași",27.57495,47.16835],[4,"Ibadan",3.92804,7.38197],[4,"Igloolik",-81.79359,69.25653],
    [4,"Incheon",126.64029,37.47809],[4,"Indianapolis",-86.17199,39.75193],[4,"Indore",75.86308,22.71701],[4,"International Falls",-93.41085,48.60113],
    [4,"Iqaluit",-68.50019,63.75046],[4,"Iquitos",-73.25001,-3.75002],[4,"Jabalpur",79.95311,23.177],[4,"Jacksonville",-81.67193,30.33197],
    [4,"Jammu",74.84479,32.71373],[4,"Jayapura",140.69998,-2.53299],[4,"Jiamusi",130.34807,46.83197],[4,"Jilin",126.5481,43.85192],
    [4,"Jinxi",120.82803,40.75229],[4,"Jixi",130.96809,45.30191],[4,"Jodhpur",73.01483,26.29371],[4,"Juba",31.58003,4.82998],
    [4,"Jullundur",75.56707,31.33687],[4,"Kabwe",28.44998,-14.44001],[4,"Kaduna",7.43805,10.52196],[4,"Kalaburagi",76.82,17.34996],
    [4,"Kalemie",29.20002,-5.9333],[4,"Kalgoorlie",121.46002,-30.7354],[4,"Kaliningrad",20.49734,54.70001],[4,"Kananga",22.39807,-5.8881],
    [4,"Kandy",80.67,7.27998],[4,"Kankan",-9.31001,10.39],[4,"Kansas City",-94.60604,39.10903],[4,"Kaolack",-16.10001,14.14997],
    [4,"Karratha",116.87001,-20.73038],[4,"Kasongo",26.66002,-4.45003],[4,"Katherine",132.26659,-14.46663],[4,"Kayes",-11.44001,14.44998],
    [4,"Kayes",13.28001,-4.18002],[4,"Kaédi",-13.49999,16.15001],[4,"Kemerovo",86.08998,55.33997],[4,"Khabarovsk",135.12001,48.45499],
    [4,"Kharkiv",36.24808,50.00193],[4,"Khatanga",102.465,72.04114],[4,"Khulna",89.55805,22.84193],[4,"Kigali",30.05859,-1.95164],
    [4,"Kingstown",-61.22024,13.15576],[4,"Kirkuk",44.39227,35.47224],[4,"Kirov",49.66998,58.59005],[4,"Kisangani",25.22,0.52001],
    [4,"Kitwe",28.22002,-12.81003],[4,"Knoxville",-83.92003,35.97001],[4,"Kochi",76.22197,10.01695],[4,"Kolhapur",74.22001,16.7],
    [4,"Konya",32.47306,37.87696],[4,"Kota",75.83305,25.18194],[4,"Kraków",19.95807,50.06193],[4,"Krasnodar",39.00004,45.01998],
    [4,"Kristiansand",7.97498,58.14562],[4,"Kuching",110.33,1.52997],[4,"Kugluktuk",-115.12535,67.79866],[4,"Kupang",123.58299,-10.17867],
    [4,"Kushiro",144.37469,42.97496],[4,"Kuujjuaq",-68.4,58.10001],[4,"Kuujjuarapik",-77.76583,55.28149],[4,"Kyoto",135.74805,35.03194],
    [4,"Kyzyl",94.38307,51.7067],[4,"Kōchi",133.53752,33.56243],[4,"La Paz",-110.32,24.13996],[4,"La Serena",-71.24998,-29.9],
    [4,"Laayoune",-13.20001,27.14998],[4,"Labrador City",-66.91587,52.94143],[4,"Lae",146.99004,-6.73299],[4,"Laoag",120.59361,18.19885],
    [4,"Laredo",-99.50722,27.50614],[4,"Larkana",68.20678,27.56177],[4,"Las Palmas",-15.43,28.09998],[4,"Le Havre",0.10497,49.50497],
    [4,"Leh",77.57229,34.16156],[4,"Lensk",114.94703,60.72527],[4,"León",-101.70198,21.15193],[4,"Limón",-83.03334,10.00002],
    [4,"Linyi",118.32803,35.08194],[4,"Liupanshui",104.83139,26.59638],[4,"Livingstone",25.86001,-17.86001],[4,"Ljubljana",14.51497,46.05529],
    [4,"Los Angeles",-72.34692,-37.47974],[4,"Lubango",13.49002,-14.91001],[4,"Lucknow",80.91305,26.85699],[4,"Ludhiana",75.87031,30.92971],
    [4,"Luleå",22.15838,65.59664],[4,"Lviv",24.02999,49.83498],[4,"Lüderitz",15.15943,-26.648],[4,"Maceió",-35.73192,-9.61805],
    [4,"Magnitogorsk",58.98001,53.42269],[4,"Mahajanga",46.34502,-15.67001],[4,"Mahalapye",26.82001,-23.1],[4,"Maiduguri",13.15807,11.85191],
    [4,"Makurdi",8.53001,7.72998],[4,"Malakal",31.65599,9.5369],[4,"Malang",112.60807,-7.97805],[4,"Malanje",16.34003,-9.54],
    [4,"Malmö",13.02306,55.59942],[4,"Manama",50.58305,26.23614],[4,"Manchester",-2.24869,53.47532],[4,"Mandalay",96.08308,21.97193],
    [4,"Mandurah",115.74706,-32.52348],[4,"Mangaluru",74.84999,12.90002],[4,"Manizales",-75.52,5.05999],[4,"Manukau",174.88497,-36.99997],
    [4,"Marseille",5.37306,43.29192],[4,"Mary",61.83332,37.60002],[4,"Matamoros",-97.5,25.87998],[4,"Mazar-i-Sharif",67.10003,36.69999],
    [4,"Mbabane",31.13333,-26.31665],[4,"Mbandaka",18.26001,0.04004],[4,"Mbuji-Mayi",23.59805,-6.14808],[4,"Medina",39.57806,24.50193],
    [4,"Meerut",77.69805,29.00236],[4,"Mekele",39.46998,13.49999],[4,"Meru",37.64002,0.05998],[4,"Mexicali",-115.48196,32.65193],
    [4,"Mianyang",104.68999,31.46483],[4,"Middelburg",25.00999,-31.5],[4,"Minot",-101.29582,48.23249],[4,"Mirny",113.96135,62.54002],
    [4,"Misrata",15.1,32.37997],[4,"Missoula",-113.99305,46.87224],[4,"Miyazaki",131.41838,31.91824],[4,"Montes Claros",-43.86002,-16.72003],
    [4,"Montgomery",-86.27919,32.3616],[4,"Moradabad",78.75484,28.84374],[4,"Morogoro",37.66002,-6.82001],[4,"Mosul",43.14306,36.34695],
    [4,"Moundou",16.09002,8.54998],[4,"Mount Isa",139.49003,-20.72386],[4,"Moçâmedes",12.16002,-15.19004],[4,"Mt. Hagen",144.21682,-5.86322],
    [4,"Mufulira",28.25997,-12.55],[4,"Mwanza",32.93002,-2.52001],[4,"Mysuru",76.65807,12.31193],[4,"Mzuzu",34.01998,-11.45999],
    [4,"Mérida",-71.18252,8.56952],[4,"Nagano",138.17001,36.65],[4,"Nagoya",136.91305,35.15694],[4,"Naha",127.67297,26.20717],
    [4,"Najaf",44.33537,32.00033],[4,"Nakhon Ratchasima",102.10001,15.00003],[4,"Nalchik",43.61795,43.49811],[4,"Nampula",39.29304,-15.13604],
    [4,"Nanchong",106.12805,30.78238],[4,"Nanded",77.30834,19.19726],[4,"Nanyang",112.52807,33.00235],[4,"Napier",176.92645,-39.49],
    [4,"Narsarsuaq",-45.41662,61.16659],[4,"Nasik",73.77804,20.00237],[4,"Natal",-35.24195,-5.77808],[4,"Neijiang",105.04807,29.58232],
    [4,"Neuquén",-68.05999,-38.95004],[4,"Niamey",7.0964,13.49164],[4,"Ningbo",121.54809,29.88192],[4,"Nizhny Tagil",59.97498,57.92002],
    [4,"Nogales",-110.945,31.305],[4,"Norilsk",88.22499,69.34002],[4,"North Bay",-79.44999,46.3],[4,"Nouadhibou",-17.05602,20.9],
    [4,"Novokuznetsk",87.11498,53.75001],[4,"Nuevo Laredo",-99.55001,27.49999],[4,"Nukus",59.61501,42.47],[4,"Nzérékoré",-8.82999,7.76],
    [4,"Oaxaca",-96.66995,17.08269],[4,"Odessa",30.70806,46.49196],[4,"Ogbomosho",4.23804,8.13195],[4,"Okha",142.94785,53.5739],
    [4,"Okhotsk",143.21704,59.383],[4,"Olympia",-122.89943,47.03804],[4,"Omdurman",32.48002,15.61668],[4,"Omsk",73.39801,54.99193],
    [4,"Orange",149.09998,-33.28],[4,"Orenburg",55.11001,51.77998],[4,"Orlando",-81.38198,28.51192],[4,"Oskemen",82.61495,49.99003],
    [4,"Oujda",-1.90997,34.69001],[4,"Pago Pago",-170.70665,-14.27661],[4,"Papeete",-149.56667,-17.53336],[4,"Parakou",2.62004,9.34001],
    [4,"Parepare",119.63331,-4.01667],[4,"Pasto",-77.28111,1.21361],[4,"Pavlodar",76.95002,52.3],[4,"Peace River",-117.28329,56.23332],
    [4,"Pelotas",-52.33002,-31.75001],[4,"Pemba",40.53235,-12.98305],[4,"Penza",44.99998,53.18002],[4,"Petrolina",-40.50997,-9.38001],
    [4,"Petrozavodsk",34.36122,61.78132],[4,"Piura",-80.62997,-5.21003],[4,"Podgorica",19.26631,42.46597],[4,"Pointe-Noire",11.88004,-4.77001],
    [4,"Ponta Delgada",-25.66658,37.7483],[4,"Ponta Grossa",-50.16005,-25.09001],[4,"Port Harcourt",7.00805,4.81195],[4,"Port Hedland",118.60603,-20.3104],
    [4,"Port Lincoln",135.86658,-34.73324],[4,"Port Louis",57.49999,-20.16664],[4,"Port-of-Spain",-61.51703,10.652],[4,"Portland",141.59,-38.34],
    [4,"Porto Velho",-63.90001,-8.75002],[4,"Porto-Novo",2.61663,6.48331],[4,"Pristina",21.16598,42.66671],[4,"Pskov",28.32994,57.83],
    [4,"Pucallpa",-74.535,-8.36891],[4,"Puducherry",79.83,11.93499],[4,"Puerto Ayacucho",-67.62361,5.6639],[4,"Putrajaya",101.69504,2.93251],
    [4,"Qaanaaq",-69.22964,77.46655],[4,"Qingdao",120.32806,36.09193],[4,"Quanzhou",118.57804,24.90196],[4,"Quelimane",36.88999,-17.88001],
    [4,"Quetta",67.02305,30.22195],[4,"Quetzaltenango",-91.52001,14.82996],[4,"Qyzylorda",65.46499,44.80002],[4,"Raba",118.76664,-8.44999],
    [4,"Rabaul",152.14343,-4.20549],[4,"Raipur",81.63306,21.23694],[4,"Rajkot",70.79806,22.31197],[4,"Rajshahi",88.60307,24.37693],
    [4,"Ranchi",85.32808,23.37195],[4,"Rawson",-65.09999,-43.30001],[4,"Reno",-119.82001,39.52998],[4,"Ribeirão Preto",-47.82999,-21.17004],
    [4,"Richmond",-77.45193,37.55197],[4,"Rio Branco",-67.80001,-9.96659],[4,"Rochester",-77.6219,43.17237],[4,"Rockhampton",150.52,-23.36391],
    [4,"Rosario",-60.66825,-32.94918],[4,"Roseau",-61.38701,15.30102],[4,"Rostov",39.71071,47.23659],[4,"Rovaniemi",25.71594,66.50003],
    [4,"Rudniy",63.13004,52.9527],[4,"Ryazan",39.71999,54.61996],[4,"Safi",-9.23999,32.31998],[4,"Saharanpur",77.55004,29.97002],
    [4,"Saint George's",-61.74164,12.05263],[4,"Saint John's",-61.85003,17.11804],[4,"Sakata",139.85006,38.92004],[4,"Salem",-123.0239,44.92807],
    [4,"Salem",78.17813,11.67194],[4,"Salta",-65.41664,-24.78336],[4,"Samsun",36.34366,41.28],[4,"San Bernardino",-117.30198,34.12233],
    [4,"San Juan",-68.51999,-31.55003],[4,"San Luis Potosí",-101.00194,22.17192],[4,"Santa Barbara",-119.71662,34.4108],[4,"Santa Cruz",-90.35,-0.53331],
    [4,"Santa Fe",-60.69,-31.62387],[4,"Santa Rosa",-64.29999,-36.62],[4,"Santiago",-70.67001,19.50001],[4,"Santiago de Cuba",-75.82133,20.02502],
    [4,"Saratov",46.02805,51.58194],[4,"Sault Ste. Marie",-84.34528,46.49526],[4,"Savannah",-81.10999,32.02111],[4,"Semey",80.27504,50.435],
    [4,"Sendai",140.86967,38.26844],[4,"Serowe",26.71004,-22.39002],[4,"Shache",77.25,38.42614],[4,"Shaoguan",113.57998,24.79997],
    [4,"Shijiazhuang",114.47803,38.05196],[4,"Shizuishan",106.76903,39.23328],[4,"Sholapur",75.89806,17.67235],[4,"Shreveport",-93.77002,32.50002],
    [4,"Shymkent",69.59502,42.32001],[4,"Siem Reap",103.85003,13.36664],[4,"Sinuiju",124.42128,40.08586],[4,"Sioux Falls",-96.73,43.54999],
    [4,"Sisimiut",-53.66661,66.95001],[4,"Sitka",-135.32755,57.0604],[4,"Sittwe",92.88,20.14],[4,"Skopje",21.43346,42.00001],
    [4,"Smolensk",32.04734,54.78269],[4,"Sochi",39.72997,43.59001],[4,"Sorocaba",-47.46998,-23.49],[4,"Sousse",10.62503,35.82999],
    [4,"Spokane",-117.41995,47.67],[4,"Springbok",17.88329,-29.66673],[4,"Sri Jayawardenepura Kotte",79.94999,6.9],[4,"Srinagar",74.82831,34.06947],
    [4,"St. Paul",-93.08498,44.94399],[4,"St.-Denis",55.44808,-20.87889],[4,"Stavropol",41.98001,45.05],[4,"Suez",32.54994,30.00498],
    [4,"Sundsvall",17.31666,62.40005],[4,"Surakarta",110.82501,-7.56498],[4,"Surat Thani",99.34013,9.1501],[4,"Suzhou",116.97694,33.63806],
    [4,"Suzhou",120.61807,31.30242],[4,"Sydney",-60.17998,46.06611],[4,"Syracuse",-76.15001,43.04999],[4,"São Luís",-44.26794,-2.51404],
    [4,"Ségou",-6.26002,13.43999],[4,"Tabriz",46.2993,38.08824],[4,"Tabuk",36.55497,28.38384],[4,"Tahoua",5.25993,14.89998],
    [4,"Taichung",120.68167,24.15208],[4,"Taizz",44.03747,13.6064],[4,"Tallahassee",-84.28003,30.44999],[4,"Taloyoak",-93.53332,69.53331],
    [4,"Tampere",23.75001,61.50001],[4,"Tanjung Pandan",107.65001,-2.75003],[4,"Taraz",71.36499,42.89998],[4,"Tarija",-64.74999,-21.51668],
    [4,"Teresina",-42.78196,-5.09305],[4,"Ternate",127.36302,0.79296],[4,"Tete",33.58001,-16.17003],[4,"The Hague",4.26996,52.08004],
    [4,"Thiruvananthapuram",76.92519,8.51552],[4,"Thompson",-97.86662,55.74994],[4,"Tianshui",105.91804,34.60196],[4,"Timmins",-81.33331,48.46659],
    [4,"Tiruchirappalli",78.68751,10.80054],[4,"Tmassa",15.80001,26.36664],[4,"Toliara",43.68998,-23.35683],[4,"Tongliao",122.26805,43.6219],
    [4,"Topeka",-95.66998,39.05],[4,"Torreón",-103.42195,25.572],[4,"Trinidad",-64.89998,-14.83337],[4,"Tucson",-110.89193,32.20694],
    [4,"Tucumán",-65.21857,-26.81405],[4,"Tulsa",-95.93002,36.12],[4,"Tver",35.88999,56.85998],[4,"Tyumen",65.52999,57.14001],
    [4,"Türkmenabat",63.58004,39.11],[4,"Türkmenbaşy",52.96968,40.02305],[4,"Uberlândia",-48.27998,-18.9],[4,"Ugolnye Kopi",177.7,64.73329],
    [4,"Ulan Hot",122.08003,46.08002],[4,"Ulan-Ude",107.625,51.82499],[4,"Ulyanovsk",48.41001,54.32998],[4,"Upernavik",-56.14167,72.70937],
    [4,"Upington",21.23001,-28.46003],[4,"Ust-Ilimsk",102.63331,57.98996],[4,"Ust-Nera",143.19998,64.56659],[4,"Vaasa",21.60001,63.09998],
    [4,"Vadodara",73.17807,22.31197],[4,"Vancouver",-122.63999,45.6303],[4,"Venice",12.335,45.43866],[4,"Vigo",-8.73,42.22002],
    [4,"Vijayawada",80.62806,16.52191],[4,"Vila Velha",-40.29023,-20.33805],[4,"Vitória da Conquista",-40.84,-14.85001],[4,"Vologda",39.91998,59.20999],
    [4,"Vorkuta",64.00998,67.5],[4,"Voronezh",39.18684,51.66539],[4,"Walvis Bay",14.50531,-22.95753],[4,"Wangaratta",146.3,-36.36002],
    [4,"Warri",5.76,5.51996],[4,"Welkom",26.72999,-27.96999],[4,"Wenzhou",120.64815,28.02193],[4,"Whyalla",137.56141,-33.02503],
    [4,"Wilmington",-77.94502,34.22552],[4,"Windorah",142.6502,-25.43324],[4,"Wonsan",127.43082,39.16049],[4,"Worcester",19.43994,-33.64003],
    [4,"Wuwei",102.64101,37.92801],[4,"Wuxi",120.29804,31.58194],[4,"Wuzhou",111.32002,23.48003],[4,"Xai-Xai",33.64,-25.03998],
    [4,"Xiamen",118.07807,24.45194],[4,"Xichang",102.3,27.88002],[4,"Xigaze",88.88335,29.25001],[4,"Xuzhou",117.17807,34.28196],
    [4,"Yantai",121.39808,37.53235],[4,"Yaroslavl",39.87001,57.61998],[4,"Yazd",54.37,31.92005],[4,"Yining",81.35001,43.90002],
    [4,"Yueyang",113.09807,29.382],[4,"Yulin",109.73329,38.28331],[4,"Yulin",110.14806,22.63192],[4,"Yuzhno Sakhalinsk",142.74001,46.96497],
    [4,"Zamboanga",122.07809,6.92192],[4,"Zaozhuang",117.56808,34.88195],[4,"Zhangye",100.45003,38.92999],[4,"Zhanjiang",110.37808,21.20193],
    [4,"Zhigansk",123.37112,66.76971],[4,"Zhytomyr",28.66217,50.24558],[4,"Zuwara",12.07915,32.93441],[4,"İzmir",27.14985,38.4381],
    [5,"New Taipei",121.465,25.01278],[6,"Aguascalientes",-102.29236,21.88141],[6,"Albany",-73.75755,42.65374],[6,"Andorra",1.52659,42.51075],
    [6,"Antwerpen",4.41307,51.22232],[6,"Anyang",114.34807,36.08193],[6,"Bacolod",122.98168,10.63169],[6,"Barquisimeto",-69.30191,10.05194],
    [6,"Bengbu",117.32809,32.95194],[6,"Benoni",28.32799,-26.14764],[6,"Benxi",123.74806,41.33233],[6,"Birmingham",-86.825,33.53001],
    [6,"Bogor",106.74806,-6.56806],[6,"Bucaramanga",-73.12783,7.13204],[6,"Cagayan de Oro",124.6853,8.45084],[6,"Callao",-77.13497,-12.07003],
    [6,"Can Tho",105.77002,10.04999],[6,"Cardiff",-3.1676,51.48262],[6,"Carson City",-119.7664,39.16385],[6,"Changde",111.6781,29.03194],
    [6,"Changzhou",119.96803,31.78193],[6,"Charlotte",-80.83198,35.20694],[6,"Chico",-121.8364,39.72862],[6,"Ciudad Juárez",-106.49199,31.69232],
    [6,"Cochabamba",-66.16998,-17.41001],[6,"Cologne",6.94806,50.93195],[6,"Columbus",-82.99196,39.98192],[6,"Daegu",128.60503,35.86874],
    [6,"Dandong",124.39164,40.14555],[6,"Datong",113.29805,40.08197],[6,"Faisalabad",73.10805,31.41193],[6,"Foshan",113.11358,23.01048],
    [6,"Funafuti",179.21665,-8.51665],[6,"Fushun",123.86805,41.86733],[6,"Ganzhou",114.95003,25.91998],[6,"Gaziantep",37.38305,37.07693],
    [6,"Genoa",8.93004,44.40999],[6,"Giza",31.19002,30.00999],[6,"Haikou",110.32003,20.05],[6,"Hartford",-72.68191,41.77197],
    [6,"Heze",115.4481,35.23193],[6,"Homs",36.71808,34.7319],[6,"Huaibei",116.74808,33.95231],[6,"Hue",107.58004,16.46999],
    [6,"Huzhou",120.09805,30.87232],[6,"Irbil",44.00668,36.18099],[6,"Jianmen",113.15806,30.652],[6,"Jiaozuo",113.25955,35.20069],
    [6,"Jiaxing",120.74804,30.77235],[6,"Jinhua",119.65,29.12004],[6,"Jining",116.54809,35.40236],[6,"Jinzhou",121.09809,41.12232],
    [6,"Johor Bahru",103.72809,1.48197],[6,"Joinville",-48.8419,-26.31801],[6,"João Pessoa",-34.87802,-7.09919],[6,"Kaifeng",114.35482,34.79381],
    [6,"Kelang",101.44706,3.04328],[6,"Kumasi",-1.63196,6.69194],[6,"Kōbe",135.16998,34.67999],[6,"Leeds",-1.55135,53.79002],
    [6,"Leshan",103.7314,29.56904],[6,"Lille",3.07806,50.65192],[6,"Liuzhou",109.41353,24.32078],[6,"Long Beach",-118.20034,33.77702],
    [6,"Louisville",-85.75065,38.22696],[6,"Luan",116.47807,31.75229],[6,"Luoyang",112.44447,34.64377],[6,"Luxembourg",6.13,49.61166],
    [6,"Luzhou",105.37807,28.88193],[6,"Majuro",171.38,7.103],[6,"Maracay",-67.59775,10.24883],[6,"Melekeok",134.62655,7.4874],
    [6,"Monaco",7.40691,43.73965],[6,"Moroni",43.24024,-11.70416],[6,"Mudangiang",129.58807,44.57696],[6,"Nampo",125.45049,38.76887],
    [6,"Nantong",120.92459,31.98227],[6,"Natal",-60.26995,-6.98383],[6,"Newcastle",-1.61163,54.98974],[6,"Nice",7.26308,43.71696],
    [6,"Oakland",-122.27804,37.80472],[6,"Palikir",158.14997,6.91664],[6,"Porto",-8.62195,41.15195],[6,"Providence",-71.41693,41.82305],
    [6,"Qinhuangdao",119.61808,39.93231],[6,"Qom",50.94806,34.65196],[6,"Querétaro",-100.38667,20.5777],[6,"Rawalpindi",73.0675,33.591],
    [6,"Rotterdam",4.47803,51.92191],[6,"Saidu",72.34999,34.75003],[6,"Santos",-46.3285,-23.96184],[6,"Shangqiu",115.64961,34.41294],
    [6,"Stuttgart",9.2,48.77998],[6,"Suining",105.53139,30.53528],[6,"Suwon",127.00895,37.25973],[6,"Taian",117.11813,36.20194],
    [6,"Tainan",120.20004,23.0],[6,"Tangshan",118.19243,39.62628],[6,"Tarawa",173.01757,1.33819],[6,"Turin",7.66801,45.07233],
    [6,"Ulsan",129.31501,35.54868],[6,"Vereeniging",27.95804,-26.64766],[6,"Vila Velha",-51.21665,3.21666],[6,"Virginia Beach",-75.98027,36.85516],
    [6,"Vitória",-40.35394,-20.33204],[6,"Wanzhou",108.40004,30.81999],[6,"Warangal",79.57999,18.01],[6,"Weifang",119.15563,36.70229],
    [6,"West Palm Beach",-80.12362,26.74502],[6,"Xiangyang",112.1281,32.02194],[6,"Xiantao",113.4381,30.37235],[6,"Xianyang",108.71278,34.3475],
    [6,"Xinxiang",113.90893,35.30157],[6,"Xinyang",114.06803,32.13232],[6,"Xinyu",114.92803,27.80197],[6,"Xuanzhou",118.75333,30.95445],
    [6,"Yibin",104.56809,28.77193],[6,"Yichang",111.27807,30.70192],[6,"Yichun",114.39805,27.83528],[6,"Yiyang",112.32809,28.60236],
    [6,"Yokohama",139.60202,35.43066],[6,"Yongzhou",111.60913,26.41792],[6,"Zaria",7.70806,11.08193],[6,"Zhangjiakou",114.85203,40.80526],
    [6,"Zhenjiang",119.43048,32.17573],[6,"Zhuhai",113.56583,22.27889],[6,"Zhuzhou",113.14809,27.83194],[7,"Aba",7.34998,5.1004],
    [7,"Ad Nabk",36.7333,34.01703],[7,"Al Qunaytirah",35.82359,33.12566],[7,"As Suwayda",36.56659,32.70042],[7,"Bandar Lampung",105.30002,-5.4496],
    [7,"Baoding",115.4689,38.85834],[7,"Basel",7.59002,47.58039],[7,"Bekasi",106.97232,-6.21726],[7,"Bergamo",9.66999,45.7004],
    [7,"Bologna",11.34002,44.50042],[7,"Bolzano",11.36002,46.50043],[7,"Bucheon",126.78111,37.50084],[7,"Cilacap",109.0154,-7.71882],
    [7,"Dammam",50.09772,26.43014],[7,"Dijon",5.03002,47.3304],[7,"Düsseldorf",6.77999,51.22037],[7,"Ferrara",11.60993,44.85043],
    [7,"Fort Lauderdale",-80.14178,26.13606],[7,"Goyang",126.8353,37.65468],[7,"Grenoble",5.72,45.18038],[7,"Haifa",34.97808,32.82236],
    [7,"Hamamatsu",137.73272,34.71807],[7,"Haora",88.31852,22.5847],[7,"Hechi",108.083,24.69525],[7,"Ikare",5.76,7.53043],
    [7,"Irvine",-117.82995,33.68041],[7,"Karaj",50.96806,35.8023],[7,"Katowice",19.02002,50.26038],[7,"Kitakyūshū",130.82002,33.8704],
    [7,"Lausanne",6.65002,46.53043],[7,"Lugano",8.96668,46.00038],[7,"Luzern",8.28,47.05042],[7,"Maanshan",118.48515,31.67256],
    [7,"Mannheim",8.47002,49.50037],[7,"Maoming",110.87002,21.9204],[7,"Modesto",-120.98999,37.65541],[7,"Mulhouse",7.34998,47.75041],
    [7,"Nablus",35.25443,32.22148],[7,"Nazareth",35.29551,32.70398],[7,"Novo Hamburgo",-51.13999,-29.70962],[7,"Parma",10.32003,44.81043],
    [7,"Quezon City",121.02997,14.65043],[7,"Ravenna",12.22002,44.42037],[7,"Rizhao",119.45001,35.43038],[7,"Salerno",14.76994,40.6804],
    [7,"San Marino",12.44177,43.9361],[7,"Shangrao",117.97,28.47039],[7,"Shuyang",118.77336,34.12987],[7,"Songnam",127.13583,37.44056],
    [7,"Stockton",-121.28974,37.95813],[7,"Tarsus",34.87998,36.92039],[7,"Toluca",-99.65318,19.28931],[7,"Trento",11.11998,46.08043],
    [7,"Vaduz",9.51667,47.13372],[7,"Verona",10.99002,45.44039],[7,"Xiangtan",112.90002,27.85043],[7,"Yangjiang",111.97,21.85041],
    [7,"Yuba City",-121.61577,39.14103],[7,"Zahlé",35.90415,33.85012],[7,"Zhangzhou",117.67002,24.52038],[7,"Zhongli",121.21678,24.96503],
    [7,"Zigong",104.77806,29.40195],[8,"Abbottabad",73.1995,34.1495],[8,"Al Khalil",35.09557,31.54059],[8,"Annecy",6.11667,45.89997],
    [8,"As Salt",35.72721,32.03919],[8,"Az Zarqa",36.10001,32.06999],[8,"Besançon",6.03001,47.23],[8,"Biel",7.25004,47.16659],
    [8,"Changwon",128.58356,35.2191],[8,"Chur",9.50003,46.85002],[8,"Como",9.08,45.81001],[8,"Douma",36.39999,33.58334],
    [8,"Duisburg",6.75002,51.42997],[8,"Essen",7.01661,51.45],[8,"Irbid",35.85,32.54999],[8,"Kalyan",73.16017,19.25023],
    [8,"Kawasaki",139.705,35.52999],[8,"Mesa",-111.82097,33.4148],[8,"Modena",10.92,44.65002],[8,"Nezahualcoyotl",-99.02999,19.41002],
    [8,"Niterói",-43.10583,-22.88253],[8,"Okayama",133.91709,34.67203],[8,"Olinda",-34.84995,-7.99999],[8,"Saida",35.36879,33.56303],
    [8,"Sharjah",55.40648,25.37138],[8,"Sheffield",-1.5,53.36668],[8,"Treviso",12.24002,45.67001],[8,"Vatican City",12.45339,41.90328],
    [8,"Xinyi",118.35003,34.38001],[8,"Yangquan",113.57001,37.86997],[8,"Zhucheng",119.38009,35.98996],[9,"Duhok",43.0,36.8667],
    [10,"Aarau",8.034,47.39],[10,"Al Mafraq",36.2333,32.2833],[10,"An Nabk",37.3333,31.3333],[10,"Aosta",7.315,45.737],
    [10,"B'abda",35.5333,33.8333],[10,"Bellinzona",9.02,46.197],[10,"Dar'a",36.105,32.625],[10,"Delémont",7.345,47.37],
    [10,"Fribourg",7.15,46.8],[10,"Glarus",9.0667,47.05],[10,"Liestal",7.737,47.483],[10,"Nabatiye et Tahta",35.45,33.3833],
    [10,"Neuchâtel",6.923,46.999],[10,"Ramallah",35.20621,31.90294],[10,"Ramla",34.8667,31.9167],[10,"Sarnen",8.243,46.899],
    [10,"Sion",7.354,46.239],[10,"Solothurn",7.537,47.212],[10,"Stans",8.3833,46.95],[10,"Zug",8.487,47.179]
  ];
  return {init,render,layout,detail};
})();
