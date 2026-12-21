using System;using System.IO;using System.Runtime.InteropServices;using System.Runtime.InteropServices.ComTypes;using SolidWorks.Interop.sldworks;
class PrimaryRead{
 [DllImport("ole32.dll")]static extern int GetRunningObjectTable(int z,out IRunningObjectTable tbl);
 [DllImport("ole32.dll")]static extern int CreateBindCtx(int n,out IBindCtx bc);
 public static SldWorks Get(){
  int pid=int.Parse(Environment.GetEnvironmentVariable("KODA_SOLIDWORKS_PID"));
  IRunningObjectTable tb;GetRunningObjectTable(0,out tb);IBindCtx bc;CreateBindCtx(0,out bc);IEnumMoniker em;tb.EnumRunning(out em);
  IMoniker[] mk=new IMoniker[1];string names="";
  while(em.Next(1,mk,IntPtr.Zero)==0){string name="";try{mk[0].GetDisplayName(bc,null,out name);}catch{continue;}
   if(name.Contains("SolidWorks")||name.Contains("Solidworks"))names+=name+" ";
   if(name.EndsWith("SolidWorks_PID_"+pid,StringComparison.OrdinalIgnoreCase)){object o;tb.GetObject(mk[0],out o);var sw=(SldWorks)o;
    if(sw.GetProcessID()!=pid)throw new Exception("instance mismatch");return sw;}
  }throw new Exception("No isolated server: "+names);
 }
}

