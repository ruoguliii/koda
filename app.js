import {createRig} from './rig.js';
import {createSkin} from './skin.js';
import {createView,loadGeometry} from './view.js';
import {createMotion} from './motion.js';

const $=id=>document.getElementById(id);
const node=(tag,cls='',text='')=>{
  const el=document.createElement(tag);
  if(cls)el.className=cls;
  el.textContent=text;
  return el;
};
const icons={
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3q-1 .5-1 2M12 17v.3',
  rotate:'M4 10a8 8 0 1 1 1 7M4 4v6h6',
  undo:'M9 5 3 11l6 6M3 11h11q6 0 6 6v2',
  redo:'M15 5l6 6-6 6M21 11H10q-6 0-6 6v2',
  orbit:'M8 8c-8 1-8 9 4 9s12-8 4-9M9 13l4 4-4 4M12 4v6',
  pan:'M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3M19 9l3 3-3 3',
  zoom:'M16 10a6 6 0 1 1-12 0 6 6 0 1 1 12 0M15 15l6 6M7 10h6M10 7v6',
  plus:'M12 4v16M4 12h16',minus:'M4 12h16',close:'M5 5l14 14M19 5 5 19',
  expand:'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5',
  focus:'M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0M12 2v5M12 17v5M2 12h5M17 12h5',
  down:'M5 9l7 7 7-7',open:'M3 19V5h7l2 3h8v3M3 19l3-8h16l-3 8z',
  save:'M12 3v12M7 10l5 5 5-5M4 15v5h16v-5',
  key:'M3 12l9-9 9 9-9 9zM12 9v6M9 12h6',
  list:'M8 6h13M8 12h13M8 18h13M3 6h.5M3 12h.5M3 18h.5',
  more:'M4 12h.5M12 12h.5M20 12h.5',
  play:'M6 4v16l14-8z',pause:'M7 5h3v14H7zM15 5h3v14h-3z',
  solid:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10',
  xray:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 2v20M3 17l9-5 9 5',
  inside:'M2 16l10 6 10-6M2 12l10 6 10-6M2 8l10 6 10-6-10-6z',
  中位:'M2 12a4 5 0 1 1 8 0 4 5 0 1 1-8 0M14 12a4 5 0 1 1 8 0 4 5 0 1 1-8 0M6 12h.1M18 12h.1',
  生气:'M2 7l8 4M14 11l8-4M2 9q-1 11 8 5M14 14q9 6 8-5M6 12h.2M18 12h.2',
  俏皮:'M2 13q4-5 8-1L3 15M14 12a4 5 0 1 1 8 0 4 5 0 1 1-8 0M18 12h.2',
  好奇:'M2 13a4 4 0 1 1 8 0 4 4 0 1 1-8 0M14 11a4 6 0 1 1 8 0 4 6 0 1 1-8 0M6 12h.2M18 10h.2',
  恳求:'M2 11l8-4M14 7l8 4M2 12q3 10 8-2M14 10q5 12 8 2M6 12h.2M18 12h.2',
  弯月:'M2 11q4 7 8 0M14 11q4 7 8 0',微笑:'M2 14q4-8 8 0M14 14q4-8 8 0',
  blink:'M2 12q4 4 8 0M14 12q4 4 8 0M5 14l-1 2M19 14l1 2M3 9h6M15 9h6',
  eyes:'M2 12q10-14 20 0-10 14-20 0M9 12a3 3 0 1 0 6 0 3 3 0 0 0-6 0'
};
function icon(name) {
  const ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg'), path=document.createElementNS(ns,'path');
  for(const [k,v] of Object.entries({viewBox:'0 0 24 24',fill:['play','pause'].includes(name)?'currentColor':'none',
    stroke:'currentColor','stroke-width':name==='more'?4:1.8,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'}))
    svg.setAttribute(k,v);
  path.setAttribute('d',Object.hasOwn(icons,name)?icons[name]:icons.eyes);
  svg.append(path);return svg;
}
function tip(el,text){el.title=text;el.setAttribute('aria-label',text);return el;}
function button(text,fn,cls='',sym=''){
  const el=node('button',cls,text);
  el.type='button';el.onclick=fn;
  if(sym)el.prepend(icon(sym));
  return el;
}
function pressed(el,yes){el.setAttribute('aria-pressed',String(!!yes));}
let lang=new URLSearchParams(location.search).get('lang')==='en'?'en':'zh';
const t=(a,b)=>lang==='en'?b:a;
const split=s=>t(...s.split('|'));
const label=s=>lang==='en'&&Object.hasOwn(model.labels,s)?model.labels[s]:s;
const fmt=ms=>(ms/1000).toFixed(ms%10?3:2);
const seconds=input=>Math.round(input.valueAsNumber*1000);
let model,view,solve,skin,m,clip,angles,pose,surface;
let page=1,pair='off',selected=null,mode=0,cam='all',expression='中位';
let ms=0,playing=false,reverse=false,cycles=0,preview=null,anim=0,previousTime=0;
let name='intro',fileName='',dirty=false,toastTimer;
const past=[],future=[],rows=new Map(),sheets=[];
function toast(message){
  clearTimeout(toastTimer);
  $('toast').textContent=message;$('toast').hidden=false;
  toastTimer=setTimeout(()=>$('toast').hidden=true,3300);
}
function attempt(fn) {
  try{return fn();}catch(err){toast(err.message);return false;}
}
function fail(error){
  $('loading').hidden=false;
  $('message').textContent=t('无法显示模型，请用支持 WebGL 2 的浏览器通过 HTTP 打开。','Could not display model. Open over HTTP in a browser with WebGL 2.')+' '+error.message;
  document.querySelector('.progress').hidden=true;
  console.error(error);
}
function segment(id,items,onClick,active) {
  const target=$(id);
  target.replaceChildren(...items.map(([key,text,sym,count])=>{
    const btn=button(split(text),()=>onClick(key),'',sym);
    btn.dataset.key=key;
    if(count)btn.append(node('small','',count));
    pressed(btn,key===active);
    return btn;
  }));
}
function mark(id,key){
  for(const el of $(id).children)pressed(el,el.dataset.key===String(key));
}
function setCam(key){cam=key;mark('cams',key);}
function decorate(){
  mark('modes',mode);
  view.display({mode,selected,highlight:$('highlight').checked,axis:$('axis').checked});
  $('focus').disabled=!selected;
}
function focusJoint() {
  if(!selected)return;
  if(/^[AB]_[UD]/.test(selected)){mode=2;$('highlight').checked=true;}
  else if(!mode&&/neck_|_Blink_/.test(selected))mode=1;
  decorate();view.camera('focus');
}
function select(key){
  if(key===selected)return;
  rows.get(selected)?.row.classList.remove('active');
  selected=key;
  rows.get(key)?.row.classList.add('active');
  decorate();status();
}
function details() {
  return [
    t('24 对齿轮，4 组四连杆','24 gear pairs, 4 four-bar linkages'),
    t('闭环最大残差 ','Max. closure residual ')+pose.residual.toExponential(2),
    t('眼周最大工程应变 ','Peak skin strain ')+(100*surface.strain).toFixed(1)+'%',
    t('眼白与支架余量（已扣 0.30 mm）','Lid clearance (after 0.30 mm allowance)'),
    ...Object.entries(pose.margins).map(([key,val])=>key+'   '+val.toFixed(2)+' mm'),
    t('只供观察。材料尚未标定，不用于实机控制。','For inspection only. Uncalibrated material. No hardware control.')
  ].join('\n');
}
function status(){
  if(!pose)return;
  const key=selected;
  let desc=t('拖动滑块或输入角度　 ·　 双击关节名聚焦　 ·　 Home 回到整机','Drag a slider or enter an angle   ·   Double-click a joint to focus   ·   Home for full view');
  if(key){
    const [joint,motor,axis,sign]=model.motors[key];
    const val=sign*pose.joints[joint].angle;
    desc=key+'    ·    '+model.rig.limits[key].join('° ~ ')+'°    |    '+motor+'    ·    '+axis+' '+(val>0?'+':'')+val.toFixed(2)+'°';
  }
  $('info').textContent=desc;$('info').title=desc;
  const other=pair!=='off'&&model.pairs[key]?.[0];
  $('peer').textContent=other?other+' '+angles[other].toFixed(2)+'°':'';
  $('peer').title=$('peer').textContent;
  const warnings=[];
  if(pose.risks.includes('G10_pair'))warnings.push(t('眼白干涉风险','Sclera overlap risk'));
  if(pose.risks.some(v=>v!=='G10_pair'))warnings.push(t('眼睑支架干涉风险','Lid clearance risk'));
  if(!surface.valid)warnings.push(t('齿条接触或皮肤折叠','Rack contact or skin fold'));
  $('status').textContent=warnings.join(' · ')||t('闭环正常　/　眼周 24 点联动','Linkages OK   /   24 eye anchors');
  $('status').classList.toggle('warn',!!warnings.length);
  $('status').title=details();
}
function syncRows() {
  for(const [k,{slider,number,reset,lo,hi}] of rows) {
    const val=angles[k],v=val.toFixed(2);
    if(document.activeElement!==number)number.value=v;
    if(slider.dataset.sync===v&&slider.valueAsNumber===Number(v))continue;
    slider.value=v;slider.dataset.sync=v;
    reset.disabled=Math.abs(val)<1e-10;
    const z=-lo/(hi-lo)*100,x=(val-lo)/(hi-lo)*100;
    const start=Math.min(z,x),end=Math.max(z,x);
    slider.style.setProperty('--ring',Math.abs(val)>.00001?'#087d72':'#61798b');
    slider.style.setProperty('--bar',`linear-gradient(to right,var(--line) ${start}%,#078378 ${start}% ${end}%,var(--line) ${end}%)`);
  }
}
function apply(next,dt) {
  const computed=solve(next),updated=skin(next,dt);
  angles=next;pose=computed;surface=updated;
  view.update(pose,updated.dirty);
  syncRows();status();
}
function resetGroup(keys) {
  pause();
  const next={...angles};
  for(const key of keys) {
    next[key]=0;
    if(pair!=='off' && model.pairs[key])next[model.pairs[key][0]]=0;
  }
  apply(next);
}
function change(k,value) {
  pause();select(k);
  const [lo,hi]=model.rig.limits[k];
  if(!Number.isFinite(value))return syncRows();
  const v=Math.max(lo,Math.min(hi,Math.round(value*100)/100));
  apply({...angles,...m.linked(k,v,pair)});
}
function jointRow(key,text) {
  const row=node('div','row'),[lo,hi]=model.rig.limits[key];
  row.dataset.joint=key;row.classList.toggle('active',selected===key);
  const title=button(split(text),()=>select(key),'name');
  title.ondblclick=()=>{select(key);focusJoint();};
  row.title=key+'   '+lo+'° ~ '+hi+'°';
  const slider=node('input'),number=node('input');
  Object.assign(slider,{type:'range',min:lo,max:hi,step:.01});
  Object.assign(number,{type:'number',min:lo,max:hi,step:.01,inputMode:'decimal'});
  tip(slider,key);tip(number,key+' °');
  slider.onpointerdown=()=>{pause();select(key);};
  slider.oninput=()=>change(key,slider.valueAsNumber);
  number.onfocus=()=>{pause();select(key);number.select();};
  number.onchange=()=>{change(key,number.valueAsNumber);number.value=angles[key].toFixed(2);};
  number.onkeydown=e=>{
    if(e.key==='Escape')number.value=angles[key].toFixed(2);
    if(['Escape','Enter'].includes(e.key))number.blur();
  };
  const field=node('div','val');field.append(number);
  const reset=tip(button('',()=>{select(key);resetGroup([key]);},'zero','rotate'),t('归零 ','Reset ')+key);
  row.append(title,slider,field,reset);
  rows.set(key,{slider,number,reset,row,lo,hi});
  return row;
}
function buildSliders() {
  const legs=[['hip_yaw','髋 · 偏航|Hip yaw'],['hip_roll','髋 · 横滚|Hip roll'],['hip_pitch','髋 · 俯仰|Hip pitch'],['knee_pitch','膝 · 俯仰|Knee pitch'],['ankle_pitch','踝 · 俯仰|Ankle pitch']];
  const neck=[['neck_yaw','颈 · 偏航|Neck yaw'],['neck_roll','颈 · 横滚|Neck roll'],['neck_pitch','颈 · 俯仰|Neck pitch'],['jaw','下嘴开合|Jaw opening']];
  const lids=[['Gaze_Yaw','水平转睛|Gaze yaw'],['Gaze_Pitch','垂直转睛|Gaze pitch'],['Blink_Upper','上睑闭合|Upper lid'],['Blink_Lower','下睑闭合|Lower lid']];
  const rack=s=>Array.from({length:6},(_,i)=>[s+(i+1),s+(i+1)+' · 齿条|'+s+(i+1)+' · Rack']);
  const pages=[
    [['头颈与嘴部|Neck and beak','',neck],['左腿|Left leg','left_',legs],['右腿|Right leg','right_',legs]],
    ...['A_','B_'].map(p=>[['转睛与眼睑|Gaze and eyelids',p,lids],['上眼周 · 鼻侧 → 外侧|Upper racks · Inner → outer',p,rack('U')],['下眼周 · 鼻侧 → 外侧|Lower racks · Inner → outer',p,rack('D')]])
  ];
  rows.clear();sheets.length=0;
  for(const groups of pages) {
    const sheet=node('div','sheet');
    for(const [text,prefix,items] of groups){
      const group=node('div','group'),keys=items.map(([id])=>prefix+id);
      group.append(node('b','',split(text)),button(t('组内归零','Reset group'),()=>resetGroup(keys)));
      sheet.append(group,...items.map(([id,title])=>jointRow(prefix+id,title)));
    }
    sheets.push(sheet);
  }
  $('sliders').replaceChildren(...sheets);
  syncRows();switchPage(page);
}
function switchPage(i) {
  page=i;mark('pages',page);
  sheets.forEach((sheet,k)=>sheet.hidden=i!==k);
  $('sliders').scrollTop=0;$('library').hidden=!i;
  $('note').textContent=i?t('保存会同步关联帧的双眼，导出 JSON 可保留修改。','Save updates linked eyes. Export JSON to keep changes.'):
    t('下嘴限位 0–15°，其余为目视检查范围。','Jaw limit 0–15°. Other ranges are for inspection.');
}

function updatePlay() {
  const action=t(playing?'暂停':'播放',playing?'Pause':'Play');
  const btn=tip($('play'),action+' (Space)');
  btn.replaceChildren(icon(playing?'pause':'play'),node('span','',action));
  $('closeClip').disabled=btn.disabled=!clip.frames.length&&!clip.blinks.length;
  pressed(btn,playing);
}
function pause(){
  cancelAnimationFrame(anim);
  if(preview){
    const base=preview.angles;
    preview=null;apply(base);
  }
  if(playing){playing=false;apply(angles);updatePlay();}
}
function updateCursor() {
  const x=ms/clip.duration_ms*100;
  $('cursor').style.left=x+'%';
  $('track').setAttribute('aria-valuenow',ms);
  if(document.activeElement!==$('time'))$('time').value=fmt(ms);
  document.querySelectorAll('#marks .dot').forEach(el=>el.classList.toggle('active',+el.dataset.ms===ms));
}
function seek(value){
  pause();
  reverse=false;cycles=0;
  ms=Math.min(clip.duration_ms,Math.max(0,Math.round(value||0)));
  const frame=clip.frames.find(f=>f.start_ms===ms);
  selectExpression(frame?.expression??'');
  apply(m.sample(clip,ms));
  updateCursor();
}
function tick(now){
  try{
    const elapsed=Math.min(50,10*Math.round((now-previousTime)/10));
    if(elapsed>0) {
      if(preview){
        const step=Math.min(elapsed,40-preview.ms%40);
        preview.ms+=step;
        if(preview.ms>=200){pause();return;}
        apply(m.blink(preview.angles,preview.ms),step/1000);
        previousTime=Math.max(now-50,previousTime+step);
      } else if(playing){
        const next=m.advance(clip,ms,elapsed,reverse,cycles);
        const step=!reverse&&next.cycles>cycles?clip.duration_ms-ms:Math.abs(next.ms-ms);
        previousTime=Math.max(now-50,previousTime+step);
        ms=next.ms;reverse=next.reverse;cycles=next.cycles;
        apply(m.sample(clip,ms),Math.max(1,Math.round(step*.12))/120);
        updateCursor();
        if(next.done){pause();seek(ms);return;}
      }
    }
    if(playing||preview)anim=requestAnimationFrame(tick);
  }catch(error){pause();toast(error.message);}
}
function togglePlay() {
  if(playing)return pause();
  if(!clip.frames.length&&!clip.blinks.length)return;
  pause();
  if(ms>=clip.duration_ms&&!reverse)ms=0;
  selectExpression('');
  apply(m.sample(clip,ms));updateCursor();playing=true;
  previousTime=performance.now();updatePlay();
  anim=requestAnimationFrame(tick);
}
function blink() {
  pause();preview={angles,ms:0};previousTime=performance.now();
  anim=requestAnimationFrame(tick);
}
// File imports are temporary. Only explicit library edits persist across sessions.
const libraryKey='koda:'+new URL('.',location.href).pathname+':expressions:v1';
let savedLibrary=null;
function loadLibrary(){
  try{
    const stored=localStorage.getItem(libraryKey);
    if(stored)savedLibrary=m.empty(JSON.parse(stored)).expressions;
  }catch{/* Private browsing or an obsolete library: fall back to the bundled poses. */}
  return m.empty(savedLibrary??model.builtins);
}
function persistLibrary(library){
  if(library===savedLibrary)return;
  savedLibrary=library;
  try{
    if(library===null)localStorage.removeItem(libraryKey);
    else localStorage.setItem(libraryKey,JSON.stringify(library));
  }catch{
    toast(t('浏览器存储不可用，请导出 JSON 保存修改。','Browser storage unavailable. Export JSON to save edits.'));
  }
}
function snapshot(){return {clip,name,fileName,ms,angles,expression,savedLibrary};}
function remember(){
  past.push(snapshot());if(past.length>30)past.shift();
  future.length=0;dirty=true;
}
function undo(from,to) {
  pause();if(!from.length)return;
  to.push(snapshot());
  const state=from.pop();
  persistLibrary(state.savedLibrary);
  ({clip,name,fileName,ms,expression}=state);dirty=true;reverse=false;cycles=0;
  apply(state.angles);renderEditor();
}
function commit(next,{at=ms,refresh=true,source=name,keepProgress=false,saveLibrary=false}={}){
  if(!keepProgress){pause();reverse=false;cycles=0;}
  remember();
  clip=next;name=source;
  if(saveLibrary)persistLibrary(clip.expressions);
  ms=Math.min(at,clip.duration_ms);
  if(refresh)seek(ms);
  renderEditor();
}
function intro(){
  let c=m.empty();
  c.duration_ms=6000;c.loop=true;
  for(const [when,key] of [[0,'中位'],[2000,'好奇'],[4000,'微笑']])
    c=m.put(c,when,key,m.zero(),key);
  c.frames[1].hold_ms=500;c.frames[2].hold_ms=450;
  c.blinks=[{start_ms:1200,duration_ms:200},{start_ms:5100,duration_ms:200}];
  return m.validate(c);
}
function generate(){
  pause();
  const target={...angles};
  if(!Object.values(target).some(v=>Math.abs(v)>1e-6)){
    toast(t('请先调节关节或选择一个非中位表情。','First change a joint or choose a non-neutral expression.'));
    return;
  }
  const newClip=m.empty();
  newClip.expressions=clip.expressions;
  const total=4000;
  newClip.duration_ms=total;
  newClip.loop=true;
  const neutral=t('归零姿态','Zero pose'),end=t('当前姿态','Current pose');
  const zero=m.zero();
  const from=m.put(newClip,0,neutral,zero);
  const link=expression&&Object.hasOwn(clip.expressions,expression)&&
      Object.entries(clip.expressions[expression]).every(([k,v])=>v===target[k]);
  const to=m.put(from,1600,link?expression:end,target,link?expression:null);
  to.frames[1].hold_ms=800;
  const generated=m.put(to,total,neutral,zero);
  commit(generated,{at:0,source:'generated'});
  $('timeline').classList.remove('folded');
  togglePlay();
  toast(t('已生成 4 秒动画，可拖动帧或撤销。','Created a 4 s animation. Drag keys to edit or undo.'));
}
function selectExpression(key){
  expression=key&&Object.hasOwn(clip.expressions,key)?key:'';
  $('expression').value=expression;
  for(const el of $('palette').children)pressed(el,el.dataset.expr===expression);
  for(const id of ['saveExpr','recall','keyExpr'])$(id).disabled=!expression;
}
function recall(key){
  if(!key)return selectExpression('');
  pause();selectExpression(key);
  apply({...angles,...clip.expressions[key]});
}
function insertSelection(){
  pause();
  if(!expression)return;
  const saved=clip.expressions[expression];
  if(Object.entries(saved).every(([k,v])=>v===angles[k]))return insert(expression);
  const {p,action}=dialog(t('插入已修改的表情','Key the edited expression'));
  p(t('当前双眼与已存表情不同。记录为独立帧可保留这次修改。保存并插入会同时更新其他关联帧。','Record just this pose, or save the edited eyes to update all linked keys.'));
  action(t('记录独立帧','Key pose'),()=>insert(null));
  action(t('保存并插入','Save and key'),()=>{
    const saved=m.saveExpression(clip,expression,angles,expression);
    const next=m.put(saved,ms,expression,angles,expression);
    commit(next,{at:clip.frames.length?ms:0});
  },'teal');
}
function insert(key,when=ms) {
  pause();
  attempt(()=>{
    const title=key||t('姿态 ','Pose ')+(clip.frames.length+1);
    const next=m.put(clip,when,title,angles,key||null);
    const actual=next.frames.find(f=>Math.round(f.start_ms/10)===Math.round(when/10))?.start_ms??0;
    commit(next,{at:actual});
    toast(t('已记录关键帧 · ','Keyframe recorded · ')+fmt(actual)+' s');
  });
}
function renderExpressions() {
  const palette=$('palette'),menu=$('expression');
  const left=palette.scrollLeft;
  palette.replaceChildren();
  menu.replaceChildren(new Option(t('选择表情','Select expression'),''));
  const previewTip=t('单击应用，双击插帧，或拖入时间轴','Click to apply, double-click to key, or drag to the timeline');
  for(const key of [...Object.keys(clip.expressions),null]){
    const el=button(key===null?t('眨眼','Blink'):label(key),()=>key===null?blink():recall(key),'',key??'blink');
    el.draggable=true;
    el.ondragstart=e=>{
      e.dataTransfer.setData('application/x-koda-expression',JSON.stringify(key));
      e.dataTransfer.effectAllowed='copy';
    };
    if(key===null){
      el.id='blink';tip(el,t('单击预览，拖入时间轴可插入眨眼','Click to preview or drag to insert a blink'));
    }else{
      el.dataset.expr=key;el.ondblclick=()=>insert(key);
      tip(el,label(key)+' · '+previewTip);
      menu.append(new Option(label(key),key));
    }
    palette.append(el);
  }
  palette.scrollLeft=left;
  selectExpression(expression);
}
function updateSources(){
  const options=[];
  const group=title=>{
    const g=node('optgroup');g.label=title;options.push(g);return g;
  };
  const saved=group(t('桌面轨迹','Saved timelines'));
  const trio=group(t('动画短片','Motion clips'));
  const v2=group(t('动画短片 · 第二组','Motion clips · Vol. 2'));
  for(const key of Object.keys(model.demos)){
    const title=key==='poses'?t('当前动作 · poses.json','Current · poses.json'):label(key);
    const section=key.startsWith('V2_')?v2:/^\d{2}_/.test(key)?trio:saved;
    section.append(new Option(title,key));
  }
  options.push(new Option(t('表情演示','Eye demo'),'intro'));
  options.push(new Option(t('＋ 空白时间轴','＋ Blank clip'),'blank'));
  if(name==='generated')options.push(new Option(t('生成的动画','Generated clip'),name));
  if(name==='file')options.push(new Option(fileName,'file'));
  $('demo').replaceChildren(...options);
  $('demo').value=name;
}
function renderEditor() {
  updateSources();renderExpressions();
  $('dirty').hidden=!dirty;
  $('dirty').title=t('有未导出的修改','Unexported changes');
  $('undo').disabled=!past.length;$('redo').disabled=!future.length;
  $('total').value=fmt(clip.duration_ms);$('time').max=clip.duration_ms/1000;
  $('track').setAttribute('aria-valuemax',clip.duration_ms);
  $('loop').checked=clip.loop;
  $('loopCount').value=clip.loop_count;
  $('loopCount').disabled=!clip.loop;
  updatePlay();renderTrack();updateCursor();
}
function trackTime(e,snap=false){
  const r=$('track').getBoundingClientRect();
  const x=(e.clientX-r.left)/r.width,raw=x*clip.duration_ms;
  if(snap)for(const t of [ms,...clip.frames.map(f=>f.start_ms)])if(Math.abs(raw-t)*r.width/clip.duration_ms<7)return t;
  return Math.max(0,Math.min(clip.duration_ms,Math.round(raw/10)*10));
}
function renderTrack(){
  const width=$('track').clientWidth,total=clip.duration_ms;
  if(!width)return;
  const rel=v=>v/total*100+'%';
  const ticks=Math.max(2,Math.min(12,Math.floor(width/74),Math.floor(total/10)||2));
  const ruler=$('ruler'),marks=$('marks');
  ruler.replaceChildren();marks.replaceChildren();
  const intervals=[10,20,50,100,200,250,500,1000,2000,5000,10000,20000,30000,60000,120000,300000,600000,1200000,1800000];
  const gap=intervals.find(v=>v>=total/ticks)??total;
  for(let i=0;i<=total;i+=gap){
    const tick=node('span','',i/1000+'s');
    tick.style.left=rel(i);
    ruler.append(tick);
  }
  let occupied=-35;
  const events=[...clip.frames.map((f,i)=>({f,i,kind:'frames'})),...clip.blinks.map((f,i)=>({f,i,kind:'blinks'}))].sort((a,b)=>a.f.start_ms-b.f.start_ms);
  for(const {f,i,kind} of events){
    const blink=kind==='blinks',start=f.start_ms;
    const text=blink?t('眨眼','Blink'):label(f.name);
    const suffix=blink?' blink':'';
    const title=text+' · '+fmt(start)+' s'+(f.expression?' · '+t('关联 ','Linked ')+label(f.expression):'');
    if(f.hold_ms){
      const line=node('div','hold');
      Object.assign(line.style,{left:rel(start),width:rel(f.hold_ms)});
      marks.append(line);
    }
    const dot=tip(button('',null,'dot'+suffix),title);
    dot.dataset.ms=start;dot.dataset.kind=kind;dot.dataset.index=i;
    dot.style.left=rel(start);
    if(blink)dot.style.width=rel(f.duration_ms);
    dot.onpointerdown=e=>{
      e.stopPropagation();pause();
      dot.setPointerCapture(e.pointerId);
      let moved=false,target=start;
      dot.onpointermove=ev=>{
        if(Math.abs(ev.clientX-e.clientX)>3)moved=true;
        if(!moved)return;
        const delta=(ev.clientX-e.clientX)/width*total;
        target=Math.min(total,Math.max(0,Math.round((start+delta)/10)*10));
        dot.style.left=rel(target);dot.title=fmt(target)+' s';
        dot.textContent=fmt(target);dot.classList.add('dragging');
      };
      dot.onpointercancel=()=>renderTrack();
      dot.onpointerup=()=>{
        dot.onpointermove=null;
        if(!moved)return seek(start);
        const next=structuredClone(clip);next[kind][i].start_ms=target;
        attempt(()=>commit(m.validate(next)));
        renderTrack();updateCursor();
      };
    };
    dot.ondblclick=()=>eventDialog(kind,i);
    dot.onclick=e=>{if(e.detail===0)seek(start);};
    dot.oncontextmenu=e=>{e.preventDefault();eventDialog(kind,i);};
    marks.append(dot);
    const caption=tip(button(text,()=>eventDialog(kind,i),'markname'+suffix),title);
    marks.append(caption);
    const half=caption.offsetWidth/2;
    const x=Math.min(width+16-half,Math.max(half-16,(start+(f.duration_ms||0)/2)*width/total));
    caption.style.left=x+'px';
    if(x-half<occupied+3)caption.hidden=true;
    else occupied=x+half;
  }
  updateCursor();
}
function bindTrack(){
  const track=$('track');
  new ResizeObserver(()=>renderTrack()).observe(track);
  track.onpointerdown=e=>{
    if(e.target.closest('button')||e.button!==0)return;
    track.setPointerCapture(e.pointerId);
    seek(trackTime(e));
  };
  track.onpointermove=e=>{if(track.hasPointerCapture(e.pointerId))seek(trackTime(e));};
  track.onkeydown=e=>{
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();seek(ms+(e.key==='ArrowLeft'?-10:10));}
  };
  track.ondragover=e=>{if(e.dataTransfer.types.includes('application/x-koda-expression'))e.preventDefault();};
  track.ondrop=e=>{
    e.preventDefault();
    const raw=e.dataTransfer.getData('application/x-koda-expression');
    if(!raw)return;
    attempt(()=>{
      const key=JSON.parse(raw),when=trackTime(e,true);
      if(key===null)eventDialog('blinks',-1,when);
      else if(typeof key==='string'&&Object.hasOwn(clip.expressions,key))insert(key,when);
    });
  };
  track.oncontextmenu=e=>{e.preventDefault();if(!e.target.closest('button'))insert(null);};
}

// Dialog fields are built with textContent so imported names are never parsed as markup.
function dialog(title){
  pause();
  const modal=$('modal');
  $('content').replaceChildren();$('actions').replaceChildren();
  $('title').textContent=title;$('err').textContent='';
  $('form').onsubmit=e=>e.preventDefault();
  if(!modal.open)modal.showModal();
  const p=text=>$('content').append(node('p','',text));
  function field(title,value,type='text'){
    const label=node('label','',title),input=node('input');
    input.type=type;input.value=value;
    if(type==='number')input.step='0.01';
    input.required=true;
    input.setAttribute('aria-label',title);
    label.append(input);$('content').append(label);
    return input;
  }
  function action(label,fn,cls='outline',submit=false) {
    const run=e=>{
      e.preventDefault();
      try{if(fn()!==false)modal.close();}
      catch(error){$('err').textContent=error.message;}
    };
    const btn=button(label,run,cls);
    if(submit)$('form').onsubmit=run;
    $('actions').append(btn);return btn;
  }
  return {p,field,action};
}
function editExpression(rename=false){
  const {field,p,action}=dialog(rename?t('重命名表情','Rename expression'):t('新建表情','New expression'));
  const input=field(t('表情名称','Name'),rename?expression:'');
  p(rename?t('关联的关键帧将同步更新名称。','Linked keyframes follow the new name.'):
    t('将双眼的 32 个角度保存在此浏览器中。','Save all 32 eye angles in this browser.'));
  action(t('保存','Save'),()=>{
    const key=input.value.trim();
    const next=m.saveExpression(clip,key,rename?clip.expressions[expression]:angles,rename?expression:null);
    commit(next,{refresh:false,saveLibrary:true});selectExpression(key);
    $('palette').scrollLeft=$('palette').scrollWidth;
  },'teal',true);
  input.focus();input.select();
}
function manage(){
  const {p,action}=dialog(t('管理表情','Manage expressions'));
  p(expression?label(expression):t('未选择表情','No expression selected'));
  p(t('删除后，关联帧保留已存姿态。恢复内置表情会重置同名表情。','Deleting detaches linked keys and retains their last saved poses. Restore replaces matching names.'));
  action(t('恢复桌面表情','Restore desktop poses'),()=>commit(m.restore(clip),{refresh:false,saveLibrary:true}));
  if(model.cadDefaults)action(t('恢复 CAD 预设','Restore CAD presets'),()=>commit(m.restore(clip,'cad'),{refresh:false,saveLibrary:true}));
  if(!expression)return;
  action(t('重命名','Rename'),()=>{editExpression(true);return false;});
  action(t('删除','Delete'),()=>{
    const next=m.deleteExpression(clip,expression);
    commit(next,{refresh:false,saveLibrary:true});selectExpression('');
  },'danger');
}
function closeClip(){
  const {p,action}=dialog(t('关闭时间轴','Close timeline'));
  p(t('清空所有关键帧和眨眼？表情库和已导出的文件会保留。可撤销。','Clear all keyframes and blinks? Your expressions and exported files will be kept. You can undo this.'));
  if(dirty)p(t('当前有未导出的修改。如需保留此时间轴，请先取消并导出。','You have unexported changes. To keep this timeline, cancel and export it first.'));
  action(t('取消','Cancel'),()=>{});
  action(t('关闭','Close'),()=>commit(m.empty(clip.expressions),{at:0,source:'blank',refresh:false}),'danger');
}
function allEvents(){
  const {p}=dialog(t('编辑时间轴','Edit timeline'));
  const events=['frames','blinks'].flatMap(kind=>clip[kind].map((f,i)=>({f,i,kind}))).sort((a,b)=>a.f.start_ms-b.f.start_ms);
  if(!events.length)p(t('先记录姿态或插入眨眼。','Record a pose or insert a blink first.'));
  for(const {f,kind,i} of events){
    const btn=button(kind==='frames'?label(f.name):t('眨眼','Blink'),()=>eventDialog(kind,i),'item');
    btn.append(node('span','time',fmt(f.start_ms)+' s'));$('content').append(btn);
  }
}
function eventDialog(kind,i,when=ms) {
  const blink=kind==='blinks',fresh=i===-1;
  const f=clip[kind][i]??{start_ms:when,duration_ms:200};
  const {field,p,action}=dialog(blink?(fresh?t('插入眨眼','Insert blink'):t('编辑眨眼','Edit blink')):t('编辑关键帧','Edit keyframe'));
  const title=!blink&&field(t('名称','Name'),f.name);
  if(!blink)p(f.expression?t('关联双眼表情 · ','Linked eyes · ')+label(f.expression):t('独立整机姿态 · 46 轴','Independent pose · 46 axes'));
  const start=field(t('开始 (秒)','Start (s)'),fmt(f.start_ms),'number');
  const delta=blink?'duration_ms':'hold_ms';
  const duration=field(blink?t('眨眼 (秒)','Blink (s)'):t('保持 (秒)','Hold (s)'),fmt(f[delta]),'number');
  const end=field(t('结束 (秒)','End (s)'),fmt(f.start_ms+f[delta]),'number');
  start.oninput=duration.oninput=()=>end.value=fmt(seconds(start)+seconds(duration));
  end.oninput=()=>duration.value=fmt(seconds(end)-seconds(start));
  p((blink?t('单次眨眼 0.10–2.00 秒。','One blink lasts 0.10–2.00 s. '):'')+t('总时长 ','Total ')+fmt(clip.duration_ms)+' s');
  if(!fresh){
    action(t('删除','Delete'),()=>{
      const next=structuredClone(clip);next[kind].splice(i,1);
      commit(m.validate(next));
    },'danger');
    if(!blink)action(f.expression?t('更新身体','Update body'):t('更新姿态','Update pose'),()=>{
      const next=structuredClone(clip);next.frames[i].angles=angles;
      commit(m.validate(next),{at:f.start_ms});
    });
    action(t('跳转','Go to'),()=>seek(f.start_ms));
  }
  action(t('确定','OK'),()=>{
    const next=structuredClone(clip);
    const event={...f,start_ms:seconds(start),[delta]:seconds(duration)};
    if(!blink)event.name=title.value.trim();
    if(fresh)next[kind].push(event);else next[kind][i]=event;
    commit(m.validate(next),{at:event.start_ms});
  },'teal',true);
}
function help(){
  const {p}=dialog(t('编辑与播放','Editing and playback'));
  p(t('① 点击表情，在左眼 A 或右眼 B 面板调节滑块。选择镜像可同时修改两眼。点「新建」保存新表情，点「保存」更新同名表情和关联帧。','① Pick an expression and adjust either eye. Mirror edits both. New captures a copy. Save updates the selected expression and all linked keys.'));
  p(t('② 点击「生成动画」让 KODA 从零位过渡到当前姿态再返回。原时间轴可用撤销恢复。也可双击表情或拖入时间轴，或用「记录姿态」记录独立整机帧。','② Animate creates a round trip from zero to this pose. Undo restores the previous clip. Double-click or drag an expression onto the timeline, or key the full pose independently.'));
  p(t('③ 拖动圆点调整时间，点名称或列表编辑保持时长、更新或删除。眨眼可叠加。滑块修改只做预览，记录或保存后才会进入动画。','③ Drag markers to retime. Click a name or the list to edit, update or delete. Blinks overlay the motion. Slider changes are previews until saved or keyed.'));
  p(t('④ 表情修改保存在此浏览器。关闭前导出 JSON 保留时间轴和完整表情库。不会上传或控制实机。','④ Expression edits stay in this browser. Export JSON to keep the timeline and library. No uploads or hardware control.'));
  p(t('拖动旋转，右键或 Shift 拖动平移，滚轮缩放。触屏支持双指平移缩放。双击关节名或按 F 聚焦，Home 看整机，空格播放，Ctrl+0 归零。','Drag to orbit, right-drag or Shift-drag to pan, scroll to zoom. Use two fingers to pan and zoom. Double-click a joint or press F to focus, Home for full view, Space to play, Ctrl+0 to reset.'));
}
function exportClip(){
  pause();
  const url=URL.createObjectURL(new Blob([m.stringify(clip)],{type:'application/json'}));
  const a=node('a');
  a.href=url;a.download='KODA-'+new Date().toISOString().replace(/[:.]/g,'-')+'.json';
  a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
  dirty=false;$('dirty').hidden=true;
  toast(t('已请求导出时间轴和完整表情库。','Requested export of the timeline and full library.'));
}
async function importClip(){
  const file=$('file').files[0];$('file').value='';
  if(!file)return;
  if(file.size>2000000)return toast(t('文件超过 2 MB。','File exceeds 2 MB.'));
  try {
    const raw=await file.text(),parsed=m.parse(raw);
    const {p,action}=dialog(t('打开本地文件','Open local file'));
    p(file.name+'\n'+fmt(parsed.duration_ms)+' s · '+parsed.frames.length+t(' 帧',' keys'));
    p(t('仅打开时间轴将保留当前表情库，同名引用会采用当前表情。完整打开将同时替换表情库。可撤销。','Timeline only keeps your current library and resolves matching names from it. Open all also replaces the library. You can undo either choice.'));
    const load=next=>{
      commit(next,{at:0,source:'file'});
      fileName=file.name;updateSources();
    };
    if(parsed.frames.length||parsed.blinks.length)action(t('仅时间轴','Timeline only'),()=>load(m.parse(raw,clip)));
    action(t('完整打开','Open all'),()=>load(parsed),'teal');
  }catch(error){toast(error.message);}
}
function translate(){
  document.documentElement.lang=t('zh-CN','en');
  document.title='KODA Motion Editor';
  for(const el of document.querySelectorAll('[data-t]'))el.textContent=split(el.dataset.t);
  for(const el of document.querySelectorAll('[data-icon]')){
    el.querySelector('svg')?.remove();el.prepend(icon(el.dataset.icon));
  }
  for(const el of document.querySelectorAll('[data-tip]'))tip(el,split(el.dataset.tip));
  pressed($('zh'),lang==='zh');pressed($('en'),lang==='en');
  segment('cams',[['all','整机|Full'],['front','正面|Front'],['side','侧面|Side'],['head','头部|Head'],['neck','颈部|Neck'],['legs','双腿|Legs'],['eyes','双眼|Eyes'],['eyeA','左眼|Left eye'],['eyeB','右眼|Right eye']],view.camera,cam);
  segment('modes',[[0,'外观|Solid','solid'],[1,'半透明|X-ray','xray'],[2,'内部|Inside','inside']],i=>{mode=i;decorate();},mode);
  segment('pages',[[0,'身体|Body','',14],[1,'左眼 A|Left A','',16],[2,'右眼 B|Right B','',16]],switchPage,page);
  segment('pairs',[['off','独立|Free'],['mirror','镜像|Mirror'],['anti','反相联动|Inverse']],key=>{pair=key;mark('pairs',key);status();},pair);
  buildSliders();decorate();renderEditor();status();
}
function bind(){
  $('help').onclick=help;$('close').onclick=()=>$('modal').close();
  $('status').onclick=()=>dialog(t('机构检查','Mechanism check')).p($('status').textContent+'\n\n'+details()+'\n'+$('info').textContent);
  for(const id of ['zh','en'])$(id).onclick=()=>{lang=id;translate();};
  $('reset').onclick=()=>{
    pause();select(null);apply(m.zero());
    selectExpression(clip.expressions['中位']&&Object.values(clip.expressions['中位']).every(x=>x===0)?'中位':'');
  };
  $('axis').onchange=$('highlight').onchange=decorate;
  $('plus').onclick=()=>view.zoom(.82);$('minus').onclick=()=>view.zoom(1/.82);
  $('focus').onclick=focusJoint;
  $('expand').onclick=()=>document.body.classList.toggle('expanded');
  $('collapse').onclick=()=>$('timeline').classList.toggle('folded');
  $('expression').onchange=e=>recall(e.target.value);
  $('recall').onclick=()=>recall(expression);
  $('newExpr').onclick=()=>editExpression(false);
  $('saveExpr').onclick=()=>attempt(()=>{
    pause();
    const next=m.saveExpression(clip,expression,angles,expression);
    const n=clip.frames.filter(f=>f.expression===expression).length;
    toast(t('已保存到此浏览器，已同步 '+n+' 个关联帧。','Saved in this browser. Updated '+n+' linked keys.'));
    commit(next,{refresh:false,saveLibrary:true});
  });
  $('more').onclick=manage;
  $('keyExpr').onclick=insertSelection;
  $('generate').onclick=generate;
  $('record').onclick=()=>insert(null);
  $('addBlink').onclick=()=>eventDialog('blinks',-1);
  $('list').onclick=allEvents;
  $('play').onclick=togglePlay;
  $('loop').onchange=e=>{
    const refresh=ms<clip.frames[0]?.start_ms||ms>clip.frames.at(-1)?.start_ms;
    commit({...clip,loop:e.target.checked},{refresh});
  };
  $('loopCount').onchange=e=>{
    const loop_count=e.target.valueAsNumber;
    if(clip.loop&&loop_count!==clip.loop_count)
      attempt(()=>commit(m.validate({...clip,loop_count}),{refresh:false,keepProgress:true}));
    e.target.value=clip.loop_count;
  };
  $('time').onfocus=$('total').onfocus=pause;
  $('time').onchange=e=>{seek(seconds(e.target));e.target.value=fmt(ms);};
  $('total').onchange=e=>{
    attempt(()=>commit(m.resize(clip,seconds(e.target))));
    e.target.value=fmt(clip.duration_ms);
  };
  for(const id of ['time','total','loopCount'])$(id).onkeydown=e=>{if(e.key==='Enter')e.target.blur();};
  $('demo').onchange=e=>attempt(()=>{
    const key=e.target.value;
    const next=key==='intro'?intro():key==='blank'?m.empty():m.parse(model.demos[key],clip);
    if(key==='intro'||key==='blank'){
      next.expressions=clip.expressions;
      for(const frame of next.frames)if(!Object.hasOwn(next.expressions,frame.expression))delete frame.expression;
    }
    commit(m.validate(next),{at:0,source:key});
  });
  $('undo').onclick=()=>undo(past,future);$('redo').onclick=()=>undo(future,past);
  $('open').onclick=()=>{pause();$('file').click();};
  $('closeClip').onclick=closeClip;
  $('file').onchange=importClip;$('export').onclick=exportClip;
  bindTrack();
  document.addEventListener('keydown',e=>{
    if($('modal').open)return;
    if(e.key==='Escape')document.body.classList.remove('expanded');
    if(e.target.matches('input:not([type=range]),select,textarea'))return;
    if((e.ctrlKey||e.metaKey)&&e.key==='0')$('reset').click();
    else if((e.ctrlKey||e.metaKey)&&e.key==='z')$(e.shiftKey?'redo':'undo').click();
    else if(e.ctrlKey||e.metaKey||e.altKey)return;
    else if(e.key==='Home')view.camera('all');
    else if(e.key.toLowerCase()==='f')focusJoint();
    else if(e.code==='Space'&&!e.repeat&&!e.target.closest('button'))togglePlay();
    else return;
    e.preventDefault();
  });
  document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();});
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true;}});
}
async function boot(){
  const res=await fetch('./model.json');
  if(!res.ok)throw Error('model.json · '+res.status);
  model=await res.json();
  const {meshes,positions}=await loadGeometry(model);
  solve=createRig(model.rig,positions);
  skin=await createSkin(model.skin,positions);
  view=createView($('scene'),$('overlay'),model,meshes,setCam,()=>fail(Error('WebGL context lost')));
  m=createMotion(model,()=>lang);
  const requested=new URLSearchParams(location.search).get('track');
  name=Object.hasOwn(model.demos,requested)?requested:model.defaultDemo??'intro';
  clip=name==='intro'?intro():m.parse(model.demos[name],loadLibrary());
  if(!Object.hasOwn(clip.expressions,expression))expression='';
  apply(m.sample(clip,0));translate();bind();
  const initial=new URLSearchParams(location.search).get('view');
  view.camera(['all','front','side','head','neck','legs','eyes','eyeA','eyeB'].includes(initial)?initial:'head');
  $('loading').hidden=true;
  document.body.dataset.ready='true';
}
boot().catch(fail);
