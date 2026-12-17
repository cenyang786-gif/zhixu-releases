using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Diagnostics;
using Microsoft.Win32;
using System.Windows.Forms;

static class Install {
    internal const string Exe="知序刷题.exe", Uninstall="卸载知序刷题.exe";
    internal static string Key=@"Software\Microsoft\Windows\CurrentVersion\Uninstall\ZhixuStudy";
    internal static string Desktop=Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
    internal static string Menu=Environment.GetFolderPath(Environment.SpecialFolder.Programs);
    internal static string Version=Assembly.GetExecutingAssembly().GetName().Version.ToString(3);
    internal static string Location(){
        using(var k=Registry.CurrentUser.OpenSubKey(Key))return k==null?"":(string)k.GetValue("InstallLocation","");
    }
    internal static bool Same(string a,string b){return string.Equals(a,b,StringComparison.OrdinalIgnoreCase);}
    internal static string Target(string folder) {
        if(!Path.IsPathRooted(folder)||folder.StartsWith(@"\\")||folder.Length<4||folder[1]!=':'||folder[2]!='\\')
            throw new Exception("请使用本机磁盘中的独立文件夹。");
        string root=Path.GetFullPath(folder).TrimEnd('\\');
        if(root.Length<4||root.Length>96)throw new Exception("请使用较短的独立安装目录。");
        for(var dir=new DirectoryInfo(root);dir!=null;dir=dir.Parent)
            if(dir.Exists && (dir.Attributes & FileAttributes.ReparsePoint)!=0)throw new Exception("请选择普通文件夹，不支持目录链接。");
        return root;
    }
    internal static string SafePath(string root,string name){
        if(Path.IsPathRooted(name)||name.Contains(":"))throw new Exception("安装文件路径异常。");
        string dest=Path.GetFullPath(Path.Combine(root,name));
        if(!dest.StartsWith(root+"\\",StringComparison.OrdinalIgnoreCase))throw new Exception("文件路径越界。");
        for(string p=dest;!Same(p,root);p=Path.GetDirectoryName(p)){
            if((Directory.Exists(p)||File.Exists(p)) && (File.GetAttributes(p)&FileAttributes.ReparsePoint)!=0)
                throw new Exception("目标目录中存在链接，请更换目录。");
        }
        return dest;
    }
    internal static void CheckClosed(string root){
        foreach(string name in new[]{Exe,@"runtime\python\python.exe"}){
            string file=SafePath(root,name);
            if(File.Exists(file)){
                try{using(File.Open(file,FileMode.Open,FileAccess.ReadWrite,FileShare.None)){}}
                catch(IOException){throw new Exception("请先关闭知序刷题和浏览器版服务，再重试。");}
            }
        }
    }
    internal static string Shortcut(string dir,string root,bool remove){
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        string target=Path.Combine(root,Exe);
        foreach(string n in new[]{"知序刷题","知序刷题（安装版）","知序刷题 "+Version}){
            string path=Path.Combine(dir,n+".lnk");
            if(remove&&!File.Exists(path))continue;
            dynamic link=shell.CreateShortcut(path);
            if(File.Exists(path)&&!Same(link.TargetPath,target))continue;
            if(remove){File.Delete(path);continue;}
            link.TargetPath=target;link.WorkingDirectory=root;link.IconLocation=target+",0";link.Save();
            return n;
        }
        return "";
    }
    internal static void Register(string root){
        string exe=Path.Combine(root,Exe);
        using(var k=Registry.CurrentUser.CreateSubKey(Key)){
            k.SetValue("DisplayName","知序刷题");k.SetValue("DisplayVersion",Version);
            k.SetValue("InstallLocation",root); k.SetValue("DisplayIcon",exe);
            k.SetValue("UninstallString","\""+Path.Combine(root,Uninstall)+"\"");
            k.SetValue("EstimatedSize",131072);k.SetValue("NoModify",1);k.SetValue("NoRepair",1);
        }
    }
}
