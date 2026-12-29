import {setPreference} from '../dist/i18n.js';
setPreference('zh-CN');
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {escapeHTML,dateLabel,dateEvidence,groupAssets,graphPositions} from '../dist/domain.js';
test('untrusted text never becomes active HTML',()=>assert.equal(escapeHTML('<img onerror="x">&'), '&lt;img onerror=&quot;x&quot;&gt;&amp;'));
test('unknown dates are explicit',()=>assert.equal(dateLabel(null),'时间待确认'));
test('filename inference is labelled',()=>assert.equal(dateEvidence('filename'),'文件名推测'));
test('calendar date is not timezone shifted',()=>assert.equal(dateLabel('2014-01-01T00:10:00'),'2014 年 1 月 1 日'));
test('grouping preserves undated material',()=>assert.equal(groupAssets([{captured_at:null},{captured_at:null}])[0][1].length,2));
test('graph layout handles zero and one node',()=>{assert.deepEqual(graphPositions(0),[]);assert.deepEqual(graphPositions(1),[{x:480,y:290}]);});
test('graph layout stays within canvas',()=>{for(const p of graphPositions(24))assert.ok(p.x>=0&&p.x<=960&&p.y>=0&&p.y<=580);});

test('Baidu modal drains old queued close and repeated opening does not strand status',async()=>{
  const calls=[];
  globalThis.window={__TAURI__:{core:{invoke:async(_cmd,args)=>{calls.push(args.method);return {connected:false};}}}};
  globalThis.location={search:''};
  const {showBaidu}=await import('../dist/baidu.js');
  class Dialog extends EventTarget{
    open=true;innerHTML='';form={};input={value:''};
    close(){if(!this.open)return;this.open=false;setTimeout(()=>this.dispatchEvent(new Event('close')),0);}
    showModal(){this.open=true;}
    querySelector(selector){return selector==='form'?this.form:this.input;}
  }
  const modal=new Dialog();
  const fail=()=>assert.fail('unexpected error');
  await Promise.all([showBaidu(modal,async()=>{},fail),showBaidu(modal,async()=>{},fail)]);
  await new Promise(resolve=>setTimeout(resolve,5));
  assert.ok(modal.open);
  assert.match(modal.innerHTML,/Access Token/);
  assert.doesNotMatch(modal.innerHTML,/正在检查连接/);
  assert.deepEqual(calls,['baidu.status']);
  modal.close();await new Promise(resolve=>setTimeout(resolve,5));
  await showBaidu(modal,async()=>{},fail);
  assert.match(modal.innerHTML,/Access Token/);
  modal.close();await new Promise(resolve=>setTimeout(resolve,5));
});

test('Baidu OAuth closing during start cancels the late attempt without displaying a code',async()=>{
  const calls=[];let finish;let login;
  globalThis.document={createElement:tag=>({append(){},before(){},set textContent(value){if(value==='使用百度账号授权（测试版）')login=this;}})};
  globalThis.window={__TAURI__:{core:{invoke:async(_cmd,args)=>{
    calls.push(args);
    if(args.method==='baidu.status')return {connected:false,oauth_available:true};
    if(args.method==='baidu.auth.start')return new Promise(resolve=>finish=resolve);
    return {ok:true};
  }}}};
  globalThis.location={search:''};
  const {showBaidu}=await import('../dist/baidu.js');
  class Dialog extends EventTarget{
    open=false;innerHTML='';form={before(){}};input={value:''};
    close(){if(!this.open)return;this.open=false;setTimeout(()=>this.dispatchEvent(new Event('close')),0);}
    showModal(){this.open=true;}
    querySelector(selector){return selector==='form'?this.form:this.input;}
  }
  const modal=new Dialog();await showBaidu(modal,async()=>{},()=>assert.fail());
  assert.ok(login);login.onclick();
  assert.ok(finish);modal.close();await new Promise(resolve=>setTimeout(resolve,5));
  finish({user_code:'TEST1234',verification_url:'https://openapi.baidu.com/device',interval:5,browser_opened:true});
  await new Promise(resolve=>setTimeout(resolve,5));
  assert.doesNotMatch(modal.innerHTML,/TEST1234/);
  assert.ok(calls.some(c=>c.method==='baidu.auth.cancel'));
  assert.ok(!calls.some(c=>c.method==='baidu.auth.poll'));
});

import {demoCall} from '../dist/demo.js';
import {freshFilters,timelineParams,timelineGrid} from '../dist/timeline.js';
test('pagination keeps the exact same filters and asks for facets only once',()=>{
  const filters={...freshFilters(),year:'2023',month:'2023-10',person:'A',companion:'B',query:' abc ',kind:'photo',linked:'linked',order:'oldest'};
  const first=timelineParams(filters),second=timelineParams(filters,60);
  assert.equal(first.query,'abc');
  assert.equal(first.person_id,'A');
  assert.equal(first.with_person_id,'B');
  assert.deepEqual(second,{...first,include_months:false,include_companions:false,offset:60});
});
test('demo uses actual co-occurrences and story links for drill-down and search',async()=>{
  const graph=await demoCall('graph',{focus_id:'person0',year:'2023'});
  for(const edge of graph.edges){
    const page=await demoCall('timeline',{person_id:edge.a,with_person_id:edge.b,year:'2023'});
    assert.equal(page.total,edge.count);
  }
  const story=await demoCall('timeline',{query:'返程票',stories:'linked',limit:1});
  assert.equal(story.total,2);
  assert.deepEqual(story.months,[{month:'2023-10',count:2}]);
  const notes=await demoCall('timeline',{kind:'note',query:'桂花'});
  assert.equal(notes.total,1);
  assert.match(timelineGrid(notes),/桂花/);
  const oldest=await demoCall('timeline',{order:'oldest'});
  assert.equal(oldest.items[0].captured_at,'2008-04-05');
  assert.equal(oldest.items.at(-1).captured_at,null);
});
test('note cards escape imported text, titles and IDs',()=>{
  const html=timelineGrid({items:[{kind:'note',excerpt:'<img onerror=alert(1)>',title:'<script>',id:'" onclick="test'}]});
  assert.doesNotMatch(html,/<script>|<img |onclick="test"/);
  assert.match(html,/&lt;img/);
});

import {graphExplorer,graphNeighbors,orbitLayout} from '../dist/graph.js';
test('relationship layers keep independent evidence, names and multiple user labels',()=>{
  const nodes=['a','b','c','d'].map(id=>({id,name:id+'<script>',count:1}));
  const edges=[{a:'a',b:'b',count:3},{a:'c',b:'a',count:4},{a:'c',b:'d',count:10}];
  const relationships=[{a:'b',b:'a',label:'<em>old</em>'},{a:'a',b:'b',label:'new'},{a:'d',b:'a',label:'first'}];
  const graph={nodes,edges,relationships};
  const peers=graphNeighbors(graph,'a','all');
  assert.equal(peers.length,3);
  assert.equal(peers[0].labels.length,2);
  assert.equal(peers[0].evidence.count,3);
  assert.equal(graphNeighbors(graph,'a','manual').length,2);
  assert.ok(graphNeighbors(graph,'a','manual').every(n=>!n.evidence));
  assert.ok(graphNeighbors(graph,'a','shared').every(n=>!n.labels.length));
  const html=graphExplorer(graph,nodes[0],'all',true);
  assert.doesNotMatch(html,/<script>|<em>/);
  assert.match(html,/&lt;em&gt;old/);
  assert.equal((html.match(/data-companion=/g)??[]).length,2);
});
test('focus graph has room for eight neighbors without hiding the full list',()=>{
  for(let i=0;i<=8;i++){
    const {positions,center}=orbitLayout(i);
    assert.equal(positions.length,i);
    const points=[...positions,center];
    for(const [j,p] of points.entries()){
      assert.ok(p.x>=13&&p.x<=87&&p.y>=15&&p.y<=85);
      for(const q of points.slice(j+1))assert.ok(Math.hypot(q.x-p.x,q.y-p.y)>25);
    }
  }
  const nodes=Array.from({length:40},(_,i)=>({id:String(i),name:'n'+i,count:1}));
  const edges=nodes.slice(1).map(p=>({a:'0',b:p.id,count:1}));
  const html=graphExplorer({nodes,edges,relationships:[]},nodes[0],'all',true);
  assert.equal((html.match(/class="orbit-person/g)??[]).length,9);
  assert.equal((html.match(/data-companion=/g)??[]).length,39);
});

import {storyPeriods,storyResults} from '../dist/storyIndex.js';
test('story search covers people and prose, keeps undated entries and escapes all user content',()=>{
  const people=[{id:'person1',name:'Somebody <img>'}];
  const story={id:'s1',title:'Sailing',body:'On board <script>',asset_ids:[],person_ids:['person1'],happened_at:null};
  const stories=[story,{...story,id:'s2',title:'Camel',body:'Desert',happened_at:'2014-04-05',person_ids:[]}];
  assert.deepEqual(storyPeriods(stories),{assets:2,years:['2014'],unknown_dates:1});
  const result=storyResults(stories,people,'all','someBody');
  assert.equal(result.count,1);
  assert.doesNotMatch(result.html,/<img>|<script>/);
  assert.equal(storyResults(stories,people,'unknown','on BOARD').count,1);
  assert.equal(storyResults(stories,people,'2014','sailing').count,0);
  assert.equal(storyResults(stories,people,'2014','camel').count,1);
});

test('a recorded relationship is still visible in a year without a shared photo', async()=>{
  const graph=await demoCall('graph',{focus_id:'person0',auto_focus:true,year:'2020'});
  assert.equal(graph.edges.length,0);
  assert.deepEqual(graph.relationships.map(link=>link.label),['摄影社伙伴']);
  const center=graph.nodes.find(person=>person.id==='person0');
  assert.equal(center.count,0);
  const html=graphExplorer(graph,center,'all',true);
  assert.match(html,/摄影社伙伴/);
  assert.doesNotMatch(html,/data-companion|data-filter-person=/);
  const seen=await demoCall('people',{year:'2020'});
  assert.ok(!seen.some(person=>person.id===center.id));
});
