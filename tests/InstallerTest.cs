using System;
using System.IO;
using System.Threading;
using System.Reflection;
using System.Windows.Forms;
using System.Diagnostics;
using Microsoft.Win32;
class InstallerTest {
    const BindingFlags stat=BindingFlags.NonPublic|BindingFlags.Static;
    static string key=@"Software\ZhixuInstallerTests-"+Guid.NewGuid().ToString("N");
    static void Isolate(Assembly asm,string sandbox){
        var type=asm.GetType("Install");
        type.GetField("Key",stat).SetValue(null,key);
        foreach(string name in new[]{"Menu","Desktop"}){
            string folder=Path.Combine(sandbox,name);
            Directory.CreateDirectory(folder);
            type.GetField(name,stat).SetValue(null,folder);
        }
    }
    static void Check(bool ok,string msg){if(!ok)throw new Exception(msg);Console.WriteLine("PASS "+msg);}
    static void Capture(Form form,string name){
        using(var bitmap=new System.Drawing.Bitmap(form.Width,form.Height)){
            form.DrawToBitmap(bitmap,new System.Drawing.Rectangle(0,0,form.Width,form.Height));
            bitmap.Save(Path.Combine("tests",name+".png"),System.Drawing.Imaging.ImageFormat.Png);
        }
    }
    [STAThread] static int Main(string[] args){
        Application.EnableVisualStyles();
        var asm=Assembly.LoadFile(Path.GetFullPath(args[0]));
        var temp=Path.GetFullPath(args[1]);
        var root=Path.Combine(temp,"安装验证");
        var type=asm.GetType("Setup");
        Isolate(asm,temp);
        try{
            using(var form=(Form)Activator.CreateInstance(type,true)){
                Func<string,object> get=n=>type.GetField(n,BindingFlags.NonPublic|BindingFlags.Instance).GetValue(form);
                form.Opacity=0;form.ShowInTaskbar=false;var t=new System.Windows.Forms.Timer{Interval=120};
                int stage=0;
                t.Tick+=delegate{
                    var next=(Button)get("next");
                    if(stage==0){Capture(form,"wizard-welcome");stage++;next.PerformClick();}
                    else if(stage==1){Capture(form,"wizard-options");stage++;((TextBox)get("folder")).Text=root;next.PerformClick();}
                    else if((int)get("page")==3){
                        t.Stop();
                        Check(true,"wizard");
                        ((CheckBox)get("launch")).Checked=false;
                        next.PerformClick();
                    }
                };
                t.Start();
                Application.Run(form);
                t.Dispose();
            }
            Func<int> links=()=>Directory.GetFiles(temp,"*.lnk",SearchOption.AllDirectories).Length;
            Check(links()==2 && Registry.CurrentUser.OpenSubKey(key)!=null,"shortcuts and uninstall registration");
            var config=Path.Combine(root,".env");
            var data=Path.Combine(root,@"data\example.txt");
            Directory.CreateDirectory(Path.GetDirectoryName(data));
            File.WriteAllText(data,"keep");File.WriteAllText(config,"TEST=1");
            type.GetMethod("ValidateFolder",stat).Invoke(null,new object[]{root});
            type.GetMethod("Extract",stat).Invoke(null,new object[]{root,new Progress<int>()});
            Func<bool> intact=()=>File.ReadAllText(config)=="TEST=1"&&File.ReadAllText(data)=="keep";
            Check(intact(),"upgrade");
            string exe=Path.Combine(root,"知序刷题.exe");
            var start=new ProcessStartInfo(exe,"--smoke"){UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,WorkingDirectory=root};
            start.EnvironmentVariables["PYTHON_DOTENV_DISABLED"]="1";
            start.EnvironmentVariables["STUDY_DATA"]=Path.Combine(root,"data");
            using(var p=Process.Start(start)){Check(p.WaitForExit(60000)&&File.ReadAllText(Path.Combine(root,"desktop-test.log")).StartsWith("PASS"),"desktop");}
            var un=Assembly.Load(File.ReadAllBytes(Path.Combine(root,"卸载知序刷题.exe")));
            Isolate(un,temp);
            un.GetType("RemoveStudy").GetMethod("Remove",stat).Invoke(null,new object[]{root});
            Check(!File.Exists(exe)&&links()==0&&intact()&&Registry.CurrentUser.OpenSubKey(key)==null,"uninstall and retain data");
            type.GetMethod("ValidateFolder",stat).Invoke(null,new object[]{root});
            return 0;
        }catch(Exception e){Console.Error.WriteLine(e);return 1;}
        finally{Registry.CurrentUser.DeleteSubKey(key,false);}
    }
}
