using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows.Forms;
using System.Collections.Generic;
using Microsoft.Win32;

class RemoveStudy {
    [STAThread] static void Main(){
        Application.EnableVisualStyles();
        try{
            string root=Install.Target(AppDomain.CurrentDomain.BaseDirectory);
            if(!Install.Same(root,Install.Location()))throw new Exception("当前目录不是已登记的安装目录。");
            if(MessageBox.Show("确定卸载知序刷题？\n\n"+root+"\n\n只移除程序文件和快捷方式。题库、作答记录与 AI 配置将保留在原目录。","卸载知序刷题",MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return;
            Remove(root);
            string extra="";
            try{
                var temp=Path.Combine(Path.GetTempPath(),"Zhixu-"+Guid.NewGuid().ToString("N")+".tmp");
                File.Move(Application.ExecutablePath,temp);
            }catch{extra="\n原目录中的卸载程序可以手动删除。";}
            MessageBox.Show("已卸载知序刷题。个人资料仍保留在原目录。"+extra,"知序刷题");
        }catch(Exception e){MessageBox.Show(e.Message,"卸载未完成");}
    }
    internal static void Remove(string root){
        Install.CheckClosed(root);
        var dirs=new HashSet<string>();
        var names=new List<string>();
        using(var reader=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("files"))){
            string line;
            while((line=reader.ReadLine())!=null) names.Add(Install.SafePath(root,line));
        }
        foreach(string path in names){
            if(File.Exists(path))File.Delete(path);
            for(string d=Path.GetDirectoryName(path);!Install.Same(d,root);d=Path.GetDirectoryName(d))dirs.Add(d);
        }
        foreach(string d in dirs.OrderByDescending(x=>x.Length))
            if(Directory.Exists(d)&&!Directory.EnumerateFileSystemEntries(d).Any())Directory.Delete(d);
        Install.Shortcut(Install.Menu,root,true);
        Install.Shortcut(Install.Desktop,root,true);
        if(Install.Same(root,Install.Location()))Registry.CurrentUser.DeleteSubKey(Install.Key,false);
    }
}
