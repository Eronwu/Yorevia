import type {Asset,Graph,Person,Story,Summary,Timeline} from './types.js';

// All demo views derive their counts and links from the same fictional records.
const demoRecords:[string,string|null,string,Asset['kind'],number[],string?][]=[
  ['demo1','2023-10-14','山间的午后','photo',[0,1,2]],
  ['demo2','2023-10-14','湖畔，风慢了下来','photo',[0,3]],
  ['demo11','2023-10-13','晚霞落在远处的屋顶','photo',[0,1]],
  ['demo3','2023-06-03','久别后的见面','photo',[0,1,4]],
  ['demo12','2023-06-03','小城的夏天','photo',[1,4]],
  ['demo4','2020-09-18','从那一扇窗看出去','photo',[2,5]],
  ['demo5','2020-09-18','秋天的来信','note',[],'桂花开了，又到了给你写信的时候。沿着河堤走了一小段，桥下的船把云影分成两半。'],
  ['demo6','2016-07-22','海边，我们没有赶时间','photo',[0,2,3]],
  ['demo7','2016-07-21','旅途上的一小段','video',[]],
  ['demo8','2012-06-16','散场之前，再走一段','photo',[0,1,4,5]],
  ['demo9','2008-04-05','小时候的那条路','photo',[0,3]],
  ['demo10',null,'一张还没有日期的照片','photo',[3,4]]
];
const demoPeople:Person[]=['林遥','陈知夏','周舟','许南','何云','苏禾'].map((name,i)=>({
  id:`person${i}`,name,description:'虚构演示人物',count:0,first_seen:null,last_seen:null,face_id:null
}));
const demoStories:Story[]=[
  {id:'story1',title:'有些见面，不必从头说起',body:'多年之后，我们又坐在了同一张桌旁。\n\n知夏带了一本旧相册。翻到最后一张，我们才想起，那年夏天说好要再来一次。窗外正好下着一样的雨。',happened_at:'2023-06-03',asset_ids:['demo3','demo12'],person_ids:['person0','person1','person4']},
  {id:'story2',title:'去山里过一个周末',body:'那天我们没订返程票。走到湖边，谁也没再提起时间。',happened_at:'2023-10-14',asset_ids:['demo1','demo2'],person_ids:['person0','person1','person2']},
  {id:'story3',title:'夏日的慢车',body:'火车沿着海岸线开了好久，座位底下有一袋没吃完的橘子。',happened_at:'2016-07-22',asset_ids:['demo6'],person_ids:['person0','person3']}
].sort((a,b)=>b.happened_at.localeCompare(a.happened_at));
const demoRelations:Graph['relationships']=[
  {id:'r1',a:'person0',b:'person1',label:'大学同学',start_date:'2011-09-01',end_date:'2015-06-30'},
  {id:'r2',a:'person0',b:'person3',label:'家人',start_date:null,end_date:null},
  {id:'r3',a:'person0',b:'person5',label:'摄影社伙伴',start_date:'2012-03-20',end_date:null}
];
const demoAssets=demoRecords.map(([id,captured_at,title,kind,ids,note])=>({
  id,captured_at,title,kind,date_source:captured_at?'exif':'unknown',thumb:kind==='note'?null:id,available:1,
  excerpt:note,people_count:ids.length,story_count:demoStories.filter(s=>s.asset_ids.includes(id)).length,
  people:ids.map(i=>demoPeople[i]!)
}));
export const demoSummary:Summary={
  path:'示例资料 · 不读取本地文件',assets:demoAssets.length,has_local_photos:false,
  people:demoPeople.length,stories:demoStories.length,years:['2023','2020','2016','2012','2008'],unknown_dates:1,sources:[]
};

function demoDates(records:typeof demoAssets) {
  const dates=records.flatMap(a=>a.captured_at?[a.captured_at]:[]).sort();
  return {count:records.length,first_seen:dates[0]??null,last_seen:dates.at(-1)??null};
}

function demoTimeline(records:typeof demoAssets,p:Record<string,unknown>):Timeline {
  const query=String(p.query??'').trim().toLowerCase();
  const direction=p.order==='oldest'?1:-1;
  const filtered=records.filter(a=>{
    if(p.kind&&p.kind!=='all'&&a.kind!==p.kind)return false;
    if(p.stories==='linked'&&!a.story_count||p.stories==='unlinked'&&a.story_count)return false;
    if(Array.isArray(p.asset_ids)&&!p.asset_ids.includes(a.id))return false;
    if([p.person_id,p.with_person_id].some(id=>id&&!a.people.some(person=>person.id===id)))return false;
    return !query||[a.title,a.excerpt,...demoStories.filter(s=>s.asset_ids.includes(a.id)).flatMap(s=>[s.title,s.body])]
      .some(text=>text?.toLowerCase().includes(query));
  }).sort((a,b)=>Number(!a.captured_at)-Number(!b.captured_at)||
    direction*(a.captured_at??'').localeCompare(b.captured_at??'')||a.id.localeCompare(b.id));
  const totals=new Map<string,number>();
  const matches=filtered.filter(a=>{
    const key=a.captured_at?.slice(0,7)??'unknown';
    totals.set(key,(totals.get(key)??0)+1);
    return !p.month||p.month==='all'||key===p.month;
  });
  const offset=Number(p.offset??0),limit=Number(p.limit??60);
  return {items:matches.slice(offset,offset+limit),offset,limit,total:matches.length,
    months:[...totals].map(([month,count])=>({month,count}))};
}

export async function demoCall<T>(method:string,p:Record<string,unknown>):Promise<T>{
  let result:unknown;
  const year=String(p.year??'all');
  const records=demoAssets.filter(a=>year==='all'||(year==='unknown'?!a.captured_at:a.captured_at?.startsWith(year)));
  const nodes=demoPeople.map(person=>({...person,...demoDates(records.filter(a=>a.people.includes(person)))}))
    .filter(person=>person.count>0).sort((a,b)=>b.count-a.count);
  if(method==='status')result={version:'0.1.1-alpha.1',vault:demoSummary,models:{installed:false,missing:[],engine:'演示模式'},telemetry:false};
  else if(method==='summary')result=demoSummary;
  else if(method==='timeline')result=demoTimeline(records,p);
  else if(method==='people')result=nodes;
  else if(method==='graph'){
    const focus=p.auto_focus&&!nodes.some(n=>n.id===p.focus_id)?nodes[0]?.id:p.focus_id;
    const relevant=(a:string,b:string)=>!focus||focus===a||focus===b;
    const edges:Graph['edges']=[];
    for(const a of demoPeople)for(const b of demoPeople) {
      if(a.id>=b.id||!relevant(a.id,b.id))continue;
      const shared=records.filter(item=>item.people.includes(a)&&item.people.includes(b));
      if(shared.length)edges.push({a:a.id,b:b.id,...demoDates(shared)});
    }
    const relationships=demoRelations.filter(r=>relevant(r.a,r.b)&&(year==='all'||year==='unknown'||
      ((!r.start_date||r.start_date.slice(0,4)<=year)&&(!r.end_date||r.end_date.slice(0,4)>=year))));
    result={nodes,edges,relationships} satisfies Graph;
  }else if(method==='stories')result=demoStories.filter(s=>!p.story_id||s.id===p.story_id).map(s=>({...s,cover_id:s.asset_ids[0]}));
  else if(method==='image')result={data:landscape(String(p.asset_id))};
  else if(method==='asset.detail'){
    const item=demoAssets.find(a=>a.id===p.asset_id)!;
    result={...item,note_text:item.excerpt??'',faces:item.people.map(person=>({name:person.name,person_id:person.id})),
      stories:demoStories.filter(s=>s.asset_ids.includes(item.id)),locations:[]};
  }else if(method==='person.faces')result={items:[],total:0};
  else throw new Error('虚构示例 · 只读');
  return result as T;
}

export function landscape(id:string):string{
  const i=Number(id.replace(/\D/g,''))||1;
  const palettes=[['#d9d3ba','#8c9c89','#485e54','#c6a07f'],['#d5dce0','#8fa5aa','#4e747b','#d7b596'],['#e4d8bf','#9eaa84','#64765a','#bc866a']];
  const c=palettes[i%palettes.length]!;
  const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="840" height="620" viewBox="0 0 840 620"><defs><filter id="grain"><feTurbulence type="fractalNoise" baseFrequency=".6" numOctaves="3" stitchTiles="stitch"/><feColorMatrix type="saturate" values="0"/><feComponentTransfer><feFuncA type="linear" slope=".10"/></feComponentTransfer></filter><linearGradient id="sky" x2="0" y2="1"><stop stop-color="${c[0]}"/><stop offset="1" stop-color="#ebe4d3"/></linearGradient></defs><rect width="840" height="620" fill="url(#sky)"/><circle cx="${600-i*25}" cy="120" r="45" fill="#f1e9cf"/><path d="M0 350 L130 190 220 280 380 120 560 320 710 190 840 300V620H0" fill="${c[1]}"/><path d="M0 470 Q150 280 300 400T560 390T840 370V620H0" fill="${c[2]}"/><path d="M0 490Q220 410 420 490T840 460V620H0" fill="${c[0]}"/>${i%2?`<path d="M440 620Q350 540 480 485" fill="none" stroke="${c[3]}" stroke-width="42"/><rect x="170" y="330" width="100" height="130" fill="${c[3]}"/><path d="M155 332L218 275L283 332" fill="#555e50"/><rect x="205" y="380" width="28" height="80" fill="#53534c"/>`:`<path d="M0 520Q200 470 400 530T840 500" stroke="#f0ebdc" stroke-width="3" fill="none"/><path d="M380 515h90l-20 18h-55z" fill="${c[2]}"/><path d="M425 511V455l45 56z" fill="#ede5ce"/>`}<rect width="840" height="620" filter="url(#grain)" opacity=".55"/></svg>`;
  return 'data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg);
}
