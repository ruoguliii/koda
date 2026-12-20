// KODA inspection cameras and display masks. World units are metres.
const radians = Math.PI / 180;
const add = (a,b,f=1) => a.map((x,i) => x+f*b[i]);
const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const xyz = m => [m[12],m[13],m[14]];
const clamp = (x,a,b) => Math.max(a,Math.min(x,b));
const transform = (m,p) => xyz(m).map((x,i) => x+m[i]*p[0]+m[i+4]*p[1]+m[i+8]*p[2]);

function preset(key, bodies, joint) {
  const pos = n => xyz(bodies[n]), loc=[.06,0,.36], a=pos('A_Gaze_Yaw'), b=pos('B_Gaze_Yaw');
  const views = {
    all:[loc,1.53,214,-14], front:[loc,1.52,180,-3], side:[loc,1.52,270,-5],
    head:[transform(bodies.neck_pitch,[.125,-.034,.099]),1.01,210,-9],
    neck:[add(pos('neck_roll'),[.049,0,-.012]),.447,307,8],
    legs:[[.021,0,.148],.80,213,-13],
    eyes:[add(add(a,add(b,a,-1),.5),[0,0,.005]),.552,180,-2],
    eyeA:[a,.39,204,-6], eyeB:[b,.39,156,-6]
  };
  if(key!=='focus' || !joint) return views[key] ?? views.all;
  if (/^[AB]_/.test(joint)) {
    const left=joint[0]==='A', c=left?a:b;
    if (/^[AB]_[UD]/.test(joint))
      return [add(c,add(pos(joint+'_pinion'),c,-1),.65),.316,left?296:64,joint[2]==='U'?-34:23];
    return [c,.357,left?211:149,-13];
  }
  if (joint.startsWith('neck')) return views.neck;
  if (joint==='jaw') return [add(pos(joint),[.089,-.013,-.04]),.71,234,-1];
  return [pos(joint),.387,joint.startsWith('left')?244:116,-10];
}

function basis(cam) {
  const a=cam.az*radians, b=cam.el*radians, c=Math.cos(a), s=Math.sin(a);
  const forward=[c*Math.cos(b),s*Math.cos(b),Math.sin(b)];
  return {forward,right:[s,-c,0],up:[-c*Math.sin(b),-s*Math.sin(b),Math.cos(b)],
          eye:add(cam.center,forward,-cam.dist)};
}

function projection(cam,width,height,fov) {
  const {forward:f,right:r,up:u,eye:e}=basis(cam);
  const y=1/Math.tan(fov*radians/2), x=y*height/width;
  const near=.00188, far=11.28, z=(far+near)/(far-near);
  const mat=new Float32Array(16);
  for (let j=0;j<3;j++) mat.set([x*r[j],y*u[j],z*f[j],f[j]],j*4);
  mat.set([-x*dot(r,e),-y*dot(u,e),-z*dot(f,e)-2*far*near/(far-near),-dot(f,e)],12);
  function screen(p) {
    const q=add(p,e,-1), d=dot(q,f);
    return d<=near ? null : [(1+x*dot(q,r)/d)*width/2,(1-y*dot(q,u)/d)*height/2];
  }
  return {mat,eye:e,forward:f,right:r,up:u,screen};
}

function program(gl,vs,fs) {
  const p=gl.createProgram();
  for (const [type,code] of [[gl.VERTEX_SHADER,vs],[gl.FRAGMENT_SHADER,fs]]) {
    const s=gl.createShader(type);
    gl.shaderSource(s,'#version 300 es\nprecision highp float;\n'+code);
    gl.compileShader(s);
    if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s));
    gl.attachShader(p,s);
    gl.deleteShader(s);
  }
  gl.linkProgram(p);
  if(!gl.getProgramParameter(p,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p));
  const uniforms={};
  for(let i=0;i<gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);i++) {
    const name=gl.getActiveUniform(p,i).name;
    uniforms[name]=gl.getUniformLocation(p,name);
  }
  return {p,...uniforms};
}

function shaders(gl) {
  const surface=program(gl,`
    layout(location=0) in vec3 position;
    layout(location=1) in vec3 normal;
    uniform mat4 vp, model;
    out vec3 n, world;
    void main(){
      n=mat3(model)*normal;
      vec4 pt=model*vec4(position,1.);
      world=pt.xyz;
      gl_Position=vp*pt;
    }`,`
    in vec3 n, world;
    uniform vec4 material;
    uniform vec3 eye, key;
    out vec4 color;
    void main(){
      vec3 N=normalize(n), V=normalize(eye-world);
      if(!gl_FrontFacing) N=-N;
      float lambert=max(0.,dot(N,key));
      float front=max(0.,dot(N,V));
      float spec=pow(max(0.,dot(N,normalize(key+V))),40.);
      float rim=pow(1.-min(1.,front),3.);
      vec3 ambient=mix(vec3(.43,.44,.495),vec3(.65,.68,.73),.5+.5*N.z);
      vec3 rgb=material.rgb*(ambient+.33*lambert+.20*front);
      rgb+=vec3(.095*spec)+vec3(.068,.092,.12)*rim;
      color=vec4(rgb,material.a);
    }`);
  const floor=program(gl,`
    uniform mat4 vp;
    out vec2 pos;
    void main(){
      pos=vec2((gl_VertexID&1)==0?-1.:1.,gl_VertexID<2?-1.:1.)*1.35;
      gl_Position=vp*vec4(pos,-.001,1.);
    }`,`
    in vec2 pos;
    uniform vec3 footA, footB;
    out vec4 color;
    float shadow(vec3 p){
      vec2 q=(pos-p.xy)/vec2(.122,.094);
      return exp(-dot(q,q)*1.55)*exp(-max(0.,p.z-.02)*17.);
    }
    void main(){
      vec2 uv=pos*10., grid=abs(fract(uv-.5)-.5)/max(fwidth(uv),vec2(.0001));
      float line=1.-smoothstep(.0,.86,min(grid.x,grid.y));
      float fade=1.-smoothstep(.19,1.2,length(pos));
      float a=.135*line*fade+.25*(shadow(footA)+shadow(footB))+.08*exp(-dot(pos,pos)*12.);
      color=vec4(.23,.34,.43,a);
    }`);
  return {surface,floor};
}

// Normals of the four moving surfaces use the same triangle area weighting as EyeSurface.
function normals(v,idx,out) {
  out.fill(0);
  for (let k=0;k<idx.length;k+=3) {
    const i=idx[k]*3,j=idx[k+1]*3,h=idx[k+2]*3;
    const a=v[j]-v[i],b=v[j+1]-v[i+1],c=v[j+2]-v[i+2];
    const d=v[h]-v[i],e=v[h+1]-v[i+1],f=v[h+2]-v[i+2];
    const x=b*f-c*e,y=c*d-a*f,z=a*e-b*d;
    out[i]+=x;out[i+1]+=y;out[i+2]+=z;
    out[j]+=x;out[j+1]+=y;out[j+2]+=z;
    out[h]+=x;out[h+1]+=y;out[h+2]+=z;
  }
  for (let i=0;i<out.length;i+=3) {
    const l=Math.hypot(out[i],out[i+1],out[i+2])||1;
    out[i]/=l;out[i+1]/=l;out[i+2]/=l;
  }
}

export async function loadGeometry(model) {
  const response=await fetch('./mesh.bin.gz');
  if(!response.ok) throw Error('mesh.bin.gz · '+response.status);
  let data=await response.arrayBuffer();
  if(new Uint8Array(data)[0]===31 && data.byteLength!==model.bytes) {
    data=await new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  }
  if(data.byteLength!==model.bytes) throw Error('mesh.bin.gz · size mismatch');
  const positions=new Map();
  const meshes=model.meshes.map(([start,nv,nf,mask],k)=>{
    const v=new Float32Array(data,start,3*nv);
    positions.set(k,v);
    const normal=new Int16Array(data,start+12*nv,3*nv);
    const idx=new Uint16Array(data,start+18*nv,3*nf);
    return {v,normal,idx,mask};
  });
  return {positions,meshes};
}

function upload(gl,meshes) {
  function buffer(target,data) {
    const buf=gl.createBuffer();
    gl.bindBuffer(target,buf);
    gl.bufferData(target,data,gl.STATIC_DRAW);
    return buf;
  }
  return meshes.map(({v,normal,idx,mask})=>{
    const vao=gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vb=buffer(gl.ARRAY_BUFFER,v);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0,3,gl.FLOAT,false,0,0);
    const nb=buffer(gl.ARRAY_BUFFER,normal);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1,3,gl.SHORT,true,0,0);
    buffer(gl.ELEMENT_ARRAY_BUFFER,idx);
    gl.bindVertexArray(null);
    let updated;
    function refresh() {
      updated??=new Float32Array(v.length);
      normals(v,idx,updated);
      gl.bindVertexArray(vao);
      gl.bindBuffer(gl.ARRAY_BUFFER,vb);
      gl.bufferSubData(gl.ARRAY_BUFFER,0,v);
      gl.bindBuffer(gl.ARRAY_BUFFER,nb);
      gl.bufferData(gl.ARRAY_BUFFER,updated,gl.DYNAMIC_DRAW);
      gl.vertexAttribPointer(1,3,gl.FLOAT,false,0,0);
      gl.bindVertexArray(null);
    }
    return {vao,mask,count:idx.length,refresh};
  });
}

const alpha=[[1,1,1,1],[1,.115,.28,.55],[1,0,.075,.085]];

export function createView(canvas,overlay,model,meshes,onCamera,onError) {
  const gl=canvas.getContext('webgl2',{alpha:true,antialias:true,premultipliedAlpha:true});
  if(!gl) throw Error('WebGL 2');
  const ctx=overlay.getContext('2d');
  const gpu=upload(gl,meshes), {surface:s,floor}=shaders(gl);
  const parts=model.ids.map((id,i)=>{
    const body=model.rig.chain[model.rig.geoms[i][0]][0];
    const owner=body.replace(/_(pinion|crank|coupler)$/,'');
    const mesh=gpu[id];
    return {i,id,owner,mesh,rgb:model.colors[i]};
  });
  // Draw large occluders first in solid mode, then smaller mechanisms.
  parts.sort((a,b)=>b.mesh.mask-a.mesh.mask || a.id-b.id);
  const feet=[5,12].map(id=>model.ids.indexOf(id));
  const cam={};
  let pose, selected, mode=0, highlight=false, axis=false, pending=0, viewName='all';
  const schedule=()=>{if(!pending)pending=requestAnimationFrame(draw);};
  function camera(name) {
    if(!pose) return;
    viewName=name;
    [cam.center,cam.dist,cam.az,cam.el]=preset(name,pose.bodies,selected);
    cam.dist*=Math.max(1,.94*canvas.clientHeight/Math.max(1,canvas.clientWidth));
    onCamera(name);
    schedule();
  }
  function manual() {
    if(viewName)onCamera(null);
    viewName=null;
    schedule();
  }
  function zoom(factor) {cam.dist=clamp(cam.dist*factor,.04,5);manual();}
  function pan(dx,dy) {
    const {right,up}=basis(cam);
    const q=2*cam.dist*Math.tan(model.fov*radians/2)/canvas.clientHeight;
    cam.center=add(add(cam.center,up,q*dy),right,-q*dx);
  }
  function drawOverlay(proj,w,h,scale) {
    ctx.setTransform(scale,0,0,scale,0,0);
    ctx.clearRect(0,0,w,h);
    // Small orientation tripod
    const cx=41,cy=h-42;
    const axes=['X','Y','Z'].map((label,i)=>({x:proj.right[i],y:-proj.up[i],z:proj.forward[i],
       label,color:['#d05649','#108b79','#407dd3'][i]})).sort((a,b)=>b.z-a.z);
    ctx.lineWidth=2;ctx.lineCap='round';
    ctx.font='bold 11px Segoe UI, sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';
    for(const {x,y,color,label} of axes) {
      ctx.strokeStyle=color;ctx.fillStyle=color;
      ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(cx+20*x,cy+20*y);ctx.stroke();
      ctx.fillText(label,cx+29*x,cy+29*y);
    }
    if(!axis||!selected) return;
    const {anchor:c,axis:a}=pose.joints[selected];
    const len=/^[AB]_/.test(selected)?.079:selected.startsWith('neck')?.159:.107;
    const start=proj.screen(add(c,a,-len)),end=proj.screen(add(c,a,len)),mid=proj.screen(c);
    if(!mid||!start||!end)return;
    const angle=Math.atan2(end[1]-start[1],end[0]-start[0]);
    for(const [color,width] of [['white',5],['#ee492a',2.5]]) {
      ctx.strokeStyle=color;ctx.lineWidth=width;ctx.beginPath();
      ctx.moveTo(...start);ctx.lineTo(...end);
      for (const t of [angle-.48,angle+.48]) {
        ctx.moveTo(...end);ctx.lineTo(end[0]-12*Math.cos(t),end[1]-12*Math.sin(t));
      }
      ctx.stroke();
    }
    ctx.fillStyle='white';ctx.beginPath();ctx.arc(...mid,4,0,Math.PI*2);ctx.fill();ctx.stroke();
  }
  function draw() {
    pending=0;
    const w=canvas.clientWidth,h=canvas.clientHeight,scale=Math.min(2,devicePixelRatio);
    if (!pose||!w||!h||!cam.dist)return;
    const W=Math.round(w*scale),H=Math.round(h*scale);
    if(canvas.width!==W||canvas.height!==H) {
      overlay.width=canvas.width=W;overlay.height=canvas.height=H;
    }
    const pr=projection(cam,w,h,model.fov);
    gl.viewport(0,0,W,H);
    gl.clearColor(0,0,0,0);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    gl.blendFuncSeparate(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA,gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
    if(pr.eye[2]>0 && cam.el<0) {
      gl.disable(gl.DEPTH_TEST);gl.enable(gl.BLEND);gl.useProgram(floor.p);
      gl.uniformMatrix4fv(floor.vp,false,pr.mat);
      gl.uniform3fv(floor.footA,xyz(pose.geoms[feet[0]]));
      gl.uniform3fv(floor.footB,xyz(pose.geoms[feet[1]]));
      gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
    }
    gl.disable(gl.BLEND);gl.enable(gl.DEPTH_TEST);
    gl.useProgram(s.p);
    gl.uniformMatrix4fv(s.vp,false,pr.mat);
    gl.uniform3fv(s.eye,pr.eye);
    const key=add(add(pr.forward.map(x=>-x),pr.right,-.55),pr.up,.8);
    gl.uniform3fv(s.key,key.map(x=>x/Math.hypot(...key)));
    const transparent=[];
    function partDraw({i,rgb,mesh},a,lit) {
      gl.bindVertexArray(mesh.vao);
      gl.uniformMatrix4fv(s.model,false,pose.geoms[i]);
      if(lit)gl.uniform4f(s.material,.025,.81,.69,1);
      else gl.uniform4f(s.material,rgb[0],rgb[1],rgb[2],a);
      gl.drawElements(gl.TRIANGLES,mesh.count,gl.UNSIGNED_SHORT,0);
    }
    for (const part of parts) {
      const {owner,mesh,i}=part;
      const lit=highlight && selected && (owner===selected ||
          (selected.endsWith('_Gaze_Yaw')&&owner===selected[0]+'_Gaze_Pitch')) &&
          !(mode && (mesh.mask===1||mesh.mask===2));
      const a=lit?1:alpha[mode][mesh.mask];
      if(a===1)partDraw(part,a,lit);
      else if(a)transparent.push({part,a,d:dot(xyz(pose.geoms[i]),pr.forward)});
    }
    if(transparent.length) {
      gl.enable(gl.BLEND);gl.depthMask(false);
      transparent.sort((a,b)=>b.d-a.d);
      for(const {part,a} of transparent)partDraw(part,a,false);
      gl.depthMask(true);gl.disable(gl.BLEND);
    }
    gl.bindVertexArray(null);
    drawOverlay(pr,w,h,scale);
    canvas.dataset.rendered='true';
  }
  const pointers=new Map();
  const distance=()=>{const [a,b]=pointers.values();return Math.hypot(a.x-b.x,a.y-b.y);};
  canvas.oncontextmenu=e=>e.preventDefault();
  canvas.onpointerdown=e=>{
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
  };
  canvas.onlostpointercapture=canvas.onpointercancel=canvas.onpointerup=e=>pointers.delete(e.pointerId);
  canvas.onpointermove=e=>{
    const p=pointers.get(e.pointerId);
    if(!p)return;
    const dx=e.clientX-p.x,dy=e.clientY-p.y;
    const prev=pointers.size===2?distance():0;
    p.x=e.clientX;p.y=e.clientY;
    if(prev>0){pan(dx/2,dy/2);zoom(prev/Math.max(1,distance()));}
    else if(e.shiftKey||(e.buttons&6))pan(dx,dy);
    else {
      cam.az-=dx*195/canvas.clientHeight;
      cam.el=clamp(cam.el-dy*155/canvas.clientHeight,-89,89);
    }
    manual();
  };
  canvas.addEventListener('wheel',e=>{
    e.preventDefault();zoom(Math.exp(.0011*e.deltaY*(e.deltaMode?16:1)));
  },{passive:false});
  canvas.ondblclick=()=>camera(selected?'focus':'all');
  canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();onError();});
  new ResizeObserver(()=>viewName?camera(viewName):schedule()).observe(canvas);
  return {
    update(next,dirty) {
      pose=next;
      for(const id of dirty)gpu[id].refresh();
      schedule();
    },
    display(opts) {
      ({selected,mode,highlight,axis}=opts);
      schedule();
    },
    camera,zoom
  };
}
