using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using System.Linq;
using System.Text.RegularExpressions;

class Setup:Form{
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [STAThread] static void Main(){
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        using(var mutex=new System.Threading.Mutex(false,@"Local\ZhixuSetup")){
            if(!mutex.WaitOne(0))return;
            Application.Run(new Setup());
        }
    }
    Color blue=Color.FromArgb(40,95,231),ink=Color.FromArgb(23,34,57),muted=Color.FromArgb(80,96,123);
    Label title,desc,tip,step;
    TextBox folder=new TextBox();
    CheckBox desktop=new CheckBox(),launch=new CheckBox();
    Button back,next,browse;
    ProgressBar bar=new ProgressBar();
    int page;
    string root;
    T Add<T>(T c,int x,int y,int w,int h,string text) where T:Control{
        c.SetBounds(x,y,w,h);c.Text=text;Controls.Add(c);return c;
    }
    Label TextAt(int x,int y,int w,int h,string text,int size,Color color,bool bold=false){
        return Add(new Label{ForeColor=color,Font=new Font("Microsoft YaHei UI",size,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Pixel)},x,y,w,h,text);
    }
    Button Btn(int x,int y,int w,string text,bool primary){
        var b=Add(new Button{FlatStyle=FlatStyle.Flat,Cursor=Cursors.Hand,BackColor=primary?blue:Color.White,ForeColor=primary?Color.White:ink},x,y,w,38,text);
        b.FlatAppearance.BorderColor=primary?blue:Color.FromArgb(211,220,237);
        return b;
    }
    internal Setup(){
        AutoScaleMode=AutoScaleMode.Dpi;AutoScaleDimensions=new SizeF(96,96);
        Font=new Font("Microsoft YaHei UI",15,GraphicsUnit.Pixel);
        Text="知序刷题安装向导";Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        ClientSize=new Size(626,416);StartPosition=FormStartPosition.CenterScreen;
        FormBorderStyle=FormBorderStyle.FixedSingle;MaximizeBox=false;BackColor=Color.White;ForeColor=ink;
        Add(new PictureBox{Image=new Icon(Icon,42,42).ToBitmap(),SizeMode=PictureBoxSizeMode.Zoom},32,24,42,42,"");
        TextAt(86,27,180,38,"知序刷题",23,ink,true);
        step=TextAt(355,34,237,26,"",14,muted);step.TextAlign=ContentAlignment.TopRight;
        Add(new Panel{BackColor=Color.FromArgb(232,237,245)},0,87,626,1,"");
        title=TextAt(32,111,558,44,"",26,ink,true);
        desc=TextAt(34,164,558,54,"",16,muted);
        Add(folder,34,210,456,34,"");
        var old=Install.Location();
        folder.Text=String.IsNullOrEmpty(old)?Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Programs\Zhixu"):old;
        browse=Btn(502,204,90,"浏览…",false);
        browse.Click+=delegate{
            using(var dlg=new FolderBrowserDialog{Description="选择知序刷题的安装目录。选择其他文件夹时将自动新建「知序刷题」子目录。",SelectedPath=folder.Text}){
                if(dlg.ShowDialog()!=DialogResult.OK)return;
                var p=dlg.SelectedPath;
                folder.Text=File.Exists(Path.Combine(p,Install.Exe))||Path.GetFileName(p)=="知序刷题"?p:Path.Combine(p,"知序刷题");
            }
        };
        Add(desktop,34,250,350,30,"创建桌面快捷方式").Checked=true;
        Add(launch,34,250,350,30,"启动知序刷题").Checked=true;
        Add(bar,34,225,558,14,"");
        tip=TextAt(34,292,558,46,"",14,muted);
        Add(new Panel{BackColor=Color.FromArgb(232,237,245)},0,342,626,1,"");
        TextAt(34,369,230,23,"Windows x64   ·   "+Install.Version,13,muted);
        back=Btn(366,360,100,"取消",false);
        next=Btn(478,360,114,"下一步",true);
        AcceptButton=next;CancelButton=back;
        back.Click+=delegate{if(page==1)ShowStep(0);else Close();};
        next.Click+=Advance;
        FormClosing+=delegate(object s,FormClosingEventArgs e){if(page==2)e.Cancel=true;};
        ShowStep(0);
    }
    void ShowStep(int n){
        page=n;
        step.Text=new[]{"01    欢迎","02    安装选项","03    正在安装","04    安装完成"}[n];
        title.Text=new[]{"欢迎安装知序刷题","选择安装位置","正在安装知序刷题","安装完成"}[n];
        desc.Text=new[]{"安装向导将为当前 Windows 用户安装知序刷题。\n安装后可从桌面或开始菜单打开软件。","已有免安装版？请先关闭软件，选择原来的程序目录以保留进度。","正在校验安装文件，请稍候。","知序刷题已安装到\n"+root}[n];
        tip.Text=new[]{"建议预留 350 MB 空间。已有用户请先备份 data 文件夹和 .env。","安装不会覆盖已有题库、学习记录和 AI 配置。","安装期间请勿关闭电脑。","以后可在「设置」中检查更新。"}[n];
        folder.Visible=browse.Visible=desktop.Visible=n==1;
        back.Visible=n<2;back.Text=n==0?"取消":"上一步";
        launch.Visible=n==3;bar.Visible=n==2;next.Enabled=n!=2;
        next.Text=new[]{"下一步","安装","安装中…","完成"}[n];
    }
    async void Advance(object sender,EventArgs e){
        if(page==0){ShowStep(1);return;}
        if(page==3){
            if(launch.Checked){
                try{Process.Start(new ProcessStartInfo(Path.Combine(root,Install.Exe)){WorkingDirectory=root});}
                catch(Exception err){MessageBox.Show(err.Message,"无法启动");}
            }
            Close();return;
        }
        if(page!=1)return;
        try{
            root=ValidateFolder(folder.Text.Trim());
            if(File.Exists(Path.Combine(root,Install.Exe))&&MessageBox.Show("将更新此目录的程序文件，保留个人资料。\n"+root+"\n\n继续安装？","确认覆盖安装",MessageBoxButtons.YesNo,MessageBoxIcon.Question)!=DialogResult.Yes)return;
            bar.Value=0;ShowStep(2);
            IProgress<int> progress=new Progress<int>(v=>{if(page==2){bar.Value=v;desc.Text="正在安装程序文件   "+v+"%";}});
            await Task.Run(()=>Extract(root,progress));
            var warning="";
            try{
                Install.Register(root);
                Install.Shortcut(Install.Menu,root,false);
                if(desktop.Checked){
                    var name=Install.Shortcut(Install.Desktop,root,false);
                    if(name!= "知序刷题")warning=name==""?"桌面已存在同名快捷方式，请从安装目录启动。":"桌面快捷方式为「"+name+"」。";
                }
            }catch(Exception err){warning="快捷方式或系统登记未完成。"+err.Message;}
            ShowStep(3);
            if(warning!="")tip.Text=warning;
        }catch(Exception err){ShowStep(1);MessageBox.Show(this,err.Message,"安装未完成",MessageBoxButtons.OK,MessageBoxIcon.Warning);}
    }
    static string ValidateFolder(string folder){
        var path=Install.Target(folder);
        string previous=Install.Location();
        if(!String.IsNullOrEmpty(previous)&&Directory.Exists(previous)&&!Install.Same(previous,path)&&File.Exists(Path.Combine(previous,Install.Exe)))
            throw new Exception("已安装知序刷题，请选择原安装位置，或先卸载原版本。\n"+previous);
        if(Directory.Exists(path)&&Directory.EnumerateFileSystemEntries(path).Any(p=>!new[]{"data",".env",Install.Uninstall,"desktop-test.log"}.Contains(Path.GetFileName(p),StringComparer.OrdinalIgnoreCase))){
            if(!File.Exists(Path.Combine(path,Install.Exe))||!File.Exists(Path.Combine(path,"app.py"))||!File.Exists(Path.Combine(path,@"runtime\python\python.exe")))
                throw new Exception("请使用空文件夹或原知序刷题程序目录。");
            string channel=Path.Combine(path,"update-channel.json");
            if(File.Exists(channel)){
                var m=Regex.Match(File.ReadAllText(channel),"\"version\"\\s*:\\s*\"([0-9.]+)\"");
                if(m.Success&&new Version(m.Groups[1].Value)>new Version(Install.Version))throw new Exception("已安装更新的版本，请勿降级。");
            }
        }
        Install.CheckClosed(path);
        return path;
    }
    static void Extract(string root,IProgress<int> progress){
        var asm=Assembly.GetExecutingAssembly();
        string temp=Path.Combine(root,".z-"+Guid.NewGuid().ToString("N").Substring(0,12));
        var files=new List<string>();
        var changed=new List<string>();
        bool rollbackFailed=false;
        var dirs=new HashSet<string>();
        Action<string> ensure=dir=>{
            for(string p=dir;!Install.Same(root,p);p=Path.GetDirectoryName(p))dirs.Add(p);
            Directory.CreateDirectory(dir);
        };
        Directory.CreateDirectory(root);
        try{
            using(var input=asm.GetManifestResourceStream("payload"))
            using(var hash=SHA256.Create()){
                if(BitConverter.ToString(hash.ComputeHash(input)).Replace("-","")!=Build.Hash)throw new Exception("安装包不完整，请重新下载。");
                input.Position=0;
                using(var zip=new ZipArchive(input,ZipArchiveMode.Read)){
                    int last=-1;
                    foreach(var entry in zip.Entries){
                        if(!entry.FullName.StartsWith("知序刷题/"))throw new Exception("包目录异常。");
                        string name=entry.FullName.Substring("知序刷题/".Length).Replace('/','\\');
                        string path=Install.SafePath(temp,name);
                        files.Add(name);
                        ensure(Path.GetDirectoryName(path));
                        using(var src=entry.Open())using(var dst=File.Create(path))src.CopyTo(dst);
                        int pct=files.Count*75/zip.Entries.Count;
                        if(pct!=last){progress.Report(pct);last=pct;}
                    }
                }
            }
            files.Add(Install.Uninstall);
            using(var stream=asm.GetManifestResourceStream("remove"))using(var file=File.Create(Path.Combine(temp,Install.Uninstall)))stream.CopyTo(file);
            Install.CheckClosed(root);
            foreach(var name in files){
                string dest=Install.SafePath(root,name);
                string backup=Path.Combine(temp,"backup",name);
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                if(File.Exists(dest)){
                    ensure(Path.GetDirectoryName(backup));
                    File.Replace(Path.Combine(temp,name),dest,backup);
                }else File.Move(Path.Combine(temp,name),dest);
                changed.Add(name);
                if(changed.Count%100==0)progress.Report(75+25*changed.Count/files.Count);
            }
            progress.Report(100);
        }catch{
            changed.Reverse();
            foreach(var name in changed){
                var backup=Path.Combine(temp,"backup",name);
                var dest=Path.Combine(root,name);
                try{
                    if(File.Exists(backup))File.Replace(backup,dest,null);
                    else File.Delete(dest);
                }catch{rollbackFailed=true;}
            }
            if(rollbackFailed)throw new Exception("恢复未完成，请保留备份目录："+temp);
            throw;
        }finally{
            if(!rollbackFailed){
            foreach(var name in files){
                foreach(var path in new[]{Path.Combine(temp,name),Path.Combine(temp,"backup",name)})
                    try{if(File.Exists(path))File.Delete(path);}catch(IOException){}
            }
            foreach(var d in dirs.OrderByDescending(x=>x.Length))try{Directory.Delete(d);}catch(IOException){}
            }
        }
    }
}
