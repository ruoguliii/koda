"""CAD motion plate renderer. World: millimetres. Design canvas: 1920 x 1080."""
from rig import *
import moderngl as gl
from collections import defaultdict
from dataclasses import dataclass
from math import sin,cos,radians,pi
from pose_library import BUILTINS
from blink_motion import CLOSED

def smooth(a,b,x):
    v=max(0.,min(1.,(x-a)/(b-a)))
    return v*v*(3.-2*v)
def mix(a,b,p):
    return np.asarray(a)*(1-p)+np.asarray(b)*p
def rot(az,el):
    a,b=map(radians,(az,el))
    return V(cos(a)*cos(b),sin(a)*cos(b),sin(b))
def rgb(s):
    return tuple(c/255. for c in bytes.fromhex(s.strip('#')))
def mat(code,metal=.15):
    return (*rgb(code),metal)

STEEL=mat('a3b5c5',.82)
ALU=mat('ccd6dd',.64)
DARK=mat('334559',.73)
CARBON=mat('283645',.36)
IRIS=mat('151d28',.47)
NAVY=mat('405e74',.45)
BLUE=mat('4694cf',.35)
GOLD=mat('ffbd33',.54)
AMBER=mat('ffc20d',.03)
ORANGE=mat('ff7a3c',.45)
TEAL=mat('15c7ba',.44)
ICE=mat('8ee4f5',.55)
IVORY=mat('ffeda0',.05)
WHITE=mat('fafbff',.06)
SAND=mat('a26143',.09)
def base(n,part,piece,mesh,body):
    if n==101:return mat('252a33',.12)
    if n in (100,98,251,272,428,710):return AMBER
    if n in (77,120) or 'foot' in mesh.lower():return IVORY
    if n in (76,119):return SAND
    if part in (158,184):return WHITE
    if '_Camera' in mesh:return IRIS
    if 'Cap_U' in mesh or 'Cap_D' in mesh:return mat('ffb92a',.16)
    if piece=='out':return ALU
    if piece=='idler':return STEEL
    if piece=='case':return CARBON
    if 'Pinion' in mesh:return GOLD
    if 'Rack' in mesh:return TEAL
    if 'Band' in mesh:return ALU
    if 'Pad' in mesh:return ORANGE
    if 'Crank' in mesh:return ORANGE
    if 'ReamedLink' in mesh:return GOLD
    if 'SaddleFork' in mesh:return TEAL
    if 'Cowl' in mesh:return NAVY
    if 'Boom' in mesh or 'PitchFork' in mesh:return TEAL
    if 'Cradle' in mesh:return GOLD
    if 'Bridge' in mesh or 'Frame' in mesh:return ALU
    if n==133:return TEAL
    if n==42:return NAVY
    if n==92:return TEAL
    if n in (66,75,93):return NAVY
    if n<24:return ALU
    if 'M2' in mesh or 'M3' in mesh or 'M4' in mesh:return mat('8299ae',.82)
    return STEEL

def assembly(n,y):
    if n<=23:return 'base'
    if n<=42 or 78<=n<=92 or 134<=n<=163:return 'neck'
    if n<67 or n==93:return 'spine'
    if n<=75 or n==118:return 'hinge'
    if n<=77:return 'upper'
    if n==98 or 106<=n<=117:return 'rear'
    if n==100:return 'face'
    if n==101:return 'crest'
    if n<=105:return 'keeper'
    if n<=133:return 'lower'
    if n==271:return 'cowlD'
    if n==408:return 'cowlU'
    if n==383:return 'bridge'
    return 'eyeA' if y>0 else 'eyeB'

@dataclass
class Part:
    i:int
    n:int
    piece:str
    mesh:str
    body:str
    group:str
    color:tuple
    k:int

class Cam:
    def __init__(self,center,view,scale,xy=(960,540),box=None,dist=4500,up=(0,0,1)):
        self.center=np.array(center)
        self.xy=np.array(xy,dtype='f8')
        self.scale=float(scale)
        self.box=box
        self.dist=float(dist)
        self.z=norm(np.array(view,dtype='f8'))
        self.x=norm(np.cross(up,self.z))
        self.y=np.cross(self.z,self.x)
        self.R=np.array([self.x,self.y,self.z])
    def project(self,p):
        v=(np.asarray(p)-self.center)@self.R.T
        return self.xy+v[...,:2]*[self.scale,-self.scale]/(1-v[...,2:]/self.dist)
    def position(self,point):
        return tuple(self.project(point).tolist())

VS="""
#version 430
in vec3 pos, normal;
in vec4 r0,r1,r2,mat;
uniform vec4 projection;
uniform float dist;
uniform vec4 cut;
uniform float cutmat;
out vec3 n;
flat out vec4 col;
out float depth;
void main() {
    mat3 R=transpose(mat3(r0.xyz,r1.xyz,r2.xyz));
    vec3 p=R*pos+vec3(r0.w,r1.w,r2.w);
    gl_ClipDistance[0]=(abs(mat.w-cutmat)<.0004)? dot(cut,vec4(p,1.)):1.;
    float w=1.-p.z/dist;
    gl_Position=vec4(projection.xy*p.xy+w*projection.zw,-p.z/dist,w);
    n=R*normal;
    col=mat;
    depth=p.z*projection.x*960.;
}
"""
FS="""
#version 430
in vec3 n;
in float depth;
flat in vec4 col;
uniform vec3 lens;
uniform vec4 oval;
layout(location=0) out vec4 geom;
layout(location=1) out vec4 albedo;
void main(){
    if(lens.z>0. && distance(gl_FragCoord.xy,lens.xy)>lens.z) discard;
    if (oval.z>0. && length((gl_FragCoord.xy-oval.xy)/oval.zw)>1.) discard;
    vec3 N=normalize(n);
    if(N.z<-.08) N=-N;
    geom=vec4(N,depth);
    albedo=col;
}
"""
FULL="""
#version 430
out vec2 uv;
void main(){
   vec2 v=vec2((gl_VertexID<<1)&2, gl_VertexID&2);
   uv=v;
   gl_Position=vec4(v*2.-1.,0.,1.);
}
"""
AO="""
#version 430
in vec2 uv;
uniform sampler2D geo;
uniform sampler2D surf;
uniform float quality;
layout(location=0) out vec4 outpixel;
float rand(vec2 p){return fract(52.982*fract(dot(p,vec2(.06711056,.00583715))));}
void main(){
    vec4 g=texture(geo,uv);
    if(dot(g.xyz,g.xyz)<.1) {outpixel=vec4(0.);return;}
    vec3 n=normalize(g.xyz);
    float occlusion=0.;
    vec2 base=vec2(1./1920.,1./1080.);
    float a=rand(floor(gl_FragCoord.xy))*6.28318;
    vec2 dir=vec2(cos(a),sin(a));
    const mat2 turn=mat2(-.73737,.67549,-.67549,-.73737);
    int taps=int(quality);
    for(int j=0;j<taps;j++){
        float phase=(float(j)+.25)/quality;
        vec2 v=dir*(1.35+phase*phase*43.);
        vec4 h=texture(geo,uv+v*base);
        vec3 delta=vec3(v,h.a-g.a);
        float r2=dot(delta,delta);
        float facing=max(0.,dot(n,delta)*inversesqrt(r2)-.092);
        occlusion+=facing*max(0.,1.-r2*(1./5900.))*step(.15,dot(h.xyz,h.xyz));
        dir=turn*dir;
    }
    outpixel=vec4(n*.5+.5,clamp(1.-occlusion*(3.95/quality),.20,1.));
}
"""

LIGHT="""
#version 430
in vec2 uv;
uniform sampler2D geo,surf,ao;
uniform float invscale;
uniform float gain;
uniform int cutaway;
uniform float emphasis;
uniform sampler2D ghost, foundation, ghostMat;
uniform float skinView;
layout(location=0) out vec4 color;
float sat(float a){return clamp(a,0.,1.);}
float sq(float x){return x*x;}
float band(float v,float mid,float width){return exp(-sq((v-mid)/width));}
vec3 backdrop(vec2 st){
    vec2 p=(st-vec2(.53,.57))*vec2(1.30,1.);
    float t=exp(-dot(p,p)*3.8);
    return mix(vec3(.038,.062,.095),vec3(.155,.219,.275),t)+vec3(.006,.012,.022)*st.y;
}
void main(){
    vec4 g=texture(geo,uv);
    bool empty=dot(g.xyz,g.xyz)<.1;
    if(empty && cutaway==0){color=vec4(backdrop(uv),1.);return;}
    vec4 c=texture(surf,uv);
    vec3 n=normalize(g.xyz);
    vec2 du=1./vec2(textureSize(geo,0));
    float occ=0., wt=0.;
    for(int a=-1;a<=1;a++) for(int b=-1;b<=1;b++){
        vec2 p=uv+du*vec2(a,b)*1.15;
        vec4 other=texture(ao,p);
        float q=max(dot(other.rgb*2.-1.,n),0.);
        float k=q*q*step(.05,other.a);
        wt+=k; occ+=k*other.a;
    }
    occ=occ/max(.01,wt);
    vec3 V=vec3(0.,0.,1.);
    vec3 L=normalize(vec3(-.49,.76,.53));
    vec3 side=normalize(vec3(.84,.45,.18));
    vec3 rim=normalize(vec3(.35,.55,-.74));
    float bounce=.5+.5*n.y;
    float m=c.a;
    vec3 base=pow(c.rgb,vec3(2.2));
    vec3 hemi=mix(vec3(.135,.165,.202),vec3(.52,.55,.60),bounce);
    vec3 diffuse=base*(hemi+.79*sat(dot(n,L))*vec3(1.055,1.,.93)
                      +.20*sat(dot(n,side))*vec3(.75,.87,1.)+.12*sat(n.z));
    vec3 R=reflect(-V,n);
    float nl=sat(dot(n,normalize(V+L)));
    float spec=.70*pow(nl,46.)+.31*pow(nl,12.);
    float br=band(R.x,-.68,.20)*band(R.y,.56,.33)*sat(R.z+.8);
    float panel=band(R.x,.77,.115)*band(R.y,.16,.63)*sat(R.z+.48);
    float overhead=band(R.y,.90,.12)*(.65+.35*R.x);
    float strips=br+panel*.68+overhead*.81+.28*band(R.y,-.80,.08);
    float f=pow(1.-sat(n.z),3.);
    vec3 reflectance=mix(vec3(.045),base*.57+.24,m);
    vec3 shine=(1.12*spec+strips*(.85+1.02*m))*reflectance;
    vec3 edge=vec3(.75,.9,1.)*(1.15*pow(sat(dot(n,rim)),3.)+(.16+.22*m)*f);
    vec3 lit=(diffuse*(1.-m*.34)+shine+edge)*pow(occ,1.22);
    lit*=gain;
    vec3 outc=pow(max(vec3(0.),lit),vec3(.454545));
    outc=mix(outc,.86+.14*(1.-exp(-max(outc-.86,0.)*6.5)),step(.86,outc));
    if(cutaway>0){
        vec3 bg=backdrop(uv);
        if(empty) outc=bg;
        if(cutaway==1){
            // A separate depth-tested layer for the anatomical exterior.
            vec4 s=texture(ghost,uv);
            if(dot(s.xyz,s.xyz)>.1 && (empty || s.a>g.a)){
                float rim=pow(1.-clamp(abs(s.z),0.,1.),2.8);
                vec3 tint=mix(vec3(.48,.75,.91),vec3(.91,.98,1.),rim);
                float lit=.66+.26*sat(dot(s.xyz,normalize(vec3(-.3,.7,.6))));
                vec3 xray=mix(outc,tint*lit,.23+.57*rim);
                vec3 src=texture(ghostMat,uv).rgb;
                bool sclera=src.b>.8;
                float shellLight=.65+.34*sat(dot(s.xyz,normalize(vec3(-.3,.55,.65))));
                vec3 skin=mix(outc,src*shellLight+.055*rim,sclera?.955:(.46+.42*rim));
                outc=mix(xray,skin,skinView);
            }
        }else{
            // Fade the remaining structure to reveal the selected transmission.
            vec3 complete=texture(foundation,uv).rgb;
            float x=uv.x*1920.;
            if(x<826.){
                outc=mix(complete,outc,emphasis*(empty?.895:.985));
                float pad=smoothstep(0.,94.,x)*(1.-smoothstep(731.,815.,x));
                pad*=smoothstep(164.,213.,uv.y*1080.)*(1.-smoothstep(860.,930.,uv.y*1080.));
                outc=mix(bg,outc,pad);
            }else outc=complete;
        }
    }
    color=vec4(outc,1.);
}
"""

FINAL="""
#version 430
in vec2 uv;
uniform sampler2D rgb;
uniform int n;
layout(location=0) out vec4 color;
void main(){
    vec3 c=vec3(0.);
    if(n==1 || n==2)c=texture(rgb,vec2(uv.x,1.-uv.y)).rgb;
    else{
        vec2 d=1./vec2(textureSize(rgb,0));
        for(int a=0;a<n;a++)for(int b=0;b<n;b++)
            c+=texture(rgb,vec2(uv.x,1.-uv.y)+d*(vec2(a,b)-(n-1)*.5)).rgb;
        c/=float(n*n);
    }
    float grain=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
    color=vec4(c+(grain-.5)*.0037,1.);
}
"""

class Engine:
    def __init__(self,width=1920,ss=2,taps=24):
        self.width=width
        self.height=width*9//16
        self.size=width*ss,self.height*ss
        self.ss=ss
        self.ctx=c=gl.create_standalone_context(require=430)
        self.pr=p=c.program(vertex_shader=VS,fragment_shader=FS)
        self.geo=c.texture(self.size,4,dtype='f4')
        self.surf=c.texture(self.size,4)
        self.ao=c.texture(self.size,4)
        self.rgb=c.texture(self.size,4)
        for obj in (self.geo,self.surf,self.ao):
            obj.filter=gl.NEAREST,gl.NEAREST
            obj.repeat_x=obj.repeat_y=False
        self.rgb.filter=gl.LINEAR,gl.LINEAR
        self.gbuffer=c.framebuffer((self.geo,self.surf),c.depth_renderbuffer(self.size))
        self.passes=[]
        for frag,tex,ins,kw in [
            (AO,self.ao,{'geo':self.geo},{'quality':float(taps)}),
            (LIGHT,self.rgb,{'geo':self.geo,'surf':self.surf,'ao':self.ao},{'gain':1.}),
            (FINAL,c.texture((self.width,self.height),4),{'rgb':self.rgb},{'n':ss})]:
            prog=c.program(vertex_shader=FULL,fragment_shader=frag)
            for k,v in kw.items():prog[k].value=v
            for j,k in enumerate(ins):prog[k].value=j
            self.passes.append((c.framebuffer([tex]),c.vertex_array(prog,[]),list(ins.values())))
        self.light=self.passes[1][1].program
        self.light['cutaway'].value=0
        self.light['ghost'].value=3
        self.light['foundation'].value=4
        self.light['ghostMat'].value=5
        self.m,self.d=load()
        m=self.m
        self.skin=EyeSurface(m)
        self.skin.apply(self.d)
        self.parts=[]
        self.ids=defaultdict(list)
        for i in range(m.ngeom):
            n=int(m.geom(i).name[1:5])
            k=m.geom_dataid[i]
            piece=m.geom(i).name[6:]
            mesh=m.mesh(k).name
            body=m.body(m.geom_bodyid[i]).name
            col=base(n,int(mesh[1:4]),piece,mesh,body)
            a=Part(i,n,piece,mesh,body,assembly(n,self.d.geom_xpos[i,1]),col,k)
            self.parts.append(a)
            self.ids[n].append(i)
        self.vaos=[]
        self.vbos=[]
        self.ibufs=[]
        self.faces=[]
        self.dyn=set(self.skin.geometry)
        for k in range(m.nmesh):
            f=m.mesh_faceadr[k]
            slices=slice(f,f+m.mesh_facenum[k])
            self.faces.append((m.mesh_face[slices].ravel(),m.mesh_facenormal[slices].ravel()))
            verts=self.vertices(k)
            buf=c.buffer(verts.tobytes(),dynamic=k in self.dyn)
            inst=c.buffer(reserve=64*900,dynamic=True)
            self.vbos.append(buf)
            self.ibufs.append(inst)
            self.vaos.append(c.vertex_array(p,[(buf,'3f 3f','pos','normal'),(inst,'4f 4f 4f 4f /i','r0','r1','r2','mat')]))
        self.moves=np.zeros((m.ngeom,3))
        self.centers=self.d.geom_xpos.copy()*1000.
        self.colors=np.array([a.color for a in self.parts])
        self.err=0
        self.risk=[]
    def vertices(self,k):
        m=self.m
        a,b=m.mesh_vertadr[k],m.mesh_normaladr[k]
        iv,ino=self.faces[k]
        xyz=m.mesh_vert[a+iv]*1000
        normals=m.mesh_normal[b+ino].copy()
        if k not in self.dyn:
            # Preserve mechanical edges at shoulders, countersinks and gear teeth.
            p,q,r=xyz.reshape(-1,3,3).transpose(1,0,2)
            fn=np.cross(q-p,r-p)
            fn/=np.maximum(np.linalg.norm(fn,axis=1,keepdims=True),1e-12)
            fn=np.repeat(fn,3,axis=0)
            crease=np.einsum('ij,ij->i',fn,normals)<.945
            normals[crease]=fn[crease]
        return np.column_stack((xyz,normals)).astype('f4')
    def pose(self,vals):
        self.err=set_angles(self.m,self.d,vals)
        self.skin.apply(self.d)
        self.risk=self.skin.risks
        self.skin.upload(lambda k:self.vbos[k].write(self.vertices(k).tobytes()))
        self.moves[:]=0
        self.colors[:]=[a.color for a in self.parts]
    def loc(self,n):
        i=self.ids[n][0]
        return self.d.geom_xpos[i]*1000+self.moves[i]
    def joint(self,name):return self.d.joint(name).xanchor.copy()*1000.
    def axis(self,name):return self.d.joint(name).xaxis.copy()
    def angle(self,name):return math.degrees(self.d.joint(name).qpos[0])
    def begin(self):
        self.gbuffer.use()
        self.ctx.enable_only(gl.DEPTH_TEST)
        self.gbuffer.clear(0,0,0,0)
    def draw(self,camera,choose):
        inds=defaultdict(list)
        m=self.m
        for a in self.parts:
            if choose(a):inds[a.k].append(a.i)
        R=camera.R
        pos=(self.d.geom_xpos*1000+self.moves-camera.center)@R.T
        rot=R@self.d.geom_xmat.reshape(-1,3,3)
        rows=np.empty((m.ngeom,4,4),'f4')
        rows[:,:3,:3]=rot
        rows[:,:3,3]=pos
        rows[:,3,:]=self.colors
        self.pr['projection'].value=(camera.scale/960,camera.scale/540,camera.xy[0]/960-1,1-camera.xy[1]/540)
        self.pr['dist'].value=camera.dist
        if hasattr(camera,'clip'):
            point,normal,material=camera.clip
            n=R@normal
            self.pr['cut'].value=(*n,float(np.dot(normal,camera.center-point)))
            self.pr['cutmat'].value=material
            self.ctx.enable_direct(0x3000)
        else:self.pr['cutmat'].value=-1.
        self.pr['lens'].value=tuple(np.array([1520.,543.,321.])*self.size[0]/1920) if getattr(camera,'lens',False) else (0,0,0)
        self.pr['oval'].value=tuple(np.asarray(getattr(camera,'oval',(0.,0.,0.,0.)))*self.size[0]/1920)
        if camera.box:
            x,y,w,h=camera.box
            self.ctx.scissor=tuple(round(a*self.size[0]/1920) for a in (x,1080-y-h,w,h))
        for k,ii in inds.items():
            self.ibufs[k].write(rows[ii].tobytes())
            self.vaos[k].render(instances=len(ii))
        self.ctx.scissor=None
        self.ctx.disable_direct(0x3000)
    def shade(self,passes):
        self.ctx.enable_only(0)
        for target,vao,textures in passes:
            target.use()
            for i,t in enumerate(textures):t.use(i)
            vao.render(vertices=3)
    def end(self):
        self.shade(self.passes)
        return bytearray(self.passes[-1][0].read(components=4,alignment=1))
    def reveal(self,left,right,exterior,mechanism,face,drives,emphasis,skinView=0.):
        ctx=self.ctx
        if not hasattr(self,'shell_buffer'):
            self.shell=ctx.texture(self.size,4,dtype='f2')
            self.underlay=ctx.texture(self.size,4)
            self.shell.filter=self.underlay.filter=gl.NEAREST,gl.NEAREST
            self.shell_material=ctx.texture(self.size,4)
            self.shell_material.filter=gl.NEAREST,gl.NEAREST
            self.shell_buffer=ctx.framebuffer((self.shell,self.shell_material),ctx.depth_renderbuffer(self.size))
            self.scene_buffer=ctx.framebuffer((self.underlay,))
        self.shell_buffer.use()
        ctx.enable_only(gl.DEPTH_TEST)
        self.shell_buffer.clear(0,0,0,0)
        self.draw(left,exterior)
        self.begin()
        self.draw(left,mechanism)
        self.draw(right,face)
        self.shell.use(3)
        self.shell_material.use(5)
        self.light['skinView'].value=skinView
        self.light['cutaway'].value=1
        self.shade(self.passes[:2])
        ctx.copy_framebuffer(self.scene_buffer,self.passes[1][0])
        self.begin()
        if emphasis>0:self.draw(left,drives)
        self.underlay.use(4)
        self.light['cutaway'].value=2
        self.light['emphasis'].value=emphasis
        raw=self.end()
        self.light['cutaway'].value=0
        return raw
    def render(self,camera,choose=lambda a:True):
        self.begin()
        self.draw(camera,choose)
        return self.end()

if __name__=='__main__':
    from PIL import Image
    E=Engine(1280,2,20)
    def test(name,camera,mask=lambda a:True):
        t=time.time()
        raw=E.render(camera,mask)
        print(name,time.time()-t)
        Image.frombytes('RGBA',(E.width,E.height),bytes(raw)).save(name+'.png')
    E.pose({})
    test('front',Cam((55,0,490),rot(24,10),1.94))
    test('inner',Cam((60,0,484),rot(30,18),2.4),lambda a:a.n>23 and a.group in ('eyeA','eyeB','bridge','neck','spine','hinge','lower') and 'Skin' not in a.mesh and 'Knit' not in a.mesh)
    test('u4',Cam((38,80,555),rot(107,16),7.4),lambda a:a.body.startswith('A_U4') or a.n==474)
    test('blink',Cam((84,55,504),rot(-64,8),4.65),lambda a:a.body.startswith(('A_Blink','A_Gaze')) or a.n in (482,493,497))
