const fs = require('node:fs');
const path = require('node:path');
const {convertSVGTextToPath,Path2D}=require('@napi-rs/canvas');
const sharp=require('sharp');
const folder=path.resolve(__dirname,'..','KODA_Paradigm');
const navy='#092236', gold='#FFB600';
const n=x=>Number(x.toFixed(3));
const tr=(x,y,content,s=1)=>'<g transform="translate('+n(x)+' '+n(y)+')'+(s===1?'':' scale('+n(s)+')')+'">'+content+'</g>';
const group=(id,content)=>'<g id="'+id+'">'+content+'</g>';
const line=(d,w=10,c=navy)=>'<path d="'+d+'" fill="none" stroke="'+c+'" stroke-width="'+w+'" stroke-linejoin="round" stroke-linecap="round"/>';
const dot=(x,y,r=25)=>'<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+gold+'" stroke="'+navy+'" stroke-width="10"/>';
const solid=(x,y,r=30)=>'<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+navy+'"/>';
const svg=(name,w,h,contents)=>'<svg xmlns="http://www.w3.org/2000/svg" width="'+w+'" height="'+h+'" viewBox="0 0 '+w+' '+h+'" role="img" aria-label="'+name+'">\n<title>'+name+'</title>\n'+contents+'</svg>\n';
function outline(t,px,tracking=0){
 const src='<svg xmlns="http://www.w3.org/2000/svg" width="6000" height="500"><text font-family="Segoe UI" font-size="'+px+'" font-weight="900" fill="'+navy+'" x="0" y="200">'+t+'</text></svg>';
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
 return {width,top,bot,draw:(x,y)=>tr(x-(left+right)/2,y,'<g aria-label="'+t+'" fill="'+navy+'">'+body+'</g>')};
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
icon('Paradigm','A New Paradigm',256,256,change,8);
icon('Plus','Plus',160,160,plus);
icon('Arrow','Leads to',212,152,arrow);
const W=2260,H=640;
const specs=[
 {x:266,key:'Limited_Data',a:'Limited',b:'Data',icon:sparse,iw:424,ih:200,adj:-7},
 {x:955,key:'Learning_Method',a:'Learning',b:'Method',icon:network,iw:448,ih:336,adj:0},
 {x:1828,key:'Action_Generalization',a:'Action',b:'Generalization',icon:branch,iw:504,ih:336,adj:0}
];
let formula='';
specs.forEach(({x,key,a,b,icon:art,iw,ih,adj},i)=>{
  const l1=outline(a,114,-1.6), l2=outline(b,114,-1.6);
  console.log(key,n(l1.width),n(l2.width),l1.top,l1.bot,l2.top,l2.bot);
  const label=a+' '+b;
  const words=l1.draw(0,0)+l2.draw(0,124);
  const body=group(key+'-icon',tr(0,185,art))+group(key+'-label',tr(0,463,words));
  const w=2*Math.ceil(Math.max(l1.width,l2.width,iw-32)/2+24);
  formula+=group(key,tr(x,0,body));
  add('0'+(i+4)+'_'+key,label,w,H,tr(w/2,0,body));
  icon(key,label,iw,ih,art,adj);
  add('Labels/'+key,label,w,252,tr(w/2,106,words));
});
formula+=group('plus',tr(595,283,plus))+group('arrow',tr(1345,283,arrow));
const summary='Limited Data + Learning Method → Action Generalization';
add('02_Formula',summary,W,H,formula);
for(const [t,short] of [['A New Learning Paradigm',false],['A New Paradigm',true]]){
 const name=short?'Short_Title/':'';
 const txt=outline(t,133,-1.9);
 const gap=44;
 const scale=.64;
 const titleW=2*Math.ceil((txt.width+gap+224*scale)/2);
 const title=group('paradigm-icon',tr(-titleW/2+108*scale,-43,change,scale))+group('paradigm-label',txt.draw(titleW/2-txt.width/2,0));
 add(name+'01_KODA_Paradigm',t+' — '+summary,W,884,tr(W/2,162,title)+tr(0,244,formula));
 add(name+'03_Title',t,titleW+60,228,tr((titleW+60)/2,158,title));
 add('Labels/'+(short?'A_New_Paradigm':'A_New_Learning_Paradigm'),t,Math.ceil(txt.width+50),180,txt.draw((txt.width+50)/2,121));
}
(async()=>{
 for(const {name,label,w,h,body,raw,density} of jobs){
  const out=(ext)=>path.join(folder,ext.toUpperCase(),name+'.'+ext);
  for(const ext of ['svg','png'])fs.mkdirSync(path.dirname(out(ext)),{recursive:true});
  fs.writeFileSync(out('svg'),raw);
  await sharp(Buffer.from(raw),{density}).png({compressionLevel:8}).toFile(out('png'));
  if(name==='01_KODA_Paradigm'||name==='Short_Title/01_KODA_Paradigm'){
   await sharp(out('png')).resize({width:1440}).flatten({background:'white'}).png().toFile(path.join(folder,name.startsWith('Short')?'Preview_Short.png':'Preview.png'));
  }
 }
 console.log('SVG/PNG pairs:',jobs.length);
})().catch(err=>{console.error(String(err).slice(0,220));process.exitCode=1;});

