const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)]
const main=$('#main'),modal=$('#modal'),side=$('#sidebar')
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const icon=(name,size=18)=>'<i data-lucide="'+name+'" width="'+size+'" height="'+size+'"></i>'
const paint=()=>lucide.createIcons()
const button=(label,action,ic='',cls='')=>'<button class="'+cls+'" onclick="'+action+'">'+(ic?icon(ic):'')+label+'</button>'
const primary=(s,a,i)=>button(s,a,i,'primary')
const link=(s,a,i)=>button(s,a,i,'link')
const tag=(s,cls='')=>'<span class="tag '+cls+'">'+esc(s)+'</span>'
const pct=(a,b)=>b?Math.round(a/b*100)+'%':'—'
const progress=(a,b)=>'<div class="bar"><i style="width:'+(b?a/b*100:0)+'%"></i></div>'
const opts=(values,v)=>values.map(x=>'<option '+(String(v)===String(x)?'selected':'')+'>'+esc(x)+'</option>').join('')
const field=(label,h)=>'<label>'+label+h+'</label>'
const inp=(id,v='',type='text')=>'<input id="'+id+'" type="'+type+'" value="'+esc(v)+'">'
const sel=(id,items,v='',placeholder='',action='')=>'<select id="'+id+'" onchange="'+action+'">'+(placeholder?'<option value="">'+placeholder+'</option>':'')+opts(items,v)+'</select>'
const date=t=>new Date(t*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})
const pending=f=>!['待核对','已核对','解析失败'].includes(f.state)
let S,route,bid,toastTimer,poll,ticker,filter={},pageNo=0,renderId=0
const bank=id=>S.banks.find(x=>x.id==id),file=id=>S.files.find(x=>x.id==id),question=id=>S.questions.find(x=>x.id==id)
const pool=id=>S.questions.filter(q=>!id||q.b==id)
const names=(id,entries,v,ph='',act='')=>'<select id="'+id+'" onchange="'+act+'">'+(ph?'<option value="">'+ph+'</option>':'')+entries.map(x=>'<option value="'+x.id+'" '+(v==x.id?'selected':'')+'>'+esc(x.name)+'</option>').join('')+'</select>'
function say(msg){
 if(modal.open){
  let el=$('#modalMsg')
  if(!el){el=document.createElement('div');el.id='modalMsg';modal.append(el)}
  el.textContent=msg
  return
 }
 $('#toast').textContent=msg;$('#toast').classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.remove('show'),3800)
}
async function api(op,data={}){
 const form=data instanceof FormData
 const r=await fetch(form?'/upload':'/api/'+op,{method:'POST',headers:form?{'X-Study':1}:{'X-Study':1,'Content-Type':'application/json'},body:form?data:JSON.stringify(data)})
 const v=await r.json().catch(()=>({error:'服务返回异常 '+r.status}))
 if(!r.ok||v.error&&op!='report')throw Error(v.error||'操作失败')
 return v
}
window.addEventListener('unhandledrejection',e=>{say(e.reason.message||'请求失败');console.error(e.reason)})
function pop(title,html,wide=false){
 modal.className=wide?'wide':''
 modal.innerHTML='<div class="row between"><h2>'+title+'</h2>'+button('','modal.close()','x','plain')+'</div>'+html
 if(!modal.open)modal.showModal()
 modal.scrollTop=0
 paint()
}
function toggleMenu(){document.body.classList.toggle('menu')}
function go(path){modal.close();document.body.classList.remove('menu');if(location.hash=='#'+path)render();else location.hash=path}
function head(title,actions='',sub=''){
 return '<header><div class="row">'+button('','toggleMenu()','menu','mobile plain')+'<div><h1>'+title+'</h1>'+sub+'</div></div><div class="row wrap">'+actions+'</div></header>'
}
function empty(s,ic='inbox',action=''){return '<div class="empty">'+icon(ic,32)+'<span>'+s+'</span>'+action+'</div>'}
function card(title,content,action=''){return '<section><div class="row between title"><h2>'+title+'</h2>'+action+'</div>'+content+'</section>'}
function tiny(s){return '<small>'+s+'</small>'}
const nav=[['home','layout-dashboard','首页'],['banks','library-big','我的题库'],['all','list-checks','全部题目'],['wrong','book-x','错题本'],['favorites','star','收藏夹'],['history','history','学习记录'],['ai','unplug','连接 AI'],['settings','settings','设置']]
function sidebar(){
 const active=['bank','report','practice'].includes(route)?'banks':route
 side.innerHTML='<div class="logo"><img src="/static/mark.svg" width="38">知序<span>智能刷题</span></div><nav>'+nav.map(([key,i,s])=>button(s+(key=='wrong'&&S.questions.some(q=>q.wrong)?'<b>'+S.questions.filter(q=>q.wrong).length+'</b>':''),"go('"+key+"')",i,active==key?'active':'')).join('')+'</nav><footer><span class="dot"></span>本地存储已连接</footer>'
}
function init(){
 window.addEventListener('hashchange',()=>{if(route=='practice'){clearTimeout(autoSave);cache()}render()})
 window.addEventListener('pagehide',()=>{
    if(route=='practice'&&!busy&&current&&!current.result&&$('#work')){
      const {id:r,pos:n}=current.run
      fetch('/api/session',{method:'POST',keepalive:true,headers:{'X-Study':'1','Content-Type':'application/json'},body:JSON.stringify({r,n,op:'draft',value:readValue()})}).catch(()=>{})
    }
 })
 render()
}
async function render(quiet=false){
 const seq=++renderId
 clearTimeout(poll);clearInterval(ticker)
 if(!quiet){filter={};pageNo=0;window.scrollTo(0,0);modal.close()}
 const data=await api('state')
 if(seq!==renderId)return
 S=data
 const [path,id]=location.hash.slice(1).split('/')
 route=path||'home';bid=Number(id)
 sidebar()
 if(route=='practice')return practice(bid)
 if(route=='report')return report(bid)
 if(route=='bank'&&bank(bid))bankPage()
 else if(route=='home')home()
 else if(route=='banks')banks()
 else if(route=='history')historyPage()
 else if(route=='ai'){connectionPage();paint();return}
 else if(route=='settings')settings()
 else if(['all','wrong','favorites'].includes(route))questionPage()
 else return go('home')
 paint()
 if(S.files.some(pending))poll=setTimeout(()=>render(true),2500)
}
function stats(qs){
 const ids=new Set(qs.map(q=>q.id)),h=S.history.filter(x=>ids.has(x.q)),graded=h.filter(x=>x.score!=null)
 const count=key=>qs.filter(q=>q[key]).length
 return {total:qs.length,done:count('attempts'),wrong:count('wrong'),master:count('master'),correct:graded.filter(x=>x.score==100).length,errors:graded.filter(x=>x.score<100).length,rate:pct(graded.filter(x=>x.score==100).length,graded.length),attempts:h.length,today:h.filter(x=>x.at*1000>=new Date().setHours(0,0,0,0)).length}
}
function metrics(a){return '<div class="metrics">'+a.map(([i,t,n,s,color])=>'<section><div class="row">'+badge(i,color)+t+'</div><strong>'+n+'</strong>'+tiny(s)+'</section>').join('')+'</div>'}
function badge(i,c='blue'){return '<span class="badge '+c+'">'+icon(i,20)+'</span>'}
function home(){
 const m=stats(S.questions),recent=S.runs.find(r=>!r.done),newUser=!S.questions.length
 const dateStr=new Date().toLocaleDateString('zh-CN',{year:'numeric',month:'long',day:'numeric',weekday:'long'})
 main.innerHTML=head('学习概览',button(S.remote?'AI · '+esc(S.connection.status):'连接 AI',"go('ai')",'unplug','aiQuick')+button('模拟考试',"setup(0,'模拟考试')",'timer')+primary('导入资料','upload()','upload'),'<small class="date">'+icon('calendar-days',15)+dateStr+'</small>')+
 (newUser?'<section id="hero"><div><h2>从一份学习资料开始</h2><p>上传文档或图片，自动识别题目，建立你的专属题库。</p>'+primary('选择文件','upload()','file-up')+tiny('或拖放文件到这里')+'</div></section>':'')+
 metrics([['list-checks','累计做题',m.attempts,'今日完成 '+m.today+' 题'],['chart-no-axes-combined','总体正确率',m.rate,'累计答对 '+m.correct+' 题','green'],['book-x','错题本',m.wrong,'待巩固的题目','orange'],['circle-check-big','已掌握',m.master,'还有 '+(m.total-m.done)+' 题未做','violet']])+
 fileAlerts()+'<div class="grid">'+card('我的题库',bankList(S.banks.slice(0,4)),link('全部题库 →',"go('banks')"))+
 card('最近学习',S.runs.length?runList((recent?[recent,...S.runs.filter(r=>r!==recent)]:S.runs).slice(0,3)):empty('开始练习后，进度会保存在这里','history'),link('查看记录',"go('history')"))+'</div>'+
 '<div class="grid">'+card('练习趋势',chart(),tiny('近 7 天 · 做题数'))+card('各题型正确率',types(S.questions))+'</div>'
 const hero=$('#hero')
 if(hero)drop(hero,files=>upload(0,files))
}
function chart(){
 const days=Array.from({length:7},(_,i)=>{const d=new Date();d.setDate(d.getDate()+i-6);return [d.getMonth()+1+'/'+d.getDate(),S.history.filter(h=>new Date(h.at*1000).toDateString()==d.toDateString()).length]})
 const max=Math.max(1,...days.map(x=>x[1]))
 return '<div class="chart">'+days.map(([d,n])=>'<div><b>'+n+'</b><i style="height:'+Math.max(1,n/max*108)+'px"></i>'+tiny(d)+'</div>').join('')+'</div>'
}
function types(qs){return '<div class="types">'+S.types.map(t=>{const rows=qs.filter(q=>q.type==t),m=stats(rows);return '<div><div class="row between">'+t+tiny(rows.length+' 题 · '+m.rate)+'</div>'+progress(m.correct,m.correct+m.errors)+'</div>'}).join('')+'</div>'}
function bankList(rows){
 return rows.length?rows.map((b,i)=>{const m=stats(pool(b.id));return '<button class="list" onclick="go(\'bank/'+b.id+'\')">'+badge('book-open',['blue','green','violet','orange'][i%4])+'<div class="grow"><b>'+esc(b.name)+'</b>'+tiny('已完成 '+m.done+' / '+m.total+' 题　正确率 '+m.rate)+progress(m.done,m.total)+'</div>'+icon('chevron-right')+'</button>'}).join(''):empty('还没有题库','folder-open',link('新建题库','editBank()','plus'))
}
function runList(rows){return rows.map(r=>'<button class="list" onclick="go(\'practice/'+r.id+'\')"><div class="grow"><b>'+esc(bank(r.b)?.name)+'</b>'+tiny(r.mode+' · '+date(r.started)+' · '+r.completed+'/'+r.total+' 题')+'</div>'+tag(r.done?(r.deadline?'考试报告':'已完成'):'继续','blue')+'</button>').join('')||empty('暂无练习记录')}
function fileAlerts(){
 const count=S.files.filter(f=>!f.checked).length
 return count?'<div class="notice row between"><span>'+count+' 份资料正在解析或等待核对</span>'+link('查看导入报告',"go('banks')",'arrow-right')+'</div>':''
}
function fileList(files){return files.map(f=>'<button class="list" onclick="go(\'report/'+f.id+'\')">'+icon('file-text')+'<div class="grow">'+esc(f.name)+tiny(esc(bank(f.b).name)+' · '+pool(f.b).filter(q=>q.file==f.id).length+' 题')+'</div>'+tag(f.state,f.checked?'green':pending(f)?'blue':'orange')+icon('chevron-right')+'</button>').join('')||empty('暂无原始资料')}
function banks(){
 main.innerHTML=head('我的题库',button('新建题库','editBank()','plus')+primary('导入资料','upload()','upload'))+card('全部题库 · '+S.banks.length,bankList(S.banks))+card('资料与导入报告',fileList(S.files))
}
function bankPage(){
 const b=bank(bid),qs=pool(bid),m=stats(qs),runs=S.runs.filter(r=>r.b==bid&&!r.done)
 main.innerHTML=head(esc(b.name),button('管理','editBank(bid)','settings-2')+button('添加资料','upload(bid)','plus')+primary('开始练习','setup(bid)','play'),tiny('我的题库 / '+qs.length+' 道题'))+
 metrics([['book-open','题库进度',pct(m.done,m.total),'已做 '+m.done+' · 未做 '+(m.total-m.done)],['check','累计答对',m.correct,'正确率 '+m.rate,'green'],['x','累计答错',m.errors,'错题本 '+m.wrong+' 题','orange'],['award','已掌握',m.master,'共练习 '+m.attempts+' 次','violet']])+
 '<div class="row wrap space">'+button('全量练习',"setup(bid,'顺序全量')",'layers')+button('智能复习',"setup(bid,'智能复习')",'brain')+button('模拟考试',"setup(bid,'模拟考试')",'timer')+'</div>'+
 (runs.length?card('继续上次练习',runList(runs.slice(0,4))):'')+card('题型分布与正确率',types(qs))+card('资料与导入报告',fileList(S.files.filter(f=>f.b==bid)))+card('题目列表','<div id="questions"></div>')
 listQuestions()
}
function editBank(id){
 const b=bank(id)
 pop(b?'管理题库':'新建题库',field('题库名称',inp('bankName',b?.name))+'<div class="actions">'+primary('保存',"saveBank('"+(b?'rename':'new')+"')")+'</div>'+(b?'<hr>'+field('合并到其他题库',names('dest',S.banks.filter(x=>x.id!=id),0,'选择目标题库'))+'<div class="actions">'+button('合并题库',"saveBank('merge')")+button('删除题库',"saveBank('delete')",'trash-2','danger')+'</div>':''))
}
async function saveBank(act){
 const dest=Number($('#dest')?.value)
 if(act=='merge'&&(!dest||!confirm('将资料、题目和学习记录合并到所选题库？')))return
 if(act=='delete'&&!confirm('永久删除这个题库、原始文件、练习记录和考试记录？此操作无法撤销。'))return
 const b=await api('bank',{act,b:bid,dest,name:$('#bankName').value})
 go(act=='delete'?'banks':'bank/'+b.b)
}
function drop(el,fn){
 el.ondragover=e=>{e.preventDefault();el.classList.add('over')}
 el.ondragleave=()=>el.classList.remove('over')
 el.ondrop=e=>{e.preventDefault();el.classList.remove('over');fn(e.dataTransfer.files)}
}
function upload(id=0,files){
 pop('导入学习资料',field('导入到',names('target',S.banks,id,'新建题库','targetName()'))+'<div id="nameBox">'+field('新题库名称',inp('newName'))+'</div><label class="drop">'+icon('cloud-upload',32)+'<b>选择文件或拖放到这里</b>'+tiny('PDF、Word、TXT、PPT、Excel、JPG、PNG · 可多选')+'<input type="file" id="uploads" multiple accept=".pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt,.png,.jpg,.jpeg"></label><div id="chosen"></div>'+link(S.remote?'管理 AI':'连接 AI',"go('ai')",'unplug')+tiny((S.remote?'当前使用 '+esc(S.connection.model)+'，需要识别的内容会发至云端。':'尚未连接 AI。可提取有明确结构的文字，图片和扫描件需要连接视觉模型。')+'仅打开可信来源的 Office 文件。导入后请对照原件核验数量和答案。')+'<div class="actions">'+primary('开始导入','sendFiles(this)','upload')+'</div>')
 targetName()
 const input=$('#uploads')
 input.onchange=()=>{$('#chosen').textContent=Array.from(input.files).map(f=>f.name).join('、');if(!$('#newName').value)$('#newName').value=input.files[0]?.name.replace(/\.[^.]+$/,'')||''}
 function change(files){input.files=files;input.onchange()}
 drop($('.drop'),change)
 if(files)change(files)
}
function targetName(){$('#nameBox').hidden=!!$('#target').value}
async function sendFiles(btn){
 const data=new FormData()
 if(!$('#uploads').files.length)return say('请选择资料')
 for(const f of $('#uploads').files)data.append('files',f)
 data.append('b',$('#target').value)
 data.append('name',$('#newName').value)
 btn.disabled=true
 try{const b=await api('',data);go('bank/'+b.b)}finally{btn.disabled=false}
}


function questionPage(){
 const mode=route=='wrong'?'错题重做':route=='favorites'?'收藏题目':'按条件练习'
 main.innerHTML=head(nav.find(x=>x[0]==route)[2],primary('开始练习',"setup(Number(filter.b)||0,'"+mode+"')",'play'))+'<section id="questions"></section>'
 listQuestions()
}
function filterBy(k,v){filter[k]=v;pageNo=0;listQuestions()}
function unique(qs,k){return [...new Set(qs.map(q=>q[k]).filter(Boolean))]}
function listQuestions(){
 const rows=pool(route=='bank'?bid:filter.b).filter(q=>route=='wrong'?q.wrong:route=='favorites'?q.fav:true)
 const qs=rows.filter(q=>['chapter','type','topic','level'].every(k=>!filter[k]||filter[k]==q[k])&&q.body.toLowerCase().includes((filter.search||'').toLowerCase()))
 $('#questions').innerHTML='<div class="row wrap filters">'+(route!='bank'?names('bk',S.banks,filter.b,'全部题库',"filterBy('b',this.value)"):'')+
 ['type','chapter','topic','level'].map((k,i)=>sel(k,k=='type'?S.types:unique(rows,k),filter[k],['全部题型','全部章节','全部知识点','掌握程度'][i],"filterBy('"+k+"',this.value)")).join('')+
 '<input type="search" id="search" placeholder="搜索题干，回车确认" value="'+esc(filter.search)+'" onchange="filterBy(\'search\',this.value)"></div>'+tiny('共 '+qs.length+' 道题')+
 (qs.length?qs.slice(pageNo*25,pageNo*25+25).map(q=>'<div class="qrow"><div class="row wrap">'+tag(q.type,'blue')+tag(q.level)+tag(q.review?'题目待确认':q.status)+tiny(esc(q.chapter)+' '+esc(q.topic))+'</div><p class="excerpt">'+esc(q.body||'原图题目')+'</p>'+tiny(esc(bank(q.b).name)+' · 作答 '+q.attempts+' 次 · 正确 '+q.correct+' · 错误 '+q.errors+(q.last?' · '+date(q.last):''))+
 '<div class="row wrap">'+link('练习','single('+q.id+')','play')+link(q.fav?'取消收藏':'收藏','flag('+q.id+',\'fav\')','star')+link(q.focus?'取消重点':'重点复习','flag('+q.id+',\'focus\')','flag')+link(q.master?'取消掌握':'标记已掌握','flag('+q.id+',\'master\')')+link('历史','historyOf('+q.id+')')+(q.wrong?link('移出错题本','flag('+q.id+',\'wrong\')'):'')+'</div></div>').join('')+pager(qs.length,'listQuestions()'):empty('没有符合条件的题目'))
 paint()
}
function pager(n,fn){return '<div class="actions">'+(pageNo?button('上一页','pageNo--;'+fn):'')+tiny('第 '+(pageNo+1)+' / '+Math.ceil(n/25)+' 页')+((pageNo+1)*25<n?button('下一页','pageNo++;'+fn):'')+'</div>'}
async function flag(id,k){await api('flag',{id,k});await render(true)}
async function single(id){const r=await api('new',{id,b:question(id).b,mode:'单题练习'});go('practice/'+r.r)}
function resultLabel(s){return s==null?'未评分':s==100?'正确':s?'得分 '+s:'错误'}
function logList(rows){return rows.map(h=>'<button class="list" onclick="openPast('+h.r+','+h.n+')"><div class="grow"><div class="excerpt">'+esc(question(h.q)?.body||'原图题目')+'</div>'+tiny(date(h.at))+'</div>'+tag(resultLabel(h.score),h.score==null?'':h.score==100?'green':'red')+'</button>').join('')||empty('暂无作答')}
function historyOf(id){pop('作答历史',logList(S.history.filter(x=>x.q==id)))}
let targetN
function openPast(r,n){targetN=n;go('practice/'+r)}
function historyPage(){
 main.innerHTML=head('学习记录')+card('练习与考试',runList(S.runs.slice(pageNo*25,pageNo*25+25))+(S.runs.length>25?pager(S.runs.length,'historyPage();paint()'):''))+card('最近作答',logList(S.history.slice(0,50)))
}
function settings(){
 main.innerHTML=head('设置')+card('AI 服务',connectionInfo(),button('连接 AI',"go('ai')",'unplug'))+
 card('本地数据','<p>'+S.banks.length+' 个题库 · '+S.files.length+' 份资料 · '+S.history.length+' 条作答记录</p><p>关闭服务后，复制整个 data 文件夹即可备份原始资料、题库和学习记录。</p>'+tiny('错题可立即复习，连续答对 3 次标为已掌握。正确率按已评分作答次数计算，部分得分计为未完全正确。'))
}


const providers=[
 ['DeepSeek','https://api.deepseek.com/chat/completions','chat','deepseek-flash',true,'https://platform.deepseek.com/api_keys'],
 ['OpenAI','https://api.openai.com/v1/chat/completions','chat','',true,'https://platform.openai.com/api-keys'],
 ['Claude','https://api.anthropic.com/v1/messages','messages','',true,'https://console.anthropic.com/'],
 ['Gemini','https://generativelanguage.googleapis.com/v1beta/openai/chat/completions','chat','',true,'https://aistudio.google.com/apikey'],
 ['自定义接口','','chat','',false,'']
]
function connectionInfo(){
 const a=S.connection
 return '<div class="row">'+badge('cloud')+'<div><b>'+esc(a.configured?a.model:'尚未连接云端模型')+'</b>'+tiny(a.configured?esc(new URL(a.url).host):'连接后可使用智能识别和主观题批改')+'</div></div>'
}
function connectionPage(){
 const c=S.connection
 main.innerHTML=head('连接 AI','',tiny('填写你自己的云端接口，保存后立即生效。'))+
 '<div class="connectGrid"><section><div class="row between title"><h2>模型连接</h2>'+tag(c.status,c.status=='已连接'?'green':c.status=='连接异常'?'red':'')+'</div>'+
 '<div id="services">'+providers.map(([name],i)=>button(name,'preset('+i+')')).join('')+'</div>'+
 '<div class="keyHeader"><label for="keyInput">API Key</label><a id="getKey" target="_blank" rel="noopener noreferrer">获取密钥 ↗</a></div>'+
 '<div class="secret"><input id="keyInput" type="password" spellcheck="false" autocomplete="off" placeholder="粘贴 API Key"><button class="plain" aria-label="显示或隐藏密钥" onclick="revealKey()">'+icon('eye')+'</button></div>'+
 field('接口地址','<input type="url" spellcheck="false" placeholder="https://…/v1 或完整接口地址" id="serviceUrl">')+
 '<div class="row wrap">'+field('接口格式','<select id="protocol"><option value="chat">Chat Completions</option><option value="messages">Anthropic Messages</option><option value="responses">OpenAI Responses</option></select>')+
 field('模型 ID','<input id="modelId" list="modelList" placeholder="填写服务商提供的模型 ID" spellcheck="false"><datalist id="modelList"></datalist>')+'</div>'+
 '<label class="row"><input type="checkbox" id="vision">模型支持图片识别与图形批改</label>'+
 '<label class="row"><input type="checkbox" id="remember" '+(c.remember?'checked':'')+'>在此 Windows 账户加密保存密钥</label>'+tiny('取消勾选后，密钥仅在这次服务运行期间有效。')+
 '<div id="connectionResult" role="status"></div>'+
 '<div class="actions">'+(c.configured?button('断开连接',"connectAI('disconnect')",'unlink','danger'):'')+button('测试连接',"connectAI('test')",'activity')+primary('验证并保存',"connectAI('save')",'check')+'</div></section>'+
 '<div>'+card('当前连接',connectionInfo())+
 card('使用说明','<p>可选预设，也可以使用自定义 HTTPS 地址。模型 ID 支持手动填写。</p><p>测试只发送一条简短请求，不包含题目或文件。验证通过后，密钥由 Windows 加密保存。</p><p>启用后，服务商会收到需要识别的资料片段、图片或待批改的作答和原文答案，可能产生费用。请只连接可信服务。</p>'+tiny('未连接时仍可按原文标记提取文字、练习和批改客观题。'))+'</div></div>'
 const i=providers.findIndex(p=>p[1]===c.url)
 preset(i<0?4:i,true)
 for(const el of $$('.connectGrid input,.connectGrid select'))el.addEventListener('input',()=>{
   $('#connectionResult').textContent=''
   if(el.id=='serviceUrl'||el.id=='protocol'){
    $('#keyInput').value=''
    keyHint()
    if(el.id=='serviceUrl'){
     $('#getKey').hidden=true
     $$('#services button').forEach((b,i)=>b.classList.toggle('selected',i==4))
    }
   }
   if(el.id=='modelId'&&$('#serviceUrl').value==providers[0][1])$('#vision').checked=el.value=='deepseek-flash'
 })
}
function keyHint(){
 const c=S.connection
 const same=c.configured&&c.url==$('#serviceUrl').value.trim()&&c.protocol==$('#protocol').value
 $('#keyInput').placeholder=same?'已保存密钥，留空继续使用':'粘贴此接口的 API Key'
}
function revealKey(){
 const el=$('#keyInput')
 el.type=el.type=='password'?'text':'password'
 el.nextElementSibling.innerHTML=icon(el.type=='password'?'eye':'eye-off')
 paint()
}
function preset(i,restore=false){
 const [name,url,protocol,model,vision,href]=providers[i],c=S.connection
 $$('#services button').forEach((el,j)=>el.classList.toggle('selected',j===i))
 $('#keyInput').value=''
 $('#keyInput').type='password'
 $('#serviceUrl').value=restore?c.url:url
 $('#protocol').value=restore?c.protocol:protocol
 $('#modelId').value=restore?c.model:model
 $('#modelList').innerHTML=i==0?opts(['deepseek-flash','deepseek-v4-pro']):''
 $('#vision').checked=restore?c.vision:vision
 $('#getKey').hidden=!href
 $('#getKey').href=href
 $('#connectionResult').textContent=''
 keyHint()
}
async function connectAI(action){
 if(action=='disconnect'&&!confirm('断开当前连接并清除软件保存的密钥？'))return
 const el=$('#connectionResult')
 const data={action}
 if(action!='disconnect'){
  data.url=$('#serviceUrl').value.trim()
  data.model=$('#modelId').value.trim()
  data.key=$('#keyInput').value.trim()
  data.vision=$('#vision').checked
  data.remember=$('#remember').checked
  data.protocol=$('#protocol').value
  if(!providers.some(p=>p[1]===data.url)&&data.url&&data.key){
    let u
    try{u=new URL(data.url)}catch{return say('请输入正确的 HTTPS 接口地址')}
    if(u.protocol!='https:')return say('只能使用 HTTPS 接口')
    if(!confirm('即将把 API Key 发送至 '+u.host+' 验证。请确认该域名属于你信任的服务商。'))return
  }
 }
 const panel=$('.connectGrid section')
 panel.inert=true
 el.className='blue'
 el.textContent=action=='disconnect'?'正在断开…':'正在验证接口和模型…'
 try{
  const reply=await api('connection',data)
  if(!el.isConnected)return
  if(action=='test'){
   el.className='green'
   el.textContent='测试成功 · '+reply.latency+' ms。点击「验证并保存」启用。'
  }else{
   S.connection=reply;S.remote=reply.configured;S.vision=reply.vision
   connectionPage();paint()
   $('#connectionResult').className='green'
   $('#connectionResult').textContent=action=='disconnect'?'已断开，软件中保存的密钥已清除。':'已连接并保存，新的识别与批改请求将使用此模型。'
  }
 }catch(error){el.className='red';el.textContent=error.message}
 finally{panel.inert=false}
}

