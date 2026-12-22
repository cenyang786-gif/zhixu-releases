using System;
using System.IO;
using System.Windows.Forms;
using System.Diagnostics;
using System.Drawing;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Web.WebView2.Core;
[assembly: System.Reflection.AssemblyTitle("知序刷题")]
[assembly: System.Reflection.AssemblyProduct("知序刷题")]
[assembly: System.Reflection.AssemblyVersion("1.5.2.0")]

class StudyWindow: Form {
    static readonly string Root=Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory).TrimEnd('\\');
    static readonly string Id=BitConverter.ToString(SHA256.Create().ComputeHash(Encoding.UTF8.GetBytes(Root.ToLowerInvariant()))).Replace("-","").Substring(0,20).ToLowerInvariant();
    static readonly string Profile=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Zhixu","WebView-"+Id);
    const string AdminHint="请使用管理员权限启动知序刷题（右键快捷方式，选择「以管理员身份运行」）。";
    static bool smoke;
    static string logPath=Path.Combine(Root,"desktop-test.log");
    WebView2 web;
    Process server;
    string url;
    string serviceLog;
    bool closing;
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr hWnd,int command);
    [STAThread] static void Main(string[] args) {
        Directory.SetCurrentDirectory(Root);
        SetProcessDPIAware();
        smoke=Array.IndexOf(args,"--smoke")!=-1;
        bool first;
        using(var mutex=new Mutex(true,"Local\\Zhixu-"+Id,out first)){
            if(!first){
                foreach(var p in Process.GetProcessesByName(Process.GetCurrentProcess().ProcessName)){
                    if(p.MainWindowHandle!=IntPtr.Zero && p.MainModule.FileName==Application.ExecutablePath) {
                        ShowWindow(p.MainWindowHandle,9);
                        SetForegroundWindow(p.MainWindowHandle);
                        break;
                    }
                }
                return;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new StudyWindow());
        }
    }
    StudyWindow(){
        Text="知序刷题";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition=FormStartPosition.CenterScreen;
        Size=new Size(1300,880);
        MinimumSize=new Size(760,560);
        BackColor=Color.White;
        if(smoke){Opacity=0;ShowInTaskbar=false;}
        Controls.Add(new Label{Text="正在打开知序刷题…",Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleCenter,Font=new Font("Microsoft YaHei UI",15),ForeColor=Color.FromArgb(40,95,231)});
        Shown+=Start;
        FormClosing+=ClosingWindow;
        FormClosed+=delegate{
            if(web!=null)web.Dispose();
            if(server!=null){
                try{server.StandardInput.Close();server.WaitForExit(1500);}catch{}
                server.Dispose();
            }
        };
    }
    async void ClosingWindow(object sender,FormClosingEventArgs e){
        if(closing||smoke||web==null||web.CoreWebView2==null)return;
        e.Cancel=true;
        closing=true;
        try{
            var state=await web.ExecuteScriptAsync("typeof busy!=='undefined' && busy");
            if(state=="true" && MessageBox.Show(this,"正在提交或批改。现在退出可能需要重新提交，确定退出吗？","知序刷题",MessageBoxButtons.YesNo,MessageBoxIcon.Question)!=DialogResult.Yes){closing=false;return;}
            await web.ExecuteScriptAsync("if(typeof cache==='function' && route==='practice' && !busy){clearTimeout(autoSave);cache();window.savedForExit=null;saving.then(()=>window.savedForExit=true,()=>window.savedForExit=false)}else window.savedForExit=true");
            for(int i=0;i<30;i++){
                var saved=await web.ExecuteScriptAsync("window.savedForExit");
                if(saved=="true")break;
                if(saved=="false"){
                    if(MessageBox.Show(this,"草稿未写入题库。请先确认应急恢复文件已生成，或已手动复制未保存的内容。仍要退出吗？","知序刷题",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes){closing=false;return;}
                    break;
                }
                await Task.Delay(100);
            }
        }catch{}
        Close();
    }
    bool Ready(string address) {
        try{
            var req=(HttpWebRequest)WebRequest.Create(address+"instance");
            req.Timeout=500;req.ReadWriteTimeout=500;req.AllowAutoRedirect=false;req.Proxy=null;
            using(var r=req.GetResponse())using(var sr=new StreamReader(r.GetResponseStream()))return sr.ReadToEnd()==Id;
        }catch{return false;}
    }
    static string LogDesktopError(Exception error){
        string local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        foreach(string baseDir in new[]{local,Environment.GetEnvironmentVariable("TEMP")}){
            if(String.IsNullOrWhiteSpace(baseDir))continue;
            try{
                string path=Path.Combine(baseDir,"Zhixu","log",Id,"desktop.log");
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                if(File.Exists(path)&&new FileInfo(path).Length>1024*1024){
                    File.Delete(path+".1");
                    File.Move(path,path+".1");
                }
                File.AppendAllText(path,DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")+" ERROR desktop startup ["+error.GetType().Name+", 0x"+error.HResult.ToString("X8")+"]"+Environment.NewLine,Encoding.UTF8);
                return path;
            }catch(IOException){}catch(UnauthorizedAccessException){}
        }
        return null;
    }
    string Launch(){
        var python=Path.Combine(Root,@"runtime\python\python.exe");
        if(!File.Exists(python))python=Path.Combine(Root,@".venv\Scripts\python.exe");
        if(!File.Exists(python)||!File.Exists(Path.Combine(Root,"app.py"))||!File.Exists(Path.Combine(Root,"launch.py")))throw new Exception("请完整解压后启动，并保留运行目录。");
        var start=new ProcessStartInfo(python,"-s -B -u launch.py"){
            WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,
            RedirectStandardInput=true,RedirectStandardOutput=true
        };
        start.EnvironmentVariables["PYTHONUTF8"]="1";
        start.EnvironmentVariables["PYTHONNOUSERSITE"]="1";
        start.EnvironmentVariables["STUDY_WINDOW"]="1";
        start.EnvironmentVariables.Remove("PYTHONHOME");start.EnvironmentVariables.Remove("PYTHONPATH");
        var bound=new TaskCompletionSource<int>();
        const string prefix="ZHIXU_PORT ";
        server=new Process{StartInfo=start};
        server.OutputDataReceived+=delegate(object sender,DataReceivedEventArgs e){
            int port;
            if(e.Data==null)bound.TrySetResult(0);
            else if(e.Data.StartsWith("ZHIXU_LOG ",StringComparison.Ordinal))serviceLog=e.Data.Substring(10);
            else if(e.Data.StartsWith(prefix,StringComparison.Ordinal) &&
                    int.TryParse(e.Data.Substring(prefix.Length),out port) && port>0 && port<=65535)
                bound.TrySetResult(port);
        };
        server.Start();
        server.BeginOutputReadLine();
        if(!bound.Task.Wait(45000))throw new Exception("题库服务启动超时。请关闭知序后重试。");
        if(bound.Task.Result==0)throw new Exception("题库服务启动失败。"+AdminHint+"\n也可以完整解压到可写文件夹，再运行「启动知序.cmd」查看详细提示。");
        string local="http://127.0.0.1:"+bound.Task.Result+"/";
        for(int i=0;i<30 && !IsDisposed;i++){
            if(Ready(local))return local;
            Thread.Sleep(140);
        }
        throw new Exception("无法连接本机题库服务。请确认本机允许访问 127.0.0.1。");
    }
    async void Start(object sender,EventArgs e){
        try{
            url=await Task.Run(()=>Launch());
            if(IsDisposed)return;
            var env=await CoreWebView2Environment.CreateAsync(null,Profile);
            web=new WebView2{Dock=DockStyle.Fill};
            Controls.Add(web);
            web.BringToFront();
            await web.EnsureCoreWebView2Async(env);
            var core=web.CoreWebView2;
            core.Settings.IsPasswordAutosaveEnabled=false;
            core.Settings.IsGeneralAutofillEnabled=false;
            core.Settings.AreDevToolsEnabled=false;
            core.Settings.IsStatusBarEnabled=false;
            core.NavigationStarting+=(s,a)=>{if(!a.Uri.StartsWith(url,StringComparison.Ordinal))a.Cancel=true;};
            core.NewWindowRequested+=(s,a)=>{
                a.Handled=true;
                Uri u;
                if(Uri.TryCreate(a.Uri,UriKind.Absolute,out u) && u.Scheme=="https" && a.IsUserInitiated)
                    Process.Start(new ProcessStartInfo(u.AbsoluteUri){UseShellExecute=true});
            };
            core.Navigate(url);
            if(smoke){
                string report="";
                for(int i=0;i<100;i++){
                    await Task.Delay(130);
                    report=await web.ExecuteScriptAsync("document.querySelector('h1')?.innerText");
                    if(report.Contains("学习概览"))break;
                }
                if(!report.Contains("学习概览"))throw new Exception("首页加载失败");
                await web.ExecuteScriptAsync("go('ai')");
                for(int i=0;i<60;i++){
                    await Task.Delay(120);
                    report=await web.ExecuteScriptAsync("(()=>{if(!document.querySelector('#keyInput'))Array.from(document.querySelectorAll('#main button')).find(b=>b.getAttribute('onclick')==='editProvider()')?.click();return document.querySelector('#keyInput')?.type})()");
                    if(report.Contains("password"))break;
                }
                if(!report.Contains("password"))throw new Exception("连接页面加载失败");
                File.WriteAllText(logPath,"PASS | "+url+" | "+await web.ExecuteScriptAsync("JSON.stringify({screen:document.querySelector('h1').innerText,questions:S.questions.length,files:S.files.length})"),Encoding.UTF8);
                Close();
            }
        }catch(Exception ex){
            var localLog=LogDesktopError(ex);
            var supportLog=serviceLog??localLog;
            var support=supportLog==null?"\n\n日志无法写入，请将报错截图发送给开发者。":"\n\n如仍有问题，请将以下 log 文件发送给开发者：\n"+supportLog;
            if(smoke)File.WriteAllText(logPath,"FAIL "+ex.ToString());
            else if(ex is WebView2RuntimeNotFoundException) {
                if(MessageBox.Show("缺少 Microsoft Edge WebView2 运行时。打开微软下载页面？"+support,"知序刷题",MessageBoxButtons.YesNo)==DialogResult.Yes)Process.Start("https://developer.microsoft.com/microsoft-edge/webview2/");
            } else {
                var hint=ex is UnauthorizedAccessException||ex.HResult==unchecked((int)0x80070005)?"\n"+AdminHint:"";
                MessageBox.Show(ex.Message+hint+support,"知序刷题",MessageBoxButtons.OK,MessageBoxIcon.Warning);
            }
            Close();
        }
    }
}
