const fs = require('node:fs');
const path = require('node:path');
const {convertSVGTextToPath,Path2D}=require('@napi-rs/canvas');
const sharp=require('sharp');
const folder=path.resolve(__dirname,'..','KODA_Motion_Paths');
const navy='#092236', gold='#FFB600';
const n=x=>Number(x.toFixed(3));
const tr=(x,y,content,s=1)=>'<g transform="translate('+n(x)+' '+n(y)+')'+(s===1?'':' scale('+n(s)+')')+'">'+content+'</g>';
const group=(id,content)=>'<g id="'+id+'">'+content+'</g>';
const line=(d,w=10,c=navy)=>'<path d="'+d+'" fill="none" stroke="'+c+'" stroke-width="'+w+'" stroke-linejoin="round" stroke-linecap="round"/>';
const dot=(x,y,r=25)=>'<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+gold+'" stroke="'+navy+'" stroke-width="10"/>';
const solid=(x,y,r=30)=>'<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+navy+'"/>';
const svg=(name,w,h,contents)=>'<svg xmlns="http://www.w3.org/2000/svg" width="'+w+'" height="'+h+'" viewBox="0 0 '+w+' '+h+'" role="img" aria-label="'+name+'">\n<title>'+name+'</title>\n'+contents+'</svg>\n';
function outline(t,px,tracking=0,weight=900,color=navy){
 const src='<svg xmlns="http://www.w3.org/2000/svg" width="6000" height="500"><text font-family="Segoe UI" font-size="'+px+'" font-weight="'+weight+'" fill="'+navy+'" x="0" y="200">'+t+'</text></svg>';
 const xml=convertSVGTextToPath(Buffer.from(src)).toString();
 const paths=[...xml.matchAll(/transform="translate\(([-.\d]+) ([-.\d]+)\)" d="([^"]+)"/g)];
 if(paths.length!==t.replace(/ /g,'').length)throw Error('failed '+t+' '+paths.length);
 let left=Infinity,right=-Infinity,top=Infinity,bot=-Infinity;
 let body='';
 paths.forEach(([,xs,ys,d],i)=>{
   let x=Number(xs)+i*tracking,y=Number(ys)-200;
   const [l,u,r,b]=new Path2D(d).computeTightBounds();
   left=Math.min(left,l+x);right=Math.max(right,r+x);top=Math.min(top,u+y);bot=Math.max(bot,b+y);
   body+='<path transform="translate('+n(x)+' '+n(y)+')" d="'+d.replace(/\d+\.\d+/g,z=>String(n(+z)))+'"/>\n';
 });
 let width=right-left;
 return {width,top,bot,draw:(x,y)=>tr(x-(left+right)/2,y,'<g aria-label="'+t+'" fill="'+color+'">'+body+'</g>')};
}
// Three fixed cells and a fourth that leaves the grid.
let change='';
for (const [x,y] of [[-108,-83],[-108,22],[-3,22]]){
 change+='<rect x="'+x+'" y="'+y+'" width="84" height="84" rx="17" fill="'+navy+'"/>';
}
change+='<rect x="-40" y="-40" width="80" height="80" rx="14" fill="'+gold+'" stroke="'+navy+'" stroke-width="10" transform="translate(61 -66) rotate(26)"/>';
let sparse='';
for(const side of [-1,1]){
  let arc='';
  const xy=t=>[n(side*168*Math.sin(t)),n(59-104*Math.cos(t))];
  const ang=[0.202,0.506,0.826,1.166];
  for (let i=0;i<4;i++){
    let t=ang[i],du=[.134,.148,.165,.185][i];
    const p0=xy(t),pm=xy(t+du/2),p1=xy(t+du);
    const q=pm.map((v,k)=>n(2*v-(p0[k]+p1[k])/2));
    arc+='M'+p0.join(' ')+'Q'+q.join(' ')+' '+p1.join(' ');
  }
  sparse+=line(arc);
}
sparse+=dot(-168,59)+dot(0,-45)+dot(168,59);
let network='',links='',nodes='';
for (let x of [-178,178]) for(let y of [-63,63]){
 for(let z of [-116,0,116])links+='M'+x+' '+y+'L0 '+z;
 nodes+=solid(x,y);
}
network=line(links,9.5)+nodes+[-116,0,116].map(y=>dot(0,y,31)).join('');
const branch=line('M-206 0C-21 0 7 -122 177 -122M-206 0H206M-206 0C-21 0 7 122 177 122')+dot(-206,0)+dot(177,-122)+dot(206,0)+dot(177,122);
const plus='<path fill="'+gold+'" d="M-16 -68H16V-16H68V16H16V68H-16V16H-68V-16H-16Z"/>';
const arrow='<path fill="'+gold+'" d="M-92 -17H22V-63L92 0L22 63V17H-92Z"/>';
const jobs=[];
function add(name,label,w,h,body,density=144){
 w=Math.ceil(w);h=Math.ceil(h);
 jobs.push({name,label,w,h,body,raw:svg(label,w,h,body),density});
}
function icon(name,label,w,h,body,dy=0){
 add('Icons/'+name,label,w,h,tr(w/2,h/2+dy,body),Math.round(Math.max(144,72*1024/w)));
}

// Use the same samples along three different motion trajectories.
const point=(x,y)=>'<circle cx="'+x+'" cy="'+y+'" r="16" fill="'+gold+'" stroke="'+navy+'" stroke-width="8"/>';
function trace(ys){
 const pts=ys.map((y,i)=>[-201+67*i,y]);
 let d='M'+pts[0].join(' ');
 for(let j=1;j<pts.length;j++){
  let a=pts[j-1],b=pts[j],prev=pts[Math.max(0,j-2)],next=pts[Math.min(pts.length-1,j+1)];
  d+='C'+n(a[0]+(b[0]-prev[0])/6)+' '+n(a[1]+(b[1]-prev[1])/6)+' '+n(b[0]-(next[0]-a[0])/6)+' '+n(b[1]-(next[1]-a[1])/6)+' '+b.join(' ');
 }
 return line(d,8)+pts.map(([x,y])=>point(x,y)).join('');
}
const rich=trace([-79,-113,-131,-118,-88,-78,-105])+trace([10,-24,-15,18,20,-15,-6])+trace([83,116,130,102,74,98,121]);
let classic='';
for (let [x,y] of [[-108,-94],[-108,11],[-3,11]]) classic+='<rect x="'+x+'" y="'+y+'" width="84" height="84" rx="17" fill="'+navy+'"/>';
classic+='<rect x="2" y="-89" width="74" height="74" rx="12" fill="'+gold+'" stroke="'+navy+'" stroke-width="10"/>';
const dataIcon=(a,art,b='Data')=>tr(0,185,art)+text2(a,b);
function text2(a,b) {
 return outline(a,114,-1.6).draw(0,463)+outline(b,114,-1.6).draw(0,587);
}
const W=2600,H=884;
const subcolor='#36556A';
function head(koda) {
 const title=outline(koda?'A New Learning Paradigm':'Conventional Approach',103,-1.3);
 let main=tr(132,117,koda?change:classic,.54)+title.draw(226+title.width/2,149);
 if(koda) {
  const name=outline('KODA',76,1.2,900,subcolor);
  main+=name.draw(W-80-name.width/2,143);
 }else{
  const sm=outline('SuperMimic',65,-.3,700,subcolor);
  const bm=outline('BeyondMimic',65,-.3,700,subcolor);
  main+=bm.draw(W-80-bm.width/2,136)+
    '<circle cx="'+n(W-125-bm.width)+'" cy="115" r="9" fill="'+gold+'"/>'+
    sm.draw(W-170-bm.width-sm.width/2,136);
 }
 return main+line('M76 214H2524',4,'#CDDBE3');
}
const mid=dataIcon('Learning',network,'Method'),end1=dataIcon('Action',branch,'Generation'),end2=dataIcon('Action',branch,'Generalization');
const sparseTerm=dataIcon('Limited',sparse), richTerm=dataIcon('Large, Diverse',rich,'Datasets'),shortRich=dataIcon('Diverse',rich);
function formula(koda,shared=false,compact=false){
 let p=koda?'koda':'traditional';
 const x=compact?[266,595,955,1345,1828]:[466,899,1300,1701,2134];
 return group(p+'-input',tr(x[0],0,koda?sparseTerm:compact?shortRich:richTerm))+
  group(p+'-plus',tr(x[1],compact?283:185,plus))+
  group(p+'-method',tr(x[2],0,mid))+
  group(p+'-arrow',tr(x[3],compact?283:185,arrow))+
  group(p+'-goal',tr(x[4],0,koda&&!shared?end1:end2));
}
function diagram(koda,shared=false){
 return group(koda?'KODA':'Conventional',head(koda)+tr(0,244,formula(koda,shared)));
}
const label1='KODA — Limited Data + Learning Method → Action Generation';
const label2='Conventional Approach — Large, Diverse Datasets + Learning Method → Action Generalization';
const pair=(shared=false)=>diagram(true,shared)+tr(0,H+56,diagram(false));
add('01_KODA',label1,W,H,diagram(true));
add('02_Conventional',label2,W,H,diagram(false));
add('03_Comparison',label1+' / '+label2,W,2*H+56,pair());
add('04_Diverse_Data','Diverse Data',490,640,tr(245,0,shortRich));
icon('Diverse_Data','Diverse motion trajectories',474,336,rich);
icon('Limited_Data','Limited motion samples',424,200,sparse,-7);
icon('Method','Learning method',448,336,network);
icon('Action','Actions',504,336,branch);
icon('Paradigm','A New Learning Paradigm',256,256,change,8);
icon('Conventional','Conventional Approach',256,256,classic);
icon('Plus','Plus',160,160,plus);
icon('Arrow','Leads to',212,152,arrow);
add('Components/Large_Diverse_Datasets','Large, Diverse Datasets',830,640,tr(415,0,richTerm));
add('Components/Limited_Data','Limited Data',490,640,tr(245,0,sparseTerm));
add('Components/Action_Generation','Action Generation',660,640,tr(330,0,end1));
add('Components/Action_Generalization','Action Generalization',840,640,tr(420,0,end2));
add('Components/Learning_Method','Learning Method',520,640,tr(260,0,mid));
add('Formula_Only/KODA','Limited Data + Learning Method → Action Generation',2260,640,formula(true,false,true));
add('Formula_Only/Conventional','Diverse Data + Learning Method → Action Generalization',2260,640,formula(false,false,true));
add('Shared_Goal/KODA',label1.replace('Generation','Generalization'),W,H,diagram(true,true));
add('Shared_Goal/Comparison','Two approaches to action generalization',W,2*H+56,pair(true));
(async()=>{
 for(const {name,label,w,h,body,raw,density} of jobs){
  const out=(ext)=>path.join(folder,ext.toUpperCase(),name+'.'+ext);
  for(const ext of ['svg','png'])fs.mkdirSync(path.dirname(out(ext)),{recursive:true});
  fs.writeFileSync(out('svg'),raw);
  await sharp(Buffer.from(raw),{density}).png({compressionLevel:8}).toFile(out('png'));
  if(['03_Comparison','01_KODA','02_Conventional','04_Diverse_Data'].includes(name)){
   await sharp(out('png')).resize({width:name==='04_Diverse_Data'?220:1280}).flatten({background:'white'}).png().toFile(path.join(folder,'Preview_'+name+'.png'));
  }
 }
 console.log('SVG/PNG pairs:',jobs.length);
})().catch(err=>{console.error(String(err).slice(0,220));process.exitCode=1;});
