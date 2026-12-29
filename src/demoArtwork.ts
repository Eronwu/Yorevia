// Original, deterministic paper landscapes for the offline example. No network or user media.
type Palette=[string,string,string,string,string,string,string];
const alpine:Palette=['#76999f','#f6e9c5','#fff2c7','#a1b3a6','#5d8177','#244d48','#162f2d'];
const lake:Palette=['#6596a3','#eedcb3','#fff3cc','#9eb2af','#588286','#2d5356','#153e46'];
const dusk:Palette=['#bd8290','#ffd491','#ffefb6','#c08978','#966668','#593e53','#332f40'];
const coast:Palette=['#4b809f','#efe5c7','#fff2c1','#869fa3','#407b8c','#215069','#162f45'];
const autumn:Palette=['#a7b5ac','#f6dcaf','#ffefce','#bfaa81','#ab7449','#604b36','#343a2f'];
const night:Palette=['#283652','#b38a83','#ffe4a8','#5d5870','#3a475f','#222f46','#192334'];

export function landscape(id:string):string{
  const i=Number(id.replace(/\D/g,''))||1;
  const town=[3,8,11,12].includes(i);
  const sea=[6,7].includes(i);
  const valley=[1,9].includes(i);
  const palette=i===8||i===10?night:i===3||i===11?dusk:sea?coast:
    i===4||i===9?autumn:i===1?alpine:lake;
  const [sky,haze,light,far,mid,deep,ink]=palette;
  let seed=97*i+4;
  const random=()=>{seed=(seed*16807)%2147483647;return seed/2147483647;};
  const range=(lo:number,hi:number)=>Math.round(lo+(hi-lo)*random());
  const repeat=(n:number,fn:(j:number)=>string)=>Array.from({length:n},(_,j)=>fn(j)).join('');
  const path=(color:string,d:string)=>`<path fill="${color}" d="${d}"/>`;
  const rect=(x:number,y:number,w:number,h:number,color:string)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${color}"/>`;
  const use=(symbol:string,x:number,y:number,scale:number,color:string)=>
    `<use href="#${symbol}" transform="translate(${x},${y}) scale(${scale.toFixed(2)})" fill="${color}"/>`;
  const circle=(x:number,y:number,r:number,color:string)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${color}"/>`;
  function rangeLine(base:number,amplitude:number,color:string) {
    const phase=random()*6;
    let y=base;
    const points=repeat(61,j=>{
      y=base+Math.sin(j*.13+phase)*amplitude+Math.sin(j*.32+phase)*amplitude*.28+range(-7,7);
      return `L${j*16} ${Math.round(y)}`;
    });
    return path(color,`M0 660${points}V660Z`);
  }
  const sunX=town?i===11?673:260:i===2?326:i===9?280:685;
  const sunY=town?203:i===2?184:124;
  const defs=`<defs>
    <linearGradient id="sky" x2="0" y2="1"><stop stop-color="${sky}"/><stop offset=".66" stop-color="${haze}"/></linearGradient>
    <linearGradient id="water" x2="0" y2="1"><stop stop-color="${far}"/><stop offset="1" stop-color="${mid}"/></linearGradient>
    <filter id="grain" x="0" y="0" width="1" height="1"><feTurbulence type="fractalNoise" baseFrequency=".58" numOctaves="2" seed="${i}"/><feColorMatrix type="saturate" values="0"/></filter>
    <path id="pine" d="M-2 0L-2 -22L-25 -18L-15 -27L-23 -26L-10 -40L-19 -36L-8 -53L-14 -51L-5 -66L-10 -63L0 -98L10 -67L6 -70L17 -50L9 -53L20 -37L13 -38L27 -22L18 -24L27 -16L2 -21L2 0Z"/>
    <path id="bird" d="M0 0Q8 -6 18 1Q25 -8 37 -7Q26 -4 19 6Q9 0 0 0Z"/>
    <g id="house"><path fill="#f6dca9" d="M0 0V-31L23 -55L54 -32V0Z"/>
      <path d="M48 0V-37H95V0ZM9 -10V-23H19V-10ZM29 0V-25H41V0Z"/>
      <path fill="#a15734" d="M-6 -29L22 -57H79L101 -30H46L23 -51L1 -29Z"/>
      <path fill="#ffdd85" d="M57 -12V-23H65V-12ZM76 -12V-23H84V-12Z"/></g>
  </defs>`;
  const clouds=`<g fill="${light}" opacity=".33">${repeat(13,()=>{
    const x=range(-220,905),y=range(40,250),w=range(65,290);
    return `<path d="M${x} ${y}q${w/3} -9 ${w} -6q-${w/2} 8 -${w} 6"/>`;
  })}</g>`;
  let scene=rect(0,0,960,660,'url(#sky)')+circle(sunX,sunY,town?68:48,light)+clouds;
  if(palette===night)scene+=repeat(60,()=>circle(range(0,959),range(0,165),random()*1.6,light));
  scene+=rangeLine(274,62,far);
  if(i===1){
    scene+=path('#66848a','M0 370L145 215L209 257L364 87L398 139L419 132L540 265L634 201L751 284L852 171L960 269V458H0Z');
    scene+=path('#3f6369','M363 88L398 139L419 132L540 265L620 329L384 255L417 253L356 185Z');
    scene+=path('#f3eada','M245 218L364 87L398 139L419 132L481 202L420 161L404 166L366 133L357 176L336 163L297 209L300 188ZM770 261L852 171L917 231L859 198L855 220L835 201L798 246L804 230Z');
  }
  scene+=rangeLine(345,48,mid);
  scene+=repeat(4,j=>use('bird',sunX+(town?-210:74)+j*34,sunY+range(-28,30),.42+random()*.54,deep));
  if(valley){
    scene+=path(deep,'M0 274Q272 327 559 464L960 402V660H0Z');
    scene+=path('#a5aa6b','M0 503Q510 495 960 314V660H0Z');
    scene+=repeat(65,j=>use('pine',j*16,Math.round(323+j*2.5+Math.sin(j*.11)*36),.26+random()*.6,deep));
    scene+=path('#ccac60','M0 459Q427 343 960 576V660H0Z');
    scene+=path('#f4ddb0','M428 660C314 552 731 536 605 451C777 534 470 562 582 660Z');
    scene+=repeat(9,j=>use('pine',200+j*22,502,1.1+random()*1.25,deep));
    scene+=use('house',346,515,1.47,ink)+use('house',230,514,.8,ink);
    scene+=path(deep,'M620 660Q714 538 960 514V660ZM0 519Q141 518 371 660H0Z');
    scene+=repeat(15,()=>use('pine',range(-10,175),range(555,660),1+random()*3.3,ink));
    scene+=repeat(16,()=>use('pine',range(805,990),range(550,670),.8+random()*2.2,deep));
  }else if(town){
    const houses=(y:number,count:number,color:string,scale:number)=>repeat(count,j=>
      use('house',j*1000/count-40,y+range(-33,40),scale+random()*.2,color));
    scene+=houses(418,15,mid,.81);
    const tower=i===11?310:671;
    scene+=`<g transform="translate(${tower} 388)">${rect(-35,-151,70,220,deep)}
      ${rect(-35,-151,32,219,'#d99169')}${path(ink,'M-48 -146L0 -257L48 -146Z')}
      ${rect(-3,-283,5,58,ink)}${circle(0,-109,16,light)}
      ${path(ink,'M-2 -120H1V-108L11 -102L9 -99L-2 -106Z')}</g>`;
    scene+=path(mid,'M0 451Q451 363 960 449V660H0Z')+houses(490,10,deep,1.22);
    scene+=path(deep,'M0 462H960V660H0Z')+houses(590,7,ink,1.77);
    scene+=path(ink,'M0 603L179 486L420 640L520 601L561 611L767 459L960 584V660H0Z');
    scene+=rect(801,455,35,108,ink)+rect(818,408,10,101,ink);
    scene+=`<path d="M0 248Q451 543 960 318M0 228Q575 494 960 276" stroke="${ink}" opacity=".64" stroke-width="3" fill="none"/>`;
  }else{
    scene+=path(deep,'M0 306Q155 318 285 371L381 393L0 410ZM960 310Q843 325 815 353L704 395L960 416Z');
    scene+=rect(0,394,960,266,'url(#water)');
    scene+=`<g opacity=".4">${repeat(55,()=>rect(range(-40,940),range(396,658),range(30,160),range(1,3),light))}</g>`;
    scene+=`<g opacity=".56">${repeat(29,()=>rect(sunX+range(-84,30),range(401,620),range(18,118),range(1,4),light))}</g>`;
    if(sea){
      scene+=path(deep,'M0 319L237 301L312 388L347 420L417 438L0 477Z');
      scene+=`<g transform="translate(178 324)">${path(light,'M-33 0L-14 -142H14L33 0Z')}
        ${path('#b15039','M-24 -61L-19 -100H19L24 -61ZM-29 -164L0 -192L29 -164Z')}
        ${rect(-22,-163,44,23,ink)}${rect(-14,-159,28,13,light)}</g>`;
    }
    scene+=`<g transform="translate(${sea?657:573},${sea?510:474}) scale(${i===10?.58:1})">
      ${path(ink,'M-81 0H83L54 21H-62ZM-7 -2L-5 -174H-3V-2Z')}
      ${path(light,'M-11 -164L-12 -9H-76Q-26 -92 -11 -164ZM2 -143Q66 -60 71 -9H2Z')}
      ${path('#a45b43','M-4 -176H40L-4 -160Z')}
      ${path(deep,'M-42 27H59L10 33H-14ZM-32 40H45L26 44H-39Z')}</g>`;
    scene+=path(ink,'M0 590L95 552L183 584L326 655L467 660H0ZM960 507L889 542L767 640L628 660H960Z');
    scene+=repeat(8,()=>use('pine',range(851,994),range(540,682),1.8+random()*3.2,ink));
    if(i===4||i===7)scene+=path(ink,'M0 0H960V660H0ZM112 597H848V266C848 -14 112 -14 112 266Z')+rect(468,45,26,578,ink);
  }
  const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="990" viewBox="0 0 960 660">
    ${defs}${scene}<rect width="960" height="660" opacity=".115" filter="url(#grain)"/></svg>`;
  return 'data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg);
}
