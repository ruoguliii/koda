using System;using System.IO;using System.Linq;using System.Collections.Generic;using System.Globalization;using SolidWorks.Interop.sldworks;using SolidWorks.Interop.swconst;
class Capture{
static SldWorks sw; static ModelDoc2 m;static AssemblyDoc a;static string main=Path.GetFullPath(@"..\Koda.SLDASM");
static void log(string s){Console.WriteLine(s);File.AppendAllText("cad/capture.log",DateTime.Now.ToString("HH:mm:ss")+" "+s+"\r\n");}
static void ok(bool b,string s){if(!b)throw new Exception(s);}
static double[] T(Component2 c){return (double[])c.Transform2.ArrayData;}
static string vec(double[] q){return q==null?"":string.Join(",",q.Select(x=>x.ToString("R")));}
static Dictionary<string,Component2> top(){return ((object[])a.GetComponents(true)).Cast<Component2>().ToDictionary(z=>z.Name2);}
static Dictionary<string,Component2> tree(Component2 co){return ((object[])co.GetChildren()).Cast<Component2>().ToDictionary(z=>z.Name2.Split('/').Last());}
static void pick(ModelDoc2 d){m=d;a=(AssemblyDoc)d;log(d.GetPathName()+" dirty "+d.GetSaveFlag()+" light "+a.GetLightWeightComponentCount()+" cfg "+m.ConfigurationManager.ActiveConfiguration.Name+" needs "+d.Extension.NeedsRebuild2);}

static string trial=Path.GetFullPath("cad/Koda_ReadOnly_Extract.SLDASM");
static void openCopy(){if(!File.Exists(trial)){ok(!m.GetSaveFlag()&&m.ConfigurationManager.ActiveConfiguration.Name=="H6-Assembly","need saved");File.Copy(main,trial);}
int e=0,w=0;var snap=(ModelDoc2)sw.OpenDoc6(trial,2,67,"H6-Assembly",ref e,ref w);log("Open copy "+e+" "+w);ok(snap!=null&&snap.GetPathName()==trial&&e==0,"copy");pick(snap);if(a.GetLightWeightComponentCount()>0)log("resolve "+a.ResolveAllLightWeightComponents(false));pick(m);}
static void finish(ModelDoc2 doc){sw.CloseDoc(Path.GetFileName(trial));int er=0;if(((ModelDoc2)sw.ActiveDoc).GetPathName()!=main)sw.ActivateDoc3(Path.GetFileName(main),false,2,ref er);}

static IEnumerable<Component2> kids(Component2 c){return (c==null?(object[])a.GetComponents(true):((object[])c.GetChildren()??new object[0])).Cast<Component2>().OrderBy(z=>z.Name2);}
static void parts(string name,Component2 co){var lines=new List<string>{"Name\tSuppression\tVisible\tIsFixed\tTransform\tReferencedConfiguration\tPath\tSolving\tFullName\tColor"};foreach(var c in kids(co)){int s=c.GetSuppression2();string v="";if(s!=0)try{v=vec(T(c));}catch{}lines.Add(string.Join("\t",c.Name2.Split('/').Last(),s,c.Visible,c.IsFixed(),v,c.ReferencedConfiguration,c.GetPathName(),c.Solving,c.Name2,vec(c.MaterialPropertyValues as double[])));}File.WriteAllLines("cad/"+name+".tsv",lines);log(name+" parts "+(lines.Count-1));}
static void mates(string name,Component2 co){var lines=new List<string>{"Name\tType\tError\tAlignment\tLockRotation\tRef1\tRef2\tRefType1\tRefType2\tParams1\tParams2\tExtra\tSuppressed\tWarning\tFullRef1\tFullRef2"};int errors=0;
for(Feature f=co==null?(Feature)m.FirstFeature():co.FirstFeature();f!=null;f=(Feature)f.GetNextFeature()){if(f.GetTypeName2()!="MateGroup")continue;
for(Feature t=f.GetFirstSubFeature()as Feature;t!=null;t=t.GetNextSubFeature()as Feature){
var mate=t.GetSpecificFeature2()as Mate2;if(mate==null)continue;bool w;int e=t.GetErrorCode2(out w);bool sup=t.IsSuppressed();if(e!=0&&!sup)errors++;var nam=new string[2];var full=new string[2];var typ=new string[2];var ps=new string[2];string extra="",lockr="";
try{if(mate.Type==1)lockr=((ConcentricMateFeatureData)t.GetDefinition()).LockRotation.ToString();
if(mate.Type==6||mate.Type==5)extra=vec(new[]{mate.MinimumVariation,mate.MaximumVariation,((Dimension)((DisplayDimension)t.GetFirstDisplayDimension()).GetDimension2(0)).SystemValue});
for(int i=0;i<Math.Min(2,mate.GetMateEntityCount());i++){var me=mate.MateEntity(i);var c=me.ReferenceComponent;full[i]=c==null?"":c.Name2;nam[i]=co==null?full[i]:full[i].Replace(co.Name2+"/","");typ[i]=me.ReferenceType2.ToString();ps[i]=vec(me.EntityParams as double[]);}}catch(Exception ex){extra+=" "+ex.Message;}
lines.Add(string.Join("\t",t.Name,mate.Type,e,mate.Alignment,lockr,nam[0],nam[1],typ[0],typ[1],ps[0],ps[1],extra,sup,w,full[0],full[1]));}}File.WriteAllLines("cad/"+name+"_mates.tsv",lines);log(name+" mates "+(lines.Count-1)+" issues "+errors);}

static Dictionary<string,Component2> groups(){var d=new Dictionary<string,Component2>();d["top"]=null;var h=d["h6"]=top()["Koda-H6R5-1"];foreach(var c in kids(h))if(c.Name2.Contains("Unit-"))d[c.ReferencedConfiguration.Substring(5).ToLowerInvariant()]=c;d["eyes"]=kids(d["head"]).First(c=>c.Name2.Contains("Eyes-"));return d;}

static int raw(string file,float[] pts){if(pts==null||pts.Length==0)return 0;var buf=new byte[pts.Length*4];Buffer.BlockCopy(pts,0,buf,0,buf.Length);File.WriteAllBytes("cad/tess/"+file+".bin",buf);return pts.Length/9;}
static void geometry(){
 Directory.CreateDirectory("cad/tess");var paths=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
 using(var tab=new StreamWriter("cad/meshes.tsv"))using(var tb=new StreamWriter("cad/bodies.tsv"))using(var obj=new StreamWriter("cad/instances.tsv")){
 tab.AutoFlush=tb.AutoFlush=obj.AutoFlush=true;tab.WriteLine("Id\tPath\tConfig\tTris\tBodies\tMat\tColor\tMassProps\tStatus\tBox");tb.WriteLine("Id\tIndex\tBody\tType\tBBox\tColor\tTris\tVisible");obj.WriteLine("Layer\tName\tId\tBox\tPath\tTransform\tVisible");
 foreach(var kv in groups())foreach(var c in kids(kv.Value)){
 var p=c.GetPathName();if(c.GetSuppression2()==0||p.ToLowerInvariant().EndsWith(".sldasm")||c.Name2.Contains("Koda_shape"))continue;
 var key=p+"|"+c.ReferencedConfiguration;if(!paths.ContainsKey(key)){
 string id="p"+paths.Count.ToString("D3");paths.Add(key,id);var d=c.GetModelDoc2()as ModelDoc2;if(d==null){log("null model "+p);continue;}var pd=(PartDoc)d;
 var bs=(object[])pd.GetBodies2(-1,false)??new object[0];int cnt=raw(id,pd.GetTessTriangles(true) as float[]);string mat="",color="",mass="";int st=0;
 try{string db;mat=pd.GetMaterialPropertyName2(c.ReferencedConfiguration,out db);color=vec(pd.MaterialPropertyValues as double[]);mass=vec(d.Extension.GetMassProperties2(1,out st,false) as double[]);}catch(Exception ex){log("property "+ex.Message);}
 var sep=p.Contains("\\Motor\\")||p.Contains("XM335")||cnt==0;
 for(int i=0;i<bs.Length;i++){var b=(Body2)bs[i];int nb=0;if(sep){var arr=new List<float>();foreach(Face2 f in ((object[])b.GetFaces()??new object[0])){var v=f.GetTessTriangles(true)as float[];if(v!=null)arr.AddRange(v);}nb=raw(id+"_"+i,arr.ToArray());}
 tb.WriteLine(string.Join("\t",id,i,b.Name,b.GetType(),vec((double[])b.GetBodyBox()),vec(b.MaterialPropertyValues as double[]),nb,b.Visible));}
 tab.WriteLine(string.Join("\t",id,p,c.ReferencedConfiguration,cnt,bs.Length,mat,color,mass,st,vec(pd.GetPartBox(true) as double[])));
 if(cnt==0||paths.Count%20==0||sep)log(id+" "+Path.GetFileName(p)+" tris "+cnt+" bodies "+bs.Length+" cfg "+d.ConfigurationManager.ActiveConfiguration.Name);}
 obj.WriteLine(string.Join("\t",kv.Key,c.Name2.Split('/').Last(),paths[key],vec(c.GetBox(false,false) as double[]),c.Name2,vec(T(c)),c.Visible));}
 log("extracted "+paths.Count+" unique parts");}}

static void review(){
using(var swr=new StreamWriter("cad/external.tsv")){swr.WriteLine("Mate\tEnd\tRoot\tKind\tNullReference\tFeatureSuppressed\tSuppressionValue\tIsReferenceAssembly");
for(Feature f=(Feature)m.FirstFeature();f!=null;f=(Feature)f.GetNextFeature()){if(f.GetTypeName2()!="MateGroup")continue;for(Feature t=f.GetFirstSubFeature()as Feature;t!=null;t=t.GetNextSubFeature()as Feature){
var mt=t.GetSpecificFeature2()as Mate2;if(mt==null)continue;
for(int i=0;i<mt.GetMateEntityCount();i++){var me=mt.MateEntity(i);var co=me.ReferenceComponent;if(co==null||!co.Name2.Contains("Extract"))continue;var reference=me.Reference;var z=t.IsSuppressed2(1,null) as bool[];swr.WriteLine(string.Join("\t",t.Name,i,co.Name2,me.ReferenceType2,reference==null,t.IsSuppressed(),z==null?"":z[0].ToString(),co.GetPathName()));}
}}}
using(var cf=new StreamWriter("cad/colors.tsv")){cf.WriteLine("Component\tOverride\tAreaM2");foreach(var c in kids(null)){string n=c.Name2;if(n.Contains("shape")||n.Contains("AK")||c.GetSuppression2()==0||(c.GetModelDoc2()as PartDoc)==null)continue;
var part=(PartDoc)c.GetModelDoc2();var colors=new Dictionary<string,double>();foreach(Body2 b in (object[])part.GetBodies2(-1,false))foreach(Face2 f in (object[])b.GetFaces()){var dd=f.MaterialPropertyValues as double[];if(dd==null)continue;string label=vec(dd);if(!colors.ContainsKey(label))colors[label]=0;colors[label]+=f.GetArea();}
foreach(var row in colors.OrderByDescending(k=>k.Value).Take(3))cf.WriteLine(n+"\t"+row.Key+"\t"+row.Value);}}}
[STAThread]static int Main(string[] args){System.Threading.Thread.CurrentThread.CurrentCulture=CultureInfo.InvariantCulture;try{sw=PrimaryRead.Get();bool busy;int id;string cmd;sw.GetRunningCommandInfo(out id,out cmd,out busy);ok(!busy&&!sw.CommandInProgress,"busy "+cmd);var doc=sw.ActiveDoc as ModelDoc2;ok(doc!=null,"doc");log("active "+doc.GetPathName());ok(doc.GetPathName().Equals(main,StringComparison.OrdinalIgnoreCase),"wrong active");sw.CommandInProgress=true;try{pick(doc);try{openCopy();if(args.Contains("reextract")){foreach(var kv in groups()){parts(kv.Key,kv.Value);mates(kv.Key,kv.Value);}geometry();}review();}finally{finish(doc);}}finally{sw.CommandInProgress=false;}return 0;}catch(Exception e){log("ERROR "+e);return 2;}}
}
