using System;
using System.IO;
using System.Windows.Forms;
using System.Diagnostics;
using System.Drawing;
using System.Net;
using System.Net.Sockets;
using System.Threading;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Web.WebView2.Core;
[assembly: System.Reflection.AssemblyTitle("知序刷题")]
[assembly: System.Reflection.AssemblyProduct("知序刷题")]
[assembly: System.Reflection.AssemblyVersion("1.1.0.0")]

class StudyWindow: Form {
    static readonly string Root=Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory).TrimEnd('\\');
    static readonly string Id=BitConverter.ToString(SHA256.Create().ComputeHash(Encoding.UTF8.GetBytes(Root.ToLowerInvariant()))).Replace("-","").Substring(0,20).ToLowerInvariant();
    static readonly string Profile=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Zhixu","WebView-"+Id);
    static bool smoke;
    static string logPath=Path.Combine(Root,"desktop-test.log");
    WebView2 web;
    Process server;
    string url;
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
            if(server!=null)server.Dispose();
        };
    }
    async void ClosingWindow(object sender,FormClosingEventArgs e){
        if(closing||smoke||web==null||web.CoreWebView2==null)return;
        e.Cancel=true;
        closing=true;
        try{
            var state=await web.ExecuteScriptAsync("typeof busy!=='undefined' && busy");
            if(state=="true" && MessageBox.Show(this,"正在提交或批改。现在退出可能需要重新提交，确定退出吗？","知序刷题",MessageBoxButtons.YesNo,MessageBoxIcon.Question)!=DialogResult.Yes){closing=false;return;}
            await web.ExecuteScriptAsync("if(typeof cache==='function' && route==='practice' && !busy){clearTimeout(autoSave);cache();window.savedForExit=false;saving.then(()=>window.savedForExit=true)}else window.savedForExit=true");
            for(int i=0;i<30;i++){
                if(await web.ExecuteScriptAsync("window.savedForExit")=="true")break;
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
    bool PortOpen(int port) {
        var listener=new TcpListener(IPAddress.Loopback,port);
        try{listener.Start();return true;}catch{return false;}finally{listener.Stop();}
    }
    string Launch(){
        int port=8765;
        for(;port<8796;port++){
            string address="http://127.0.0.1:"+port+"/";
            if(PortOpen(port))break;
            if(Ready(address))return address;
        }
        if(port==8796)throw new Exception("本机服务端口已占用。");
        var python=Path.Combine(Root,@"runtime\python\python.exe");
        if(!File.Exists(python))python=Path.Combine(Root,@".venv\Scripts\python.exe");
        if(!File.Exists(python)||!File.Exists(Path.Combine(Root,"app.py")))throw new Exception("请完整解压后启动，并保留运行目录。");
        var start=new ProcessStartInfo(python,"-s -B -u app.py"){
            WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,RedirectStandardInput=true
        };
        start.EnvironmentVariables["PORT"]=port.ToString();
        start.EnvironmentVariables["PYTHONUTF8"]="1";
        start.EnvironmentVariables["PYTHONNOUSERSITE"]="1";
        start.EnvironmentVariables["STUDY_WINDOW"]="1";
        start.EnvironmentVariables.Remove("PYTHONHOME");start.EnvironmentVariables.Remove("PYTHONPATH");
        server=Process.Start(start);
        string local="http://127.0.0.1:"+port+"/";
        for(int i=0;i<120;i++){
            if(server.HasExited||IsDisposed)break;
            if(Ready(local))return local;
            Thread.Sleep(140);
        }
        throw new Exception("无法启动题库服务。请确认文件完整，且程序目录允许写入。");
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
                    report=await web.ExecuteScriptAsync("document.querySelector('#keyInput')?.type");
                    if(report.Contains("password"))break;
                }
                if(!report.Contains("password"))throw new Exception("连接页面加载失败");
                File.WriteAllText(logPath,"PASS | "+url+" | "+await web.ExecuteScriptAsync("JSON.stringify({screen:document.querySelector('h1').innerText,questions:S.questions.length,files:S.files.length})"),Encoding.UTF8);
                Close();
            }
        }catch(Exception ex){
            if(smoke)File.WriteAllText(logPath,"FAIL "+ex.ToString());
            else if(ex is WebView2RuntimeNotFoundException) {
                if(MessageBox.Show("缺少 Microsoft Edge WebView2 运行时。打开微软下载页面？","知序刷题",MessageBoxButtons.YesNo)==DialogResult.Yes)Process.Start("https://developer.microsoft.com/microsoft-edge/webview2/");
            } else MessageBox.Show(ex.Message,"知序刷题",MessageBoxButtons.OK,MessageBoxIcon.Warning);
            Close();
        }
    }
}
