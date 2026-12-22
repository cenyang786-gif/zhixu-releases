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
let S,route,bid,toastTimer,poll,ticker,filter={},pageNo=0,renderId=0,activeRunId=0,pendingFilter=null
function goFiltered(path,f){pendingFilter=f;go(path)}
let favoriteOrigin=null,favoriteList=null
const previousViews=[]
let returningTo=null,leavingPage=false,savedBeforeNavigation=false
function viewSnapshot(){
 return {path:route+(bid?'/'+bid:''),filter:{...filter},pageNo,scroll:window.scrollY,selected:[...selectedRuns],
  checks:questionSelection?{b:questionSelection.b,ids:[...questionSelection.ids]}:null}
}
function viewExists(page){
 const [path,id]=page.path.split('/')
 if(path==='bank')return !!bank(id)
 if(path==='practice')return S.runs.some(r=>r.id==id)
 if(path==='report')return !!file(id)
 return isMainPage(path)||path==='frequent'
}
function isMainPage(path){return nav.some(([key])=>key===path)}
function pageNavigation(){
 if(route==='home')return ''
 return '<div class="row pageNavigation" aria-label="页面导航">'+
  (isMainPage(route)?'':button('返回上一页','navigatePage(false)','arrow-left','pageBack'))+
  button('回到首页','navigatePage(true)','house','pageHome')+'</div>'
}
async function navigatePage(home){
 if(leavingPage)return
 if(route==='practice'&&busy)return say('正在保存作答，请稍候')
 leavingPage=true
 try{
  if(route==='practice'){
   clearTimeout(autoSave)
   cache()
   await saving
   savedBeforeNavigation=true
  }
  if(!home){
   while(previousViews.length&&!viewExists(previousViews.at(-1)))previousViews.pop()
   returningTo=previousViews.pop()||{path:'home'}
  }
  go(home?'home':returningTo.path)
 }finally{leavingPage=false}
}
function favoriteNavigation(dest){
 if(dest==='favorites'){
  if(route==='favorites')return viewSnapshot()
  if(route==='practice'&&current?.run.id===bid&&collectionFor(current.run)?.route==='favorites'){
   if(!favoriteList)favoriteOrigin=current.run.b?{path:'bank/'+current.run.b}:null
   return favoriteList
  }
  favoriteOrigin=route?viewSnapshot():null
  favoriteList=null
 }else if(route==='favorites'&&dest.startsWith('practice/')&&favoriteOrigin?.path!==dest){
  favoriteList=viewSnapshot()
 }else if(route==='favorites'){
  const origin=favoriteOrigin
  favoriteOrigin=favoriteList=null
  if(origin?.path===dest)return origin
 }else if(!dest.startsWith('practice/')){
  favoriteOrigin=favoriteList=null
 }
 return null
}
function jumpBankLevel(level){filter={subject:filter.subject||'',level};pageNo=0;listQuestions();$('#questions')?.scrollIntoView({behavior:'smooth',block:'start'})}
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
const supportDialog=$('#supportDialog')
let backgroundNotice=false, reportingError=false, supportLogPath
function showSupport(issue){
 const recovery=issue.recovery_path
 supportDialog.innerHTML='<h2 id="supportTitle">'+(issue.code==='permission-denied'?'存储权限不足':'知序刷题遇到错误')+'</h2><p>'+esc(issue.error||'操作未完成。')+'</p>'+
  (recovery?'<p>未保存的输入已暂存，未写入题库。请及时保留以下恢复文件，勿将它作为日志发送：</p><pre>'+esc(recovery)+'</pre>':
  recovery===false?'<p>应急保存失败。请不要关闭软件，先手动复制尚未保存的内容。</p>':'')+
  (issue.log_path||supportLogPath?'<p>请将以下 log 文件发送给开发者：</p><pre>'+esc(issue.log_path||supportLogPath)+'</pre>':'<p>无法获取日志，请将此报错截图发送给开发者。</p>')+
  '<div class="actions">'+primary('知道了','supportDialog.close()')+'</div>'
 if(!supportDialog.open)supportDialog.showModal()
}
async function reportFrontendError(kind){
 if(reportingError||supportDialog.open)return
 reportingError=true
 try{
  const r=await fetch('/api/support-event',{method:'POST',headers:{'X-Study':1,'Content-Type':'application/json'},body:JSON.stringify({kind})})
  const result=r.ok?await r.json():{}
  showSupport({error:'软件遇到异常，请重试。',log_path:result.log_path})
 }catch{showSupport({error:'无法连接本机题库服务。'})}
 finally{reportingError=false}
}
async function permissionNotice(issue){
 // Another action can fail while the current answer is waiting for autosave.
 if(!('recovery_path' in issue)&&route==='practice'&&current&&!current.result&&!current.run.done&&current.run.mode!==memoryMode&&$('#work')){
  const value=readValue()
  if(JSON.stringify(value)!==JSON.stringify(current.value)&&(Array.isArray(value)?value.some(Boolean):value)){
   try{
    const r=await fetch('/api/emergency-draft',{method:'POST',headers:{'X-Study':1,'Content-Type':'application/json'},
     body:JSON.stringify({r:current.run.id,n:current.run.pos,q:current.q.id,value})})
    issue.recovery_path=r.ok?(await r.json()).recovery_path:false
   }catch{issue.recovery_path=false}
  }
 }
 showSupport(issue)
}
async function api(op,data={}){
 const form=data instanceof FormData
 let r
 try{r=await fetch(form?('/upload'+(op?'/'+op:'')):'/api/'+op,{method:'POST',headers:form?{'X-Study':1}:{'X-Study':1,'Content-Type':'application/json'},body:form?data:JSON.stringify(data)})}
 catch(e){void reportFrontendError('request-failed');throw Object.assign(e,{apiError:true})}
 const v=await r.json().catch(()=>({error:'服务返回异常 '+r.status}))
 if(v.code==='permission-denied')await permissionNotice(v)
 else if(r.status>=500)showSupport(v)
 if(!r.ok||v.error&&op!='report')throw Object.assign(Error(v.error||'操作失败'),{apiError:true})
 return v
}
window.addEventListener('unhandledrejection',e=>{if(!e.reason?.apiError)void reportFrontendError('script-error');say(e.reason?.message||'请求失败');console.error(e.reason)})
window.addEventListener('error',()=>void reportFrontendError('script-error'))
const decision=$('#decision'),providerDialog=$('#providerDialog')
function askUser(message,action='确定',title='请确认',textEntry=false){
 if(decision.open)return Promise.resolve(false)
 const input=decision.querySelector('input')
 $('#decisionTitle').textContent=title
 $('#decisionText').textContent=message
 decision.querySelector('.primary').textContent=action
 input.hidden=!textEntry
 input.value=''
 decision.returnValue=''
 return new Promise(resolve=>{
  decision.addEventListener('close',()=>{
   const accepted=decision.returnValue==='ok'
   resolve(textEntry?(accepted?input.value:null):accepted)
   input.value=''
  },{once:true})
  decision.showModal()
  ;(textEntry?input:decision.querySelector('button')).focus()
 })
}
function pop(title,html,wide=false){
 modal.className=wide?'wide':''
 modal.innerHTML='<div class="row between"><h2>'+title+'</h2>'+button('','modal.close()','x','plain')+'</div>'+html
 if(!modal.open)modal.showModal()
 modal.scrollTop=0
 paint()
}
function toggleMenu(){document.body.classList.toggle('menu')}
function go(path){modal.close();document.body.classList.remove('menu');if(location.hash=='#'+path)render();else location.hash=path}
const memoryRoute=source=>source==='record'?'history':source
const memoryLabel=source=>source==='frequent'?'易错题':nav.find(([key])=>key===memoryRoute(source))?.[2]||'背题模式'
const runTitle=r=>r.memory_source?((r.b?bank(r.b)?.name+' · ':'')+memoryLabel(r.memory_source)):r.b?bank(r.b)?.name:r.mode==='收藏题目'?'跨题库收藏':'跨题库 · '+r.mode
function activeRun(){
 // Old unfinished sessions stay in history. Only a timed exam needs a reminder across restarts.
 const runs=S?.runs||[]
 return runs.find(r=>r.id===activeRunId&&!r.done)||runs.find(r=>!r.done&&r.deadline>Date.now()/1000)
}
function resumeBanner(){
 const r=activeRun()
 if(!r||route=='practice')return ''
 const label=(r.subject&&r.subject!='*'?r.subject:'全部学科')+' · '+practiceLabel(r)
 return '<div class="resumeBar"><div class="row grow"><span class="liveDot"></span><div class="grow"><b>正在'+(r.mode===memoryMode?'背题':r.deadline?'考试':'做题')+' · '+esc(label)+'</b>'+tiny(esc(runTitle(r)||'')+' · 第 '+(r.pos+1)+' / '+r.total+' 题（'+(r.mode===memoryMode?'已看':'已答')+' '+r.completed+' 题）')+'</div></div>'+primary(r.mode===memoryMode?'返回背题':'返回做题',"go('practice/"+r.id+"')",'arrow-left')+'</div>'
}
function head(title,actions='',sub=''){
 return pageNavigation()+resumeBanner()+'<header><div class="row">'+button('','toggleMenu()','menu','mobile plain')+'<div><h1>'+title+'</h1>'+sub+'</div></div><div class="row wrap">'+(updateRoutes.includes(route)?'<span id="updateShortcutSlot">'+updateShortcut()+'</span>':'')+actions+'</div></header>'
}
function empty(s,ic='inbox',action=''){return '<div class="empty">'+icon(ic,32)+'<span>'+s+'</span>'+action+'</div>'}
function card(title,content,action=''){return '<section><div class="row between title"><h2>'+title+'</h2>'+action+'</div>'+content+'</section>'}
function tiny(s){return '<small>'+s+'</small>'}
const nav=[['home','layout-dashboard','首页'],['banks','library-big','我的题库'],['all','list-checks','全部题目'],['wrong','book-x','错题本'],['favorites','star','收藏夹'],['focus','flag','不会的题'],['master','circle-check-big','已掌握'],['history','history','学习记录'],['ai','unplug','连接 AI'],['settings','settings','设置']]
function updateNavCounts(){
 for(const badge of side.querySelectorAll('[data-count]')){
  const key=badge.dataset.count
  const count=S.questions.reduce((sum,q)=>sum+Number(!!q[key]),0)
  badge.hidden=!count
  badge.textContent=count||''
 }
}
const displayOptions={
 nav:{side:['panel-left','左侧导航'],top:['panel-top','顶部导航']},
 theme:{light:['sun','白天模式'],dark:['moon','黑夜模式']}
}
const displayState=document.documentElement.dataset
let savingAppearance=Promise.resolve()
function displayTools(){
 return Object.entries(displayOptions).map(([key,choices])=>{
  const next=Object.keys(choices).find(value=>value!==displayState[key])
  const [symbol,label]=choices[next]
  return '<button title="切换到'+label+'" aria-label="切换到'+label+'" onclick="setAppearance(\''+key+'\',\''+next+'\')">'+icon(symbol,17)+'<span>'+label+'</span></button>'
 }).join('')
}
function appearancePanel(){
 const rows=Object.entries(displayOptions).map(([key,choices])=>{
  const title=key==='nav'?'导航位置':'显示模式'
  return '<div class="displayRow"><b>'+title+'</b><div role="group" aria-label="'+title+'">'+
   Object.entries(choices).map(([value,[symbol,label]])=>
   '<button data-choice="'+value+'" aria-pressed="'+(displayState[key]===value)+'" onclick="setAppearance(\''+key+'\',\''+value+'\')">'+icon(symbol,17)+label+'</button>'
   ).join('')+'</div></div>'
 }).join('')
 return card('外观与导航',rows+'<div class="displayRow"><b>做题按钮</b>'+layoutButton()+shortcutButton()+'</div>')
}
function alignNav(){
 if(displayState.nav!=='top')return
 const rail=side.querySelector('nav'),active=rail?.querySelector('.active')
 if(active)rail.scrollLeft=active.offsetLeft-(rail.clientWidth-active.offsetWidth)/2
}
function setAppearance(key,value){
 if(displayState[key]===value)return
 displayState[key]=value
 if(key==='nav')document.body.classList.remove('menu')
 const controls=$('.displayTools')
 const focused=controls.contains(document.activeElement)
 controls.innerHTML=displayTools()
 if(focused)controls.querySelectorAll('button')[key==='nav'?0:1].focus({preventScroll:true})
 for(const el of $$('[data-choice]'))el.setAttribute('aria-pressed',String([displayState.theme,displayState.nav].includes(el.dataset.choice)))
 paint()
 alignNav()
 const prefs={theme:displayState.theme,nav:displayState.nav}
 savingAppearance=savingAppearance.then(()=>api('appearance',prefs)).catch(()=>say('外观已切换，但未能保存，请稍后重试。'))
}
function sidebar(){
 const active=route==='frequent'?'wrong':['bank','report','practice'].includes(route)?'banks':route
 const r=route!='practice'?activeRun():null
 const resumeBtn=r?'<button class="resumeSide" onclick="go(\'practice/'+r.id+'\')"><span class="liveDot"></span><span class="grow"><b>'+(r.mode===memoryMode?'返回背题':'返回做题')+'</b><small>'+esc((r.subject&&r.subject!='*'?r.subject:'全部学科')+' · '+(r.pos+1)+'/'+r.total)+'</small></span>'+icon('arrow-right',16)+'</button>':''
 const navButtons=nav.map(([key,i,s])=>
  (key==='ai'?button('<span>AI 助手</span>','openAssistant()','sparkles'):'')+
  button('<span>'+s+'</span>'+(['wrong','focus','master'].includes(key)?'<b data-count="'+key+'"></b>':''),"go('"+key+"')",i,active==key?'active':'')).join('')
 side.innerHTML='<div class="logo"><img src="/static/mark.svg" width="38">知序<span>智能刷题</span></div>'+resumeBtn+'<nav>'+navButtons+'</nav><div class="displayTools">'+displayTools()+'</div><footer><span class="dot"></span>本地存储已连接</footer>'
 updateNavCounts()
 alignNav()
}
function init(){
 history.scrollRestoration='manual'
 window.addEventListener('resize',alignNav)
 setTimeout(checkAtStartup,1500)
 setInterval(checkAtStartup,10*60*1000)
 window.addEventListener('online',checkAtStartup)
 window.addEventListener('focus',resumeUpdateCheck)
 document.addEventListener('visibilitychange',resumeUpdateCheck)
 window.addEventListener('hashchange',()=>{
  if(decision.open)decision.close('cancel')
  if(providerDialog.open)providerDialog.close()
  if(route==='practice'){clearTimeout(autoSave);if(!savedBeforeNavigation)cache()}
  savedBeforeNavigation=false
  render()
 })
 document.addEventListener('click',e=>{const img=e.target.closest('img.original');if(img&&img.src&&!img.closest('.frame'))openZoom(img.src)})
 window.addEventListener('pagehide',()=>{
    if(route=='practice'&&!busy&&current&&current.run.mode!==memoryMode&&!current.run.done&&!current.result&&$('#work')){
      const {id:r,pos:n}=current.run
      fetch('/api/session',{method:'POST',keepalive:true,headers:{'X-Study':'1','Content-Type':'application/json'},body:JSON.stringify({r,n,op:'draft',value:readValue()})}).catch(()=>{})
    }
 })
 render()
}
async function render(quiet=false){
 const seq=++renderId
 clearTimeout(poll);clearInterval(ticker)
 const dest=location.hash.slice(1)||'home'
 let restore=null
 if(!quiet){
  const source=route?viewSnapshot():null
  restore=favoriteNavigation(dest)
  if(returningTo?.path===dest)restore=returningTo
  if(isMainPage(dest))previousViews.length=0
  else if(!returningTo&&source&&source.path!==dest){
   if(previousViews.at(-1)?.path===dest)previousViews.pop()
   else if(viewExists(source)){
    previousViews.push(source)
    if(previousViews.length>60)previousViews.shift()
   }
  }
  returningTo=null
  questionSelection=null
  selectedRuns.clear()
  for(const id of restore?.selected||[])selectedRuns.add(id)
  filter=pendingFilter||restore?.filter||{};pendingFilter=null;pageNo=restore?.pageNo||0
  window.scrollTo(0,0);modal.close()
 }
 const data=await api('state')
 if(seq!==renderId)return
 S=data
 if(restore?.checks){
  const {b,ids}=restore.checks
  const available=new Set(pool(b).map(q=>q.id))
  if(available.size)questionSelection={b,ids:new Set(ids.filter(id=>available.has(id)))}
 }
 supportLogPath=S.log_path
 if(S.support&&!backgroundNotice){backgroundNotice=true;void permissionNotice(S.support)}
 if(S.files.some(f=>f.subject===undefined)){
  main.innerHTML=card('新版已就绪','<p>请关闭知序刷题窗口，然后双击桌面快捷方式，即可使用学科分类。</p>')
  return
 }
 const [path,id]=location.hash.slice(1).split('/')
 route=path||'home';bid=Number(id)
 updateUndo()
 showUpdateNotice()
 sidebar()
 if(importDraft&&route!='ai'&&importDraft.path===(location.hash.slice(1)||'home'))restoreImport()
 if(route=='practice'){
  if(!S.runs.some(r=>r.id===bid))return go('home')
  await practice(bid)
 }
 else if(route=='report')await report(bid)
 else if(route=='bank'&&bank(bid))bankPage()
 else if(route=='home')home()
 else if(route=='banks')banks()
 else if(route=='history')historyPage()
 else if(route=='ai')connectionPage()
 else if(route=='settings')settings(quiet)
 else if(['all','wrong','favorites','focus','master','frequent'].includes(route))questionPage()
 else return go('home')
 if(seq!==renderId)return
 if(!['practice','report'].includes(route))paint()
 if(restore?.scroll)window.scrollTo(0,restore.scroll)
 if(['practice','report','ai'].includes(route))return
 if(S.files.some(pending))poll=setTimeout(()=>render(true),2500)
}
function stats(qs){
 const ids=new Set(qs.map(q=>q.id)),h=S.history.filter(x=>ids.has(x.q)),graded=h.filter(x=>x.score!=null)
 const count=key=>qs.filter(q=>q[key]).length
 return {total:qs.length,done:count('attempts'),wrong:count('wrong'),master:count('master'),correct:graded.filter(x=>x.score==100).length,errors:graded.filter(x=>x.score<100).length,rate:pct(graded.filter(x=>x.score==100).length,graded.length),attempts:h.length,today:h.filter(x=>x.at*1000>=new Date().setHours(0,0,0,0)).length}
}
function metrics(a){return '<div class="metrics">'+a.map(([i,t,n,s,color,act])=>'<section'+(act?' class="clickable" role="button" tabindex="0" onclick="'+act+'" onkeydown="if(event.key==\'Enter\'||event.key==\' \'){event.preventDefault();this.click()}"':'')+'><div class="row">'+badge(i,color)+t+'</div><strong>'+n+'</strong>'+tiny(s)+'</section>').join('')+'</div>'}
function badge(i,c='blue'){return '<span class="badge '+c+'">'+icon(i,20)+'</span>'}
function home(){
 const m=stats(S.questions),recent=S.runs.find(r=>!r.done),newUser=!S.questions.length
 const dateStr=new Date().toLocaleDateString('zh-CN',{year:'numeric',month:'long',day:'numeric',weekday:'long'})
 main.innerHTML=head('学习概览',button(S.remote?'AI · '+esc(S.connection.status):'连接 AI',"go('ai')",'unplug','aiQuick')+button('背题模式',"setup(0,memoryMode)",'book-open')+button('模拟考试',"setup(0,'模拟考试')",'timer')+primary('导入资料','upload()','upload'),'<small class="date">'+icon('calendar-days',15)+dateStr+'</small>')+
 (newUser?'<section id="hero"><div><h2>从一份学习资料开始</h2><p>上传文档或图片，自动识别题目，建立你的专属题库。</p>'+primary('选择文件','upload()','file-up')+tiny('或拖放文件、文件夹到这里')+'</div></section>':'')+
 metrics([['list-checks','累计做题',m.attempts,'今日完成 '+m.today+' 题','blue',"go('history')"],['chart-no-axes-combined','总体正确率',m.rate,'累计答对 '+m.correct+' 题','green',"go('history')"],['book-x','错题本',m.wrong,'待巩固的题目','orange',"go('wrong')"],['circle-check-big','已掌握',m.master,'连对 3 次自动掌握 · 查看题目','violet',"go('master')"]])+
 fileAlerts()+'<div class="grid">'+card('我的题库',subjectCardList(true)+bankList(regularBanks().slice(0,4)),link('全部题库 →',"go('banks')"))+
 card('最近学习',S.runs.length?runList((recent?[recent,...S.runs.filter(r=>r!==recent)]:S.runs).slice(0,3)):empty('开始练习后，进度会保存在这里','history'),link('查看记录',"go('history')"))+'</div>'+
 '<div class="grid">'+card('练习趋势',chart(),tiny('近 7 天 · 做题数'))+card('各题型正确率',types(S.questions))+'</div>'
 const hero=$('#hero')
 if(hero)drop(hero,batch=>upload(0,batch))
}
function chart(){
 const days=Array.from({length:7},(_,i)=>{const d=new Date();d.setDate(d.getDate()+i-6);return [d.getMonth()+1+'/'+d.getDate(),S.history.filter(h=>new Date(h.at*1000).toDateString()==d.toDateString()).length]})
 const max=Math.max(1,...days.map(x=>x[1]))
 return '<div class="chart">'+days.map(([d,n])=>'<div><b>'+n+'</b><i style="height:'+Math.max(1,n/max*108)+'px"></i>'+tiny(d)+'</div>').join('')+'</div>'
}
function types(qs,bankId=0){return '<div class="types">'+S.types.map(t=>{const rows=qs.filter(q=>q.type==t),m=stats(rows),act=rows.length?(bankId?"openTypedRun("+bankId+",'"+esc(filter.subject||'')+"','"+esc(t)+"')":"goFiltered('all',{type:'"+esc(t)+"'})"):'';return '<div'+(act?' class="typeRow clickable" role="button" tabindex="0" title="'+(bankId?'点击专项练习此题型':'点击查看此题型')+'" onclick="'+act+'" onkeydown="if(event.key==\'Enter\'||event.key==\' \'){event.preventDefault();this.click()}"':' class="typeRow"')+'>'+'<div class="row between">'+t+tiny(rows.length+' 题 · '+m.rate)+'</div>'+progress(m.correct,m.correct+m.errors)+'</div>'}).join('')+'</div>'}
function bankList(rows){
 if(!rows.length&&S.subjectLibrary&&pool(S.subjectLibrary).length)return ''
 return rows.length?rows.map((b,i)=>{const m=stats(pool(b.id));return '<button class="list" onclick="go(\'bank/'+b.id+'\')">'+badge('book-open',['blue','green','violet','orange'][i%4])+'<div class="grow"><b>'+esc(b.name)+'</b>'+bankSubjects(pool(b.id))+tiny('已完成 '+m.done+' / '+m.total+' 题　正确率 '+m.rate)+progress(m.done,m.total)+'</div>'+icon('chevron-right')+'</button>'}).join(''):empty('还没有题库','folder-open',link('新建题库','editBank()','plus'))
}
function runList(rows){return rows.map(r=>'<button class="list" onclick="go(\'practice/'+r.id+'\')"><div class="grow"><b>'+esc(runTitle(r))+'</b>'+tiny((r.subject&&r.subject!='*'?esc(r.subject):'全部学科')+' · '+esc(practiceLabel(r)+(r.memory_type?' · '+r.memory_type:''))+' · '+date(r.started)+' · '+(r.mode===memoryMode?'已看 ':'')+r.completed+'/'+r.total+' 题')+'</div>'+tag(r.done?(r.deadline?'考试报告':r.completed<r.total?'已结束':'已完成'):'继续','blue')+'</button>').join('')||empty('暂无练习记录')}
function fileAlerts(){
 const count=S.files.filter(f=>!f.checked).length
 return count?'<div class="notice row between"><span>'+count+' 份资料正在解析或等待核对</span>'+link('查看导入报告',"go('banks')",'arrow-right')+'</div>':''
}
function fileList(files){
 return files.map(f=>'<div class="list fileEntry"><button class="fileTitle grow" onclick="go(\'report/'+f.id+'\')">'+icon('file-text')+'<div class="grow"><div class="excerpt">'+esc(f.name)+'</div>'+tiny(esc(bank(f.b).name)+' · '+pool(f.b).filter(q=>q.file==f.id).length+' 题 · '+esc(f.subject_reason))+'</div>'+tag(f.state,f.checked?'green':pending(f)?'blue':'orange')+'</button>'+button(esc(f.subject),'editSubject('+f.id+')','pencil','subjectEdit')+(!pending(f)?'<button class="plain danger" title="删除此资料" aria-label="删除资料" onclick="deleteFile('+f.id+')">'+icon('trash-2',17)+'</button>':'')+'</div>').join('')||empty('暂无原始资料')
}
async function deleteFile(id){
 if(!Array.isArray(S.trash))return say('请先重启知序，启用回收站后再删除。')
 const f=file(id)
 if(!f)return
 if(!await askUser('将资料「'+f.name+'」及其题目、相关作答记录移入回收站？可以从「我的题库」恢复。','移入回收站'))return
 const res=await api('delete-file',{f:id})
 notifyDeletion(res.trashId)
 if(route=='report'&&bid==id)go('bank/'+res.b)
 else await render(true)
}
// Portable banks use a separate path from document extraction. No AI is called.
function exportPackage(){
 const id=bid,rows=pool(id)
 if(!rows.length)return say('当前题库没有可导出的题目')
 const subjects=unique(rows,'subject')
 pop('导出题库包',field('导出范围',sel('packScope',subjects,filter.subject,'整个题库'))+
  '<div class="packSummary" id="packSummary"></div>'+
  tiny('包含题干、选项、答案、解析及题图和答案图。不会分享原始文档、学习记录、个人标记或 AI 配置。')+
  '<p id="packStatus" role="status"></p><div class="actions">'+button('取消','modal.close()')+
  '<button class="primary" id="packSave">'+icon('download')+'下载题库包</button></div>')
 const scope=$('#packScope'),summary=$('#packSummary'),save=$('#packSave'),status=$('#packStatus')
 scope.onchange=()=>{
  const qs=rows.filter(q=>!scope.value||q.subject===scope.value)
  summary.innerHTML='<b>'+esc(scope.value||bank(id).name)+'</b>'+tiny(unique(qs,'subject').length+' 门学科 · '+qs.length+' 道题 · '+qs.filter(q=>q.status==='已确认').length+' 道答案已确认')
  status.textContent='接收方在知序 1.5.2 或更高版本的「我的题库」中选择「导入题库包」即可。'
 }
 scope.onchange()
 save.onclick=async()=>{
  save.disabled=scope.disabled=true
  status.textContent='正在整理题目和图片…'
  try{
   const r=await fetch('/bank-package/'+id+'?subject='+encodeURIComponent(scope.value))
   if(!r.ok)throw Error((await r.json().catch(()=>({}))).error||'无法生成题库包，请核对原件和图片')
   const blob=await r.blob()
   if(!save.isConnected||!modal.open)return
   const a=document.createElement('a')
   a.download=(scope.value||bank(id).name).replace(/[\\/:*?"<>|]/g,'_').slice(0,80)+'.zhixu'
   a.href=URL.createObjectURL(blob)
   a.click()
   setTimeout(()=>URL.revokeObjectURL(a.href),60000)
   modal.close()
   say('已发起下载，请将 .zhixu 文件分享给对方。')
  }catch(e){status.textContent=e.message}
  finally{save.disabled=scope.disabled=false}
 }
}
function importPackage(){
 pop('导入题库包','<div class="drop" id="packDrop">'+icon('package-open',32)+
  '<b>拖放一个 .zhixu 文件到这里</b><button id="packChoose">选择题库包</button>'+
  '<input type="file" hidden id="packFile" accept=".zhixu">'+tiny('直接读取题目和答案，不调用 AI')+'</div>'+
  '<div id="packPreview"></div><p id="packStatus" role="status">将新建独立题库，不会覆盖现有题库和进度。</p>'+
  '<div class="actions">'+button('取消','modal.close()')+
  '<button class="primary" id="packStart" disabled>'+icon('upload')+'确认导入</button></div>')
 const drop=$('#packDrop'),picker=$('#packFile'),preview=$('#packPreview'),start=$('#packStart'),status=$('#packStatus')
 let selected
 $('#packChoose').onclick=()=>picker.click()
 function send(file,action,name=''){
  const form=new FormData()
  form.append('bank',file)
  form.append('action',action)
  form.append('name',name)
  return api('bank-package',form)
 }
 async function read(files){
  if(drop.inert)return
  selected=null
  start.disabled=true
  preview.replaceChildren()
  if(files.length!==1||!files[0].name.toLowerCase().endsWith('.zhixu'))return status.textContent='请选择一个由知序导出的 .zhixu 文件。'
  const file=files[0]
  if(file.size>410*1024*1024)return status.textContent='文件过大，请分学科导出。'
  drop.inert=true
  status.textContent='正在检查题库包…'
  try{
   const data=await send(file,'preview')
   if(!modal.open||!preview.isConnected)return
   let name=data.name,i=1
   while(S.banks.some(b=>b.name===name))name=data.name+'（副本 '+i+++'）'
   preview.innerHTML='<div class="packSummary"><b>'+esc(file.name)+'</b>'+tiny(data.count+' 道题 · '+data.images+' 张图片 · '+data.confirmed+' 道答案已确认')+
    '<div class="row wrap">'+Object.entries(data.subjects).map(([k,n])=>tag(k+' · '+n,'blue')).join('')+'</div></div>'+
    field('新题库名称',inp('packName',name))
   status.textContent='只导入题目内容，学习进度从零开始。'
   selected=file
   start.disabled=false
  }catch(e){status.textContent=e.message}
  finally{drop.inert=false}
 }
 picker.onchange=()=>{read(picker.files);picker.value=''}
 drop.ondragover=e=>e.preventDefault()
 drop.ondrop=e=>{e.preventDefault();e.stopPropagation();read(e.dataTransfer.files)}
 start.onclick=async()=>{
  const name=$('#packName').value.trim()
  if(!selected||!name)return status.textContent='请输入新题库名称'
  status.textContent='正在保存题目和图片…'
  modal.inert=true
  const prevent=e=>e.preventDefault()
  modal.addEventListener('cancel',prevent)
  try{
   const result=await send(selected,'import',name)
   go('bank/'+result.b)
   say('已导入 '+result.count+' 道题，可直接练习。')
  }catch(e){status.textContent=e.message}
  finally{modal.inert=false;modal.removeEventListener('cancel',prevent)}
 }
}

function banks(){
 const subjects=subjectCardList(),rows=regularBanks()
 main.innerHTML=head('我的题库',button('导入题库包','importPackage()','package-open')+button('背题模式','setup(0,memoryMode)','book-open')+trashButton()+button('新建题库','editBank()','plus')+primary('导入资料','upload()','upload'))+
  subjects+(!subjects||rows.length?card('全部题库 · '+rows.length,bankList(rows)):'')+
  card('资料与导入报告',fileList(S.files),batchButton(S.files))
}
function bankPage(){
 const b=bank(bid),all=pool(bid)
 if(filter.subject&&!all.some(q=>q.subject===filter.subject))filter={};
 const qs=scopedQuestions(all,filter.subject),m=stats(qs),runs=S.runs.filter(r=>r.b==bid&&!r.done&&(!filter.subject||r.subject===filter.subject))
 const showFiles=S.files.filter(f=>f.b==bid&&(!filter.subject||filter.subject==f.subject||qs.some(q=>q.file==f.id)))
 main.innerHTML=head(esc(b.name),button('管理','editBank(bid)','settings-2')+button('添加资料','upload(bid)','plus')+primary('开始练习','setup(bid)','play'),tiny('我的题库 / '+esc(filter.subject||'全部学科')+' · '+qs.length+' 道题'))+courseCards(all)+
 metrics([['book-open','题库进度',pct(m.done,m.total),'已做 '+m.done+' · 未做 '+(m.total-m.done),'blue',"jumpBankLevel('未做')"],['check','累计答对',m.correct,'正确率 '+m.rate,'green',"go('history')"],['x','累计答错',m.errors,'错题本 '+m.wrong+' 题','orange',"goFiltered('wrong',{b:String(bid),subject:filter.subject||''})"],['award','已掌握',m.master,'查看本题库已掌握的题目','violet',"goFiltered('master',{b:String(bid),subject:filter.subject||''})"]])+
 '<div class="row wrap space">'+button('重复题对照','showDuplicates()','list-checks')+button('导出题库包','exportPackage()','package')+'<a class="btn" download href="/export/'+bid+'?subject='+encodeURIComponent(filter.subject||'')+'" title="仅导出文字，不含图片与学习记录">'+icon('download')+'导出纠错题库</a>'+button('全量练习',"setup(bid,'顺序全量')",'layers')+button('背题模式','setup(bid,memoryMode)','book-open')+button('智能复习',"setup(bid,'智能复习')",'brain')+button('模拟考试',"setup(bid,'模拟考试')",'timer')+button(filter.subject?'重置「'+esc(filter.subject)+'」进度':'重置题库进度',"resetBankProgress(bid,filter.subject||'')",'rotate-ccw','danger')+'</div>'+
 (runs.length?card('继续上次练习',runList(runs.slice(0,4))):'')+card('题型分布与正确率',types(qs,bid),tiny('点击任意题型可直接专项练习'))+card('资料与导入报告',fileList(showFiles),batchButton(showFiles)||tiny('点击学科名可调整归类'))+card('题目列表','<div id="questions"></div>')
 listQuestions()
}
function editBank(id){
 const b=bank(id)
 const qs=b?pool(id):[]
 const manage=qs.length?'<hr><div class="row wrap between selectEntry"><div class="grow"><b>只删除部分题目</b>'+tiny('可跨学科、题型和分页勾选。')+'</div>'+primary('批量选择题目','beginSelection('+id+')','list-checks')+'</div><h3>按学科或题型删除</h3><div class="row deleteRange">'+
  field('学科',sel('deleteSubject',unique(qs,'subject'),filter.subject,'选择学科'))+
  field('题型','<select id="deleteType"></select>')+'</div>'+
  '<div class="row between wrap">'+tiny('<span id="deleteCount" role="status"></span>')+
  '<button class="danger" id="previewDeletion">'+icon('trash-2',16)+'预览删除范围</button></div>':''
 pop(b?.subject_library?'管理学科':b?'管理题库':'新建题库',(b?.subject_library?'':field('题库名称',inp('bankName',b?.name))+'<div class="actions">'+primary('保存',"saveBank('"+(b?'rename':'new')+"')")+'</div>')+
  (b?.subject_library?manage+'<hr>'+trashButton():b?manage+'<hr>'+field('合并到其他题库',names('dest',regularBanks().filter(x=>x.id!=id),0,'选择目标题库'))+'<div class="actions">'+button('合并题库',"saveBank('merge')")+button('重置整个题库进度',"resetBankProgress("+id+",'')",'rotate-ccw','danger')+'</div>'+
  '<hr><div class="row between wrap">'+trashButton()+'<details class="bankDanger"><summary>危险操作</summary>'+button('删除整个题库',"saveBank('delete')",'trash-2','danger')+'</details></div>':''))
 if(!qs.length)return
 const subject=$('#deleteSubject'),ty=$('#deleteType'),btn=$('#previewDeletion')
 const scope=()=>qs.filter(q=>q.subject===subject.value&&(ty.value==='*'||q.type===ty.value))
 function refreshCount(){
  const count=scope().length
  btn.disabled=!count
  $('#deleteCount').textContent=count?'已选 '+count+' 道题 · 保留原始资料':'请选择学科和删除范围'
 }
 function refreshTypes(){
  const rows=qs.filter(q=>q.subject===subject.value)
  ty.disabled=!rows.length
  ty.innerHTML='<option value="">选择删除范围</option>'+unique(rows,'type').map(t=>'<option value="'+esc(t)+'">'+esc(t)+' · '+rows.filter(q=>q.type===t).length+' 题</option>').join('')+
   '<option value="*">全部题型 · 删除整门学科</option>'
  refreshCount()
 }
 subject.onchange=refreshTypes
 ty.onchange=refreshCount
 refreshTypes()
 btn.onclick=()=>previewDeletion({kind:ty.value==='*'?'subject':'type',b:id,subject:subject.value,type:ty.value==='*'?undefined:ty.value},btn)
}
function deleteOne(id,btn){
 const q=question(id)
 if(q)return previewDeletion({kind:'question',b:q.b,id,subject:q.subject,type:q.type},btn)
}
function deleteQuestionLink(id){
 return button('删除此题','deleteOne('+id+',this)','trash-2','link danger deleteQuestion')
}
async function previewDeletion(scope,btn){
 if(!Array.isArray(S.trash))return say('请先重启知序，启用回收站后再删除。')
 if(btn.disabled)return
 const previous=modal.open?[...modal.childNodes]:null,scroll=modal.scrollTop
 btn.disabled=true
 let info
 try{info=await api('delete-questions',{...scope,action:'preview'})}
 catch(e){say(e.message);return}
 finally{btn.disabled=false}
 if(!btn.isConnected||!!previous!==modal.open)return
 if(scope.kind==='selected'&&(!questionSelection||questionSelection.ids.size!==scope.ids.length||scope.ids.some(id=>!questionSelection.ids.has(id))))return
 const title={selected:'删除所选题目',subject:'删除整门学科',type:'删除学科下的题型',question:'从题库删除此题'}[scope.kind]
 const label=scope.kind==='selected'?esc(info.name)+' · 仅删除勾选的 '+info.count+' 题':[info.name,scope.subject,scope.type||'全部题型'].map(esc).join(' · ')
 const samples=info.samples.map(x=>'<div>'+tiny(esc(x.subject)+' · '+esc(x.type)+' · '+esc(x.file)+' · 第 '+esc(x.page)+' 页')+'<div>'+esc(x.body||'原图题目')+'</div></div>').join('')
 pop(title,'<p><b>'+label+'</b></p><div class="deleteSamples">'+samples+'</div>'+
  (info.count>info.samples.length?tiny('仅列出前 '+info.samples.length+' 题，删除范围包含全部 '+info.count+' 题。'):'')+
  '<p>将删除 <b class="danger">'+info.count+' 道题</b>'+(info.copies?'（含 '+info.copies+' 个已合并副本）':'')+'及对应的收藏、标记和 '+info.attempts+' 条作答记录。'+
  (info.runs?'涉及 '+info.runs+' 轮学习，空记录会移除。':'')+(info.restored?'范围外的 '+info.restored+' 个合并副本将恢复显示。':'')+
  '题库和原始资料会保留。<b>删除后可撤销，也可从「我的题库 → 回收站」恢复。</b></p>'+
  '<div class="actions"><button id="cancelDeletion">取消</button><button class="confirmDeletion" id="confirmDeletion">确认删除 '+info.count+' 题</button></div>')
 $('#cancelDeletion').onclick=()=>{
  if(!previous)return modal.close()
  modal.replaceChildren(...previous)
  modal.scrollTop=scroll
  btn.focus({preventScroll:true})
 }
 $('#cancelDeletion').focus({preventScroll:true})
 $('#confirmDeletion').onclick=async e=>{
  const confirmButton=e.currentTarget
  confirmButton.disabled=$('#cancelDeletion').disabled=true
  try{
   const result=await api('delete-questions',{...scope,action:'delete',token:info.token})
   notifyDeletion(result.trashId)
   if(confirmButton.isConnected)modal.close()
   if(filter.type===scope.type&&scope.kind==='type'&&(!filter.subject||filter.subject===scope.subject))delete filter.type
   await render(true)
  }catch(e){
   if(confirmButton.isConnected)$('#cancelDeletion').disabled=false
   say(e.message)
  }
 }
}
async function resetBankProgress(b,subject=''){
 const label=subject?'学科「'+subject+'」':'整个题库「'+(bank(b)?.name||'')+'」'
 if(!await askUser('确认重置'+label+'的所有刷题进度与作答记录？\n（原始资料、题目、自定义答案和收藏夹均会保留）','重置进度'))return
 await api('reset-bank',{b,subject})
 activeRunId=0
 modal.close()
 await render(true)
 say('已重置'+label+'的刷题进度')
}
async function saveBank(act){
 if(act==='delete'&&!Array.isArray(S.trash))return say('请先重启知序，启用回收站后再删除。')
 const dest=Number($('#dest')?.value)
 if(act=='merge'&&(!dest||!await askUser('将资料、题目和学习记录合并到所选题库？','合并题库')))return
 if(act=='delete'&&!await askUser('将整个题库「'+bank(bid).name+'」及其全部资料、题目和记录移入回收站？\n只删几道题请点取消，使用「批量选择题目」。','移入回收站'))return
 const b=await api('bank',{act,b:bid,dest,name:$('#bankName').value})
 if(act==='delete')notifyDeletion(b.trashId)
 go(act=='delete'?'banks':'bank/'+b.b)
}
const importTypes='.pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt,.png,.jpg,.jpeg'
const importSuffixes=new Set(importTypes.split(','))
function makeBatch(){
 const rows=[]
 let skipped=0,failed=0
 function accepts(path){
  const name=path.split('/').pop()
  return !path.split('/').some(part=>part.startsWith('.')||part.startsWith('~$'))&&importSuffixes.has(name.slice(name.lastIndexOf('.')).toLowerCase())
 }
 function add(file,path=file.webkitRelativePath||file.name){
  if(accepts(path))rows.push({file,path})
  else skipped++
 }
 async function visit(entry,parent=''){
  const path=parent+entry.name
  if(entry.name.startsWith('.')||entry.name.startsWith('~$')){skipped++;return}
  try{
   if(entry.isFile){
    if(!accepts(path)){skipped++;return}
    add(await new Promise((resolve,reject)=>entry.file(resolve,reject)),path)
   }else if(entry.isDirectory){
    const reader=entry.createReader()
    // Chromium can return only the first 100 entries in a single read.
    while(true){
     const page=await new Promise((resolve,reject)=>reader.readEntries(resolve,reject))
     if(!page.length)break
     for(const item of page)await visit(item,path+'/')
    }
   }
  }catch{failed++}
 }
 return {add,visit,finish(){
  const notes=[]
  if(skipped)notes.push('已跳过 '+skipped+' 项不支持的格式或隐藏、临时文件')
  if(failed)notes.push(failed+' 项无法读取')
  if(!rows.length)notes.unshift('没有找到可导入的资料，请检查文件格式或点「选择文件夹」重试')
  return {rows,notice:notes.join('。')}
 }}
}
function drop(el,fn){
 el.ondragover=e=>{e.preventDefault();el.classList.add('over')}
 el.ondragleave=e=>{if(!el.contains(e.relatedTarget))el.classList.remove('over')}
 el.ondrop=e=>{
  e.preventDefault()
  el.classList.remove('over')
  // Capture all handles synchronously before the drag data store closes.
  const items=[...(e.dataTransfer.items||[])].filter(x=>x.kind==='file')
  const entries=items.map(x=>x.webkitGetAsEntry?.()||x.getAsFile())
  const roots=entries.length?entries:[...e.dataTransfer.files]
  if(!roots.length)return
  fn(async()=>{
   const batch=makeBatch()
   for(const item of roots){
    if(item instanceof File)batch.add(item)
    else if(item)await batch.visit(item)
   }
   return batch.finish()
  })
 }
}
let importDraft=null
function importAIInfo(){
 return link(S.remote?'管理 AI':'连接 AI','manageImportAI()','unplug')+tiny((S.remote?'当前使用 '+esc(S.connection.model)+'，需要识别的内容会发至云端。学科不明时会发送正文片段辅助归类。':'尚未连接 AI。可提取有明确结构的文字，图片和扫描件需要连接视觉模型。')+'仅打开可信来源的 Office 文件。导入后请对照原件核验数量和答案。')
}
function manageImportAI(){
 importDraft={path:location.hash.slice(1)||'home',nodes:[...modal.childNodes],scroll:modal.scrollTop}
 modal.close()
 modal.replaceChildren()
 go('ai')
}
function restoreImport(){
 const draft=importDraft
 importDraft=null
 modal.className=''
 modal.replaceChildren(...draft.nodes)
 $('#importAI').innerHTML=importAIInfo()
 modal.showModal()
 modal.scrollTop=draft.scroll
 paint()
}
function templatePanel(){
 const formats=[['docx','Word'],['xlsx','Excel'],['txt','TXT']]
 return '<section class="templates" aria-label="下载题目模板">'+
  '<div class="templateTip">'+icon('file-text',19)+'<b>建议先按模板编辑文件，再上传</b></div>'+
  '<small>题干、答案分开填，减少错配。普通资料也可直接上传。</small>'+
  '<div class="row between wrap"><b>下载题目模板</b>'+
  '<button class="link" type="button" aria-expanded="false" aria-controls="templateSample" onclick="showTemplate(this)">查看 12 种题型示例</button></div>'+
  '<div class="templateLinks">'+formats.map(([ext,title])=>'<a class="btn" download href="/templates/'+ext+'">'+icon('download',15)+title+'</a>').join('')+'</div>'+
  '<label class="row"><input type="checkbox" id="templateOnly">只按模板导入，格式不符时停止</label>'+
  '<small>规范模板直接读取，不调用 AI。未修改的示例会跳过。</small>'+
  '<div id="templateSample" hidden><small>Word 每题一张表，Excel 每题一行，TXT 每题一段。</small>'+field('题型示例',sel('sampleType',S.types,S.types[0],'','sampleOfType()'))+
  '<div id="sampleBody"></div><small>保留模板标题和字段名，未改动的示例会跳过。学科可以逐题填写，上传时手动指定学科将覆盖整份文件。画图题先写作图要点，导入后可补充答案图片。</small></div></section>'
}
let templateExamples
async function showTemplate(btn){
 const box=$('#templateSample')
 box.hidden=!box.hidden
 btn.setAttribute('aria-expanded',String(!box.hidden))
 btn.textContent=box.hidden?'查看 12 种题型示例':'收起示例'
 if(box.hidden)return
 try{
  templateExamples??=await (await fetch('/static/template_examples.txt')).json()
  if(box.isConnected)sampleOfType()
 }catch{box.querySelector('#sampleBody').textContent='示例加载失败，请重新展开或直接下载模板。'}
}
function sampleOfType(){
 if(!templateExamples)return
 const [,chapter,topic,stem,options,answer,note]=templateExamples.find(row=>row[0]===$('#sampleType').value)
 $('#sampleBody').innerHTML=tiny('计算机基础 · '+esc(chapter)+' · '+esc(topic))+
  '<b>题干</b><div>'+esc(stem)+'</div>'+options.map((t,i)=>'<div>'+String.fromCharCode(65+i)+'. '+esc(t)+'</div>').join('')+
  '<div class="sampleKey"><b>标准答案</b><div>'+esc(answer)+'</div></div>'+tiny('解析　'+esc(note))
}
function upload(id=0,initialBatch){
 if(importDraft){
  restoreImport()
  if(initialBatch)$('#uploads').appendBatch(initialBatch)
  return
 }
 const separate=!!id&&id===S.subjectLibrary
 pop('导入学习资料','<div class="destination" role="group" aria-label="导入方式">'+
  '<button id="toBank" aria-pressed="'+!separate+'" onclick="setDestination(false)">'+icon('library')+'导入题库</button>'+
  '<button id="toSubjects" aria-pressed="'+separate+'" onclick="setDestination(true)">'+icon('layers')+'按学科分别导入</button></div>'+
  '<div id="subjectHint" '+(separate?'':'hidden')+'>'+tiny('无需创建题库。同名学科自动归到一起，在「我的题库」点学科卡片即可练习。未识别的资料归入「未分类」。')+'</div>'+
  templatePanel()+
  '<div id="bankFields" '+(separate?'hidden':'')+'>'+field('导入到',names('target',regularBanks(),id,'新建题库','targetName();refreshSubjects()'))+
  '<div id="nameBox">'+field('新题库名称',inp('newName'))+'</div></div>'+
  '<div class="drop">'+icon('cloud-upload',32)+'<b>拖放文件或文件夹到这里</b>'+
  '<div class="row">'+button('选择文件',"document.getElementById('uploads').click()",'file-up')+
  button('选择文件夹',"document.getElementById('folderUploads').click()",'folder-open')+'</div>'+
  tiny('含子文件夹 · PDF、Word、TXT、PPT、Excel、JPG、PNG')+
  '<input type="file" id="uploads" multiple hidden accept="'+importTypes+'"><input type="file" id="folderUploads" multiple hidden webkitdirectory></div>'+
  '<small id="scanNote" role="status"></small><div id="chosen"></div><div id="importAI">'+importAIInfo()+'</div>'+
  '<div class="actions">'+primary('开始导入','sendFiles(this)','upload')+'</div>')
 targetName()
 const input=$('#uploads'),folder=$('#folderUploads'),zone=$('.drop'),note=$('#scanNote'),start=$('#modal .actions .primary')
 const rows=[]
 function refresh(){
  const transfer=new DataTransfer()
  for(const row of rows)transfer.items.add(row.file)
  input.files=transfer.files
  previewSubjects(rows,index=>{rows.splice(index,1);refresh()})
 }
 async function append(read){
  if(start.disabled)return
  start.disabled=true
  zone.inert=true
  $('#importAI').inert=true
  note.textContent='正在读取文件列表…'
  try{
   const batch=await read()
   if(!input.isConnected||!modal.open)return
   for(const row of batch.rows)rows.push(row)
   note.textContent=batch.notice
   refresh()
  }finally{
   start.disabled=false
   zone.inert=false
   if(input.isConnected)$('#importAI').inert=false
  }
 }
 for(const picker of [input,folder])picker.onchange=()=>{
  const batch=makeBatch()
  for(const file of picker.files)batch.add(file)
  picker.value=''
  append(()=>batch.finish())
 }
 input.appendBatch=append
 input.refreshSubjects=refresh
 drop(zone,append)
 if(initialBatch)append(initialBatch)
}
function targetName(){$('#nameBox').hidden=!!$('#target').value}
function uploadDestination(){return $('#toSubjects').getAttribute('aria-pressed')==='true'?'subjects':'bank'}
function refreshSubjects(){$('#uploads')?.refreshSubjects?.()}
function setDestination(separate){
 if(separate&&!('subjectLibrary' in S))return say('请重启知序后使用按学科导入。')
 $('#toSubjects').setAttribute('aria-pressed',String(separate))
 $('#toBank').setAttribute('aria-pressed',String(!separate))
 $('#bankFields').hidden=separate
 $('#subjectHint').hidden=!separate
 refreshSubjects()
}
async function sendFiles(btn){
 const files=[...$('#uploads').files],data=new FormData()
 const templateOnly=$('#templateOnly').checked
 if(templateOnly)data.append('template_only','1')
 if(!files.length)return say('请选择资料')
 if(files.length>499)return say('每批最多 499 份资料，请分批导入')
 if(files.reduce((sum,f)=>sum+f.size,0)>=512*1024*1024)return say('本批资料超过 512 MB，请分批导入')
 for(const el of $$('.courseInput'))data.append('subjects',el.dataset.changed?el.value.trim():'')
 const destination=uploadDestination()
 data.append('destination',destination)
 if(destination==='bank'){
  data.append('b',$('#target').value)
  data.append('name',$('#newName').value)
 }
 const original=btn.innerHTML,tokens=[]
 let next=0,done=0,failure
 async function worker(){
  while(!failure&&next<files.length){
   const i=next++,part=new FormData()
   if(templateOnly)part.append('template_only','1')
   part.append('files',files[i],files[i].name)
   try{
    tokens[i]=(await api('file',part)).token
    btn.textContent='已上传 '+(++done)+' / '+files.length
   }catch(e){failure??=Error(files[i].name+'：'+e.message)}
  }
 }
 const prevent=e=>e.preventDefault()
 modal.addEventListener('cancel',prevent)
 modal.inert=true
 btn.disabled=true
 btn.textContent='已上传 0 / '+files.length
 try{
  if(files.length===1)data.append('files',files[0],files[0].name)
  else{
   await Promise.all(Array.from({length:Math.min(3,files.length)},worker))
   // Use selection order, not request completion order, for subjects and duplicates.
   for(const token of tokens)if(token)data.append('tokens',token)
   if(failure){
    data.append('cancel','1')
    if(data.has('tokens'))await api('',data).catch(()=>{})
    throw failure
   }
   btn.textContent=destination==='subjects'?'正在按学科归类…':'正在加入题库…'
  }
  const res=await api('',data)
  go(res.destination==='subjects'?'banks':'bank/'+res.b)
  if(res.skipped?.length)say('重复提交，已跳过：'+res.skipped.map(x=>x.name).join('、'))
  else if(res.destination==='subjects')say('已接收 '+res.ids.length+' 份资料，识别后自动显示学科卡片')
 }catch(e){say(e.message)}
 finally{
  modal.removeEventListener('cancel',prevent)
  modal.inert=false
  btn.disabled=false
  btn.innerHTML=original
 }
}


function mistakeTag(q){
 return q.frequent?tag('易错 · 已错 '+q.mistakes+' 次',q.mistakes>=3?'red':'orange'):''
}
const collections=[
 {route:'frequent',field:'frequent',mode:'易错题',title:'易错题',short:'易错题',empty:'还没有易错题。同一道题累计答错 2 次后会自动加入。'},
 {route:'master',field:'master',mode:'已掌握',title:'已掌握',short:'已掌握',empty:'还没有已掌握的题目。连续答对 3 次，或做题时点击「标记已掌握」。'},
 {route:'favorites',field:'fav',mode:'收藏题目',title:'收藏夹',short:'收藏',empty:'收藏夹还没有题目。做题时点击星标，即可加入这里。'},
 {route:'focus',field:'focus',mode:'不会的题',title:'不会的题',short:'不会',empty:'还没有标记的题目。做题时点击「标记不会」，即可加入这里。'}
]
const collectionFor=run=>collections.find(c=>run?c.mode===run.mode:c.route===route)
let collectionIds=[]
async function practiceCollection(random=false,previous=null,only=null){
 const group=collectionFor(previous)
 if(!previous&&!collectionIds.length)return say('当前没有符合条件的题目')
 const scope=previous?{previous:previous.id,b:previous.b,subject:previous.subject}:{ids:only?[only]:collectionIds,b:Number(filter.b)||0,subject:filter.subject||'*'}
 const res=await api('new',{...scope,mode:group.mode,random})
 go('practice/'+res.r)
}
const memoryButton=()=>button('背题模式','startListMemory()','book-open')
function startListMemory(){
 if(route==='history')return openScopeMemory('history')
 return openScopeMemory(route,{ids:collectionIds,b:Number(filter.b)||0,subject:filter.subject||'*'})
}
async function openScopeMemory(source,scope={}){
 const options={mode:memoryMode,memory_source:source,...scope}
 const path=location.hash
 const {total,available}=await api('range-preview',options)
 if(path!==location.hash)return
 const label=source==='history'?'已作答题目（去重）':source==='record'?'本轮全部题目':memoryLabel(source)
 const detail=!total?'当前范围暂无题目。':!available?'没有已确认的原文答案，请先核对资料。':
  '逐题显示标准答案，只记录浏览进度，不计分。'+(total>available?'跳过 '+(total-available)+' 道没有已确认原文答案的题。':'')
 pop(memoryMode,'<p><b>'+esc(label)+' · 可背 '+available+' / '+total+' 题</b></p>'+tiny(detail)+
  (available?'<label class="row"><input type="checkbox" id="random">随机排序</label>'+
   '<label class="row"><input type="checkbox" id="shuffleOptions">打乱选项（单选、多选）</label>'+
   '<div class="row end space"><button class="primary" id="startMemory">'+icon('book-open')+'开始背题</button></div>':''))
 if(available)$('#startMemory').onclick=async function(){
  this.disabled=true
  try{
   const res=await api('new',{...options,random:$('#random').checked,shuffle_options:$('#shuffleOptions').checked})
   go('practice/'+res.r)
  }finally{this.disabled=false}
 }
}
function questionPage(){
 const group=collectionFor()
 if(group){
  const unfinished=S.runs.find(r=>r.mode===group.mode&&!r.done&&(!filter.b||r.b==filter.b)&&(!filter.subject||r.subject===filter.subject))
  const back=route==='frequent'?button('返回错题本',"go('wrong')",'arrow-left'):''
  main.innerHTML=head(group.title,back+memoryButton()+'<div id="favoriteActions" class="row wrap"></div>',tiny(group.field==='frequent'?'累计答错 2 次自动加入重点复习，按错误次数从多到少排列。连续答对 3 次或标记已掌握后移出，手动标记的「不会」保留。':group.field==='master'?'连续答对 3 次或手动标记后加入。答错或部分正确时移出，不会清除收藏和手动标记的「不会」。':'练习包含筛选后的所有分页。开始后，标记变动在下一轮生效。'))+
   (unfinished?card('上次练习',runList([unfinished])):'')+'<section id="questions"></section>'
  listQuestions()
  return
 }
 const mode=route=='wrong'?'错题重做':'按条件练习'
 const frequent=route==='wrong'?button('易错题 · '+S.questions.filter(q=>q.frequent).length,"go('frequent')",'flame'):''
 main.innerHTML=head(nav.find(x=>x[0]==route)[2],frequent+memoryButton()+primary('开始练习',"setup(Number(filter.b)||0,'"+mode+"')",'play'))+'<section id="questions"></section>'
 listQuestions()
}
function filterBy(k,v){if(k=='b'){filter={};questionSelection=null}if(k=='subject')filter={b:filter.b};filter[k]=v;pageNo=0;listQuestions()}
function unique(qs,k){return [...new Set(qs.map(q=>q[k]).filter(Boolean))]}
function listQuestions(){
 const group=collectionFor(),included=q=>!!q[group.field]
 const allRows=pool(route=='bank'?bid:filter.b).filter(q=>route=='wrong'?q.wrong:group?included(q):true)
 if(filter.subject&&!allRows.some(q=>q.subject===filter.subject))filter={b:filter.b}
 const rows=scopedQuestions(allRows,filter.subject)
 if(route==='frequent')rows.sort((a,b)=>b.mistakes-a.mistakes)
 const qs=rows.filter(q=>['chapter','type','topic','level'].every(k=>!filter[k]||filter[k]==q[k]||(k==='level'&&filter[k]==='已掌握'&&q.master))&&q.body.toLowerCase().includes((filter.search||'').toLowerCase()))
 pageNo=Math.min(pageNo,Math.max(0,Math.ceil(qs.length/25)-1))
 collectionIds=qs.map(q=>q.id)
 if(group){
  $('#favoriteActions').innerHTML=qs.length?
   button('随机练习','practiceCollection(true)','shuffle')+primary('只练'+group.short+' · '+qs.length+' 题','practiceCollection()','play'):
   (S.questions.some(included)?button('清除筛选',"filterBy('b','')",'rotate-ccw'):button('去全部题目',"go('all')",'list-checks'))
 }
 $('#questions').innerHTML='<div class="row wrap filters">'+(route!='bank'?names('bk',group?S.banks.filter(b=>b.id==filter.b||pool(b.id).some(included)):S.banks,filter.b,'全部题库',"filterBy('b',this.value)")+sel('subjectFilter',unique(allRows,'subject'),filter.subject,'全部学科',"filterBy('subject',this.value)"):'')+
 ['type','chapter','topic','level'].map((k,i)=>sel(k,k=='type'?S.types:k=='level'?['未做','不熟悉','重点复习','已掌握']:unique(rows,k),filter[k],['全部题型','全部章节','全部知识点','掌握程度'][i],"filterBy('"+k+"',this.value)")).join('')+
 '<input type="search" id="search" placeholder="搜索题干，回车确认" value="'+esc(filter.search)+'" onchange="filterBy(\'search\',this.value)"></div>'+batchTools(qs.length)+
 (qs.length?qs.slice(pageNo*25,pageNo*25+25).map(q=>questionSelection?batchRow(q):'<div class="qrow"><div class="row wrap">'+tag(q.subject,'violet')+tag(q.type,'blue')+(q.generated?tag('知识点出题','green'):'')+mistakeTag(q)+(q.master?tag('已掌握','green')+(q.focus?tag('重点复习'):''):tag(q.level))+(q.streak?tiny('连对 '+q.streak+' 次'):'')+reviewStatus(q)+tiny(esc(q.chapter)+(q.topic?' · '+esc(q.topic):''))+'</div><p class="excerpt">'+esc(q.body||'原图题目')+'</p>'+(q.generated&&q.knowledge_source?tiny('来源知识点：'+esc(q.knowledge_source.slice(0,80))+(q.knowledge_source.length>80?'…':'')):'')+tiny(esc(bank(q.b).name)+' · 作答 '+q.attempts+' 次 · 正确 '+q.correct+' · 错误 '+q.errors+(q.last?' · '+date(q.last):''))+
 '<div class="row wrap">'+link('练习',group?'practiceCollection(false,null,'+q.id+')':'single('+q.id+')','play')+link(q.fav?'取消收藏':'收藏','flag('+q.id+',\'fav\')','star')+link(q.focus?'取消标记':'标记不会','flag('+q.id+',\'focus\')','flag')+link(q.master?'取消掌握':'标记已掌握','flag('+q.id+',\'master\')')+link('调整学科','editSubject('+q.file+','+q.id+')')+link('历史','historyOf('+q.id+')')+(q.wrong?link('移出错题本','flag('+q.id+',\'wrong\')'):'')+deleteQuestionLink(q.id)+'</div></div>').join('')+pager(qs.length,questionSelection?'showQuestionPage()':'listQuestions()'):empty(group&&!S.questions.some(included)?group.empty:'没有符合条件的题目'))
 syncBatch()
 paint()
}
function pager(n,fn){return '<div class="actions">'+(pageNo?button('上一页','pageNo--;'+fn):'')+tiny('第 '+(pageNo+1)+' / '+Math.ceil(n/25)+' 页')+((pageNo+1)*25<n?button('下一页','pageNo++;'+fn):'')+'</div>'}
async function flag(id,k){await api('flag',{id,k});await render(true)}
async function single(id){
 const r=await api('new',{id,b:question(id).b,mode:'单题练习'})
 go('practice/'+r.r)
}
function verdict(score){
 if(score==null)return {label:'待核对',title:'暂未判定',color:'',style:'pendingResult',symbol:'circle-help'}
 if(score===100)return {label:'正确',title:'回答正确',color:'green',style:'good',symbol:'check'}
 if(score===0)return {label:'错误',title:'回答错误',color:'red',style:'bad',symbol:'x'}
 return {label:'部分正确',title:'部分正确',color:'orange',style:'partial',symbol:'minus'}
}
function logList(rows){return rows.map(h=>{
 const v=verdict(h.score)
 return '<button class="list" onclick="openPast('+h.r+','+h.n+')"><div class="grow"><div class="excerpt">'+esc(question(h.q)?.body||'原图题目')+'</div>'+tiny(date(h.at)+(h.prior?' · 重做前记录，点击查看本题最新作答':''))+'</div>'+tag(v.label,v.color)+'</button>'
}).join('')||empty('暂无作答')}
function historyOf(id){pop('作答历史',logList(S.history.filter(x=>x.q==id)))}
let targetN
function openPast(r,n){targetN=n;go('practice/'+r)}
const selectedRuns=new Set()
function selectRuns(id,checked){
 const ids=id?[id]:S.runs.map(r=>r.id)
 for(const key of ids)checked?selectedRuns.add(key):selectedRuns.delete(key)
 syncRunChecks()
}
function syncRunChecks(){
 const all=$('#selectAllRuns')
 if(!all)return
 const count=selectedRuns.size
 all.checked=count===S.runs.length
 all.indeterminate=count>0&&!all.checked
 for(const box of $$('.runCheck'))box.checked=selectedRuns.has(+box.value)
 $('#deleteSelected').disabled=!count
 $('#runCount').textContent='已选 '+count+' / '+S.runs.length+' 条'
}
function requestDeleteRuns(id){
 const rows=S.runs.filter(r=>id?r.id===id:selectedRuns.has(r.id))
 if(!rows.length)return
 const pendingCount=rows.filter(r=>!r.done).length
 const title=rows.length===S.runs.length&&rows.length>1?'清空全部学习记录？':'删除 '+rows.length+' 条学习记录？'
 const details=rows.length===1?'<p>'+esc(runTitle(rows[0]))+' · '+esc(practiceLabel(rows[0]))+' · '+date(rows[0].started)+'</p>':''
 pop(title,details+'<p>'+(pendingCount?'包含 '+pendingCount+' 条未完成的练习或考试。':'')+'将删除所选记录的作答和进度，并重新统计成绩和错题。题库、原文件和收藏会保留。删除后无法撤销。</p><div class="actions">'+button('取消','modal.close()')+'<button class="deleteConfirm">确认删除</button></div>')
 $('.deleteConfirm').onclick=async function(){
  this.disabled=true
  try{
   const ids=rows.map(r=>r.id)
   const result=await api('delete-runs',{ids})
   if(ids.includes(activeRunId))activeRunId=0
   for(const key of ids)selectedRuns.delete(key)
   modal.close()
   await render(true)
   say('已删除 '+result.deleted+' 条学习记录')
  }finally{this.disabled=false}
 }
}
function historyPage(){
 const ids=new Set(S.runs.map(r=>r.id))
 for(const id of selectedRuns)if(!ids.has(id))selectedRuns.delete(id)
 pageNo=Math.min(pageNo,Math.max(0,Math.ceil(ids.size/25)-1))
 const tools=ids.size?'<div class="row wrap"><label class="runSelect"><input type="checkbox" id="selectAllRuns" onchange="selectRuns(0,this.checked)">全选全部记录</label><small id="runCount"></small><button id="deleteSelected" class="danger" onclick="requestDeleteRuns()">'+icon('trash-2',16)+'删除所选</button></div>':''
 const rows=S.runs.slice(pageNo*25,pageNo*25+25).map(r=>'<div class="runEntry"><input aria-label="选择记录 '+r.id+'" type="checkbox" class="runCheck" value="'+r.id+'" onchange="selectRuns('+r.id+',this.checked)">'+runList([r])+(r.mode===memoryMode||r.deadline&&!r.done?'':button('背题',"openScopeMemory('record',{previous:"+r.id+"})",'book-open','link runMemory'))+button('删除','requestDeleteRuns('+r.id+')','trash-2','link danger')+'</div>').join('')
 main.innerHTML=head('学习记录',memoryButton())+card('练习与考试',(rows||empty('暂无练习记录'))+(ids.size>25?pager(ids.size,'historyPage();paint()'):''),tools)+card('最近作答',logList(S.history.slice(0,50)))
 syncRunChecks()
}
function timeoutFields(prefs){
 return '<div class="row wrap timeoutFields">'+
 field('连接超时（秒）','<input id="connectTimeout" type="number" min="1" max="120" required inputmode="numeric" value="'+esc(prefs?.connect_timeout??10)+'">'+tiny('等待建立连接，1–120 秒'))+
 field('读取超时（秒）','<input id="readTimeout" type="number" min="1" max="600" required inputmode="numeric" value="'+esc(prefs?.read_timeout??90)+'">'+tiny('等待接收数据，1–600 秒'))+'</div>'
}
function settings(quiet=false){
 if(quiet&&(providerDialog.open||decision.open))return
 const scroll=quiet&&$('.providerList')?.scrollTop
 main.innerHTML=head('设置','',tiny('知序刷题 · Windows 桌面版 1.5.2'))+appearancePanel()+
 profileList()+
 card('软件更新','<div id="updateBox">正在读取版本信息…</div>')+
 card('本地数据','<p>'+regularBanks().length+' 个题库 · '+(S.subjectLibrary?unique(pool(S.subjectLibrary),'subject').length:0)+' 门独立学科 · '+S.files.length+' 份资料 · '+S.history.length+' 条作答记录</p><p>新版本首次启动时会先把已有题库和学习记录备份到 data/backups。完整备份请退出软件后复制整个 data 文件夹，包含原始资料和图片。</p>'+tiny('错题可立即复习，连续答对 3 次标为已掌握。正确率按已判定的作答次数计算，部分正确计入未完全正确。'))
 if(scroll&&$('.providerList'))$('.providerList').scrollTop=scroll
 updatePanel('state')
}
let transferId="",cancelling=false
let availableUpdate=null,noticeDismissed=false,updateDownload=null,restarting=false
let checking=null,lastChecked=0,checkEpoch=0,restartTimer,updateMessageShown=false,remindAfter=0
const updateDialog=$('#updateDialog')
const updateRoutes=['home','banks','bank','history','all','favorites','master','focus','wrong']
function updateShortcut(){
 if(!availableUpdate||!updateRoutes.includes(route))return ''
 const text=availableUpdate.pending?'更新已下载，查看重启选项':'有新版本，查看下载更新'
 return '<button class="updateShortcut" aria-label="'+text+'" title="'+text+'" onclick="openUpdateNotice()">'+icon(availableUpdate.pending?'circle-check-big':'download',19)+'</button>'
}
function openUpdateNotice(){
 noticeDismissed=false
 showUpdateNotice()
 $('#updateNotice .primary')?.focus({preventScroll:true})
}
function canRestart(){
 if(busy||modal.open||providerDialog.open||decision.open||importDraft||supportDialog.open||route==='ai')return '请先保存当前输入并完成操作，再到设置中重启。'
 if(S.files.some(pending))return '正在导入资料，请完成后再重启。'
 if(S.runs.some(r=>!r.done&&r.deadline>Date.now()/1000))return '模拟考试还在进行，请交卷后再重启。'
 return ''
}
function cancelButton(){return button('取消更新','cancelUpdate()','x','cancelUpdate')}
async function cancelUpdate(){
 if(restarting||cancelling)return
 cancelling=true
 clearInterval(restartTimer)
 checkEpoch++
 const job=updateDownload
 document.querySelectorAll('.cancelUpdate').forEach(b=>{b.disabled=true;b.textContent='正在取消…'})
 try{
  const result=await api('update',{action:'cancel',transfer:transferId})
  if(!result.cancelled)throw Error('未能确认取消，请检查更新状态。')
  updateDownload=null
  transferId=''
  updateDialog.close()
  if(availableUpdate?.pending)availableUpdate=null
  dismissUpdate()
  if(route==='settings')updatePanel('state')
  say('已取消更新，继续使用当前版本。')
 }catch(e){
  updateDialog.close()
  updateDownload=null
  if(job)await job.catch(()=>{})
  availableUpdate=null
  const state=await api('update',{action:'state'})
  rememberUpdate(state)
  if(route==='settings')updatePanel('state')
  say(state.pending?'取消未完成，更新仍待安装。请在设置中重试。':e.message)
 }finally{cancelling=false}
}
function deferRestart(reason=''){
 clearInterval(restartTimer)
 if(restarting||cancelling)return
 updateDialog.close()
 dismissUpdate()
 if(route==='settings')updatePanel('state')
 say(reason||'更新已就绪，下次打开知序时生效。')
}
async function restartUpdate(btn){
 if(restarting||cancelling)return
 clearInterval(restartTimer)
 const blocked=canRestart()
 if(blocked)return deferRestart(blocked)
 restarting=true
 document.querySelectorAll('.cancelUpdate').forEach(b=>b.disabled=true)
 btn.disabled=true
 btn.textContent='正在重启…'
 if(updateDialog.open){
  $('#transferTitle').textContent='正在重启知序'
  $('#transferHint').textContent='正在保存进度，稍后会自动打开新版。'
  $('#transferLater').disabled=true
 }
 function failed(message){
  restarting=false
  updateDialog.close()
  showUpdateNotice(message)
  if(route==='settings')updatePanel('state')
  say(message)
 }
 try{
  clearTimeout(autoSave)
  if(route==='practice')cache()
  await Promise.all([saving,savingAppearance])
  const state=await api('update',{action:'restart'})
  if(!state.restarting)throw Error('请检查更新状态。')
  setTimeout(()=>failed('如未重启，请手动关闭并重新打开知序。'),15000)
 }catch(e){failed(e.message||'请手动重启知序。')}
}
function restartButton(){return primary('立即重启','restartUpdate(this)','refresh-cw')}
function showUpdateNotice(error=''){
 const u=availableUpdate
 document.body.classList.toggle('hasUpdate',!!u)
 const slot=$('#updateShortcutSlot')
 if(slot)slot.innerHTML=updateShortcut()
 let box=$('#updateNotice')
 if(!u||noticeDismissed||!updateRoutes.includes(route)){
  box?.remove()
  if(slot&&u)paint()
  return
 }
 if(!box){
  box=document.createElement('section')
  box.id='updateNotice'
  box.setAttribute('aria-label','软件更新提醒')
  box.setAttribute('aria-live','polite')
  document.body.appendChild(box)
 }
 const heading=u.pending?'更新已就绪':'发现新版本 '+esc(u.latest)
 const message=u.pending?(u.desktop?'下载和校验完成，重启后自动安装。':'请退出知序服务并重新打开，完成更新。'):
   u.full?'本次需要下载完整版，请在设置中查看升级说明。':
   '更新包约 '+Math.ceil(u.size/1024)+' KB。'+(u.desktop?'校验后自动重启，可稍后重启。':'重启后生效。')+'题库和进度会保留。'
 box.innerHTML='<div class="row">'+badge(u.pending?'circle-check-big':'download',u.pending?'green':'blue')+
  '<div class="grow"><h2>'+heading+'</h2>'+tiny(esc(error)||message)+'</div></div>'+
  '<div class="row noticeActions">'+(u.pending?cancelButton()+(u.desktop?button('稍后重启','dismissUpdate()','','plain')+restartButton():primary('知道了','dismissUpdate()')):
  button('稍后提醒','dismissUpdate()','','plain')+(u.full?primary('查看更新',"go('settings')"):
   updateDownload?'<button disabled>正在下载并校验…</button>':primary(error?'重试下载':'下载更新','downloadFromNotice()','download')))+'</div>'
 paint()
}
function dismissUpdate(){noticeDismissed=true;remindAfter=Date.now()+60*60*1000;showUpdateNotice()}
function rememberUpdate(u){
 if(u.newer||u.pending){
  if(u.latest!==availableUpdate?.latest||!!u.pending!==!!availableUpdate?.pending||Date.now()>=remindAfter)noticeDismissed=false
  availableUpdate=u
 }else if(u.newer===false)availableUpdate=null
 showUpdateNotice()
}
function checkAtStartup(){
 if(checking||updateDownload||cancelling||restarting||availableUpdate?.pending||updateDialog.open)return
 const epoch=checkEpoch
 lastChecked=Date.now()
 checking=(async()=>{
  try{
   const state=await api('update',{action:'state'})
   if(!updateMessageShown&&state.message){
    updateMessageShown=true
    say(state.message)
   }
   if(epoch!==checkEpoch||!state.repo)return
   const result=state.pending?state:await api('update',{action:'check'})
   if(epoch!==checkEpoch||updateDownload)return
   rememberUpdate(result)
   if(route==='settings'&&!$('#updateRepo')&&availableUpdate)updatePanel('state')
  }catch{
   // A failed background check must never interrupt study.
  }finally{checking=null}
 })()
 return checking
}
function resumeUpdateCheck(){
 if(!document.hidden&&Date.now()-lastChecked>=60000)checkAtStartup()
}
function showTransfer(u){
 updateDialog.innerHTML='<div class="transferHead">'+badge('download')+
  '<div class="grow"><h2 id="transferTitle">正在准备更新</h2>'+tiny('知序刷题　'+esc(u.version)+' → '+esc(u.latest))+'</div></div>'+
  '<div class="row between transferStats"><span id="transferStatus" role="status">正在连接更新源</span><b id="transferPercent"></b></div>'+
  '<progress id="transferBar" max="100" aria-label="更新下载进度"></progress>'+
  '<div class="row between transferInfo"><small id="transferBytes"></small><small id="transferSource"></small></div>'+
  '<p id="transferHint">'+(u.desktop?'校验通过后将自动重启知序，你可以选择稍后重启。':'校验通过后请手动重启服务。')+'</p>'+
  '<div id="transferActions" class="row wrap">'+cancelButton()+'</div>'
 if(!updateDialog.open)updateDialog.showModal()
 updateDialog.oncancel=e=>{
  e.preventDefault()
  if(!updateDownload&&!restarting)deferRestart()
 }
 paint()
}
function transferProgress(p){
 const phase=p.phase
 if(!['connecting','downloading','verifying','staging','ready'].includes(phase))return
 const total=p.total||0,received=Math.min(p.received||0,total)
 const percent=total?Math.min(received===total?100:99,Math.round(received*100/total)):0
 const bar=$('#transferBar')
 if(!bar)return
 $('#transferStatus').textContent=({connecting:'正在连接更新源',downloading:'正在下载',verifying:'正在校验更新包',staging:'正在准备安装',ready:'下载和校验完成'})[phase]
 if(phase==='connecting'||!total)bar.removeAttribute('value')
 else bar.value=percent
 $('#transferPercent').textContent=total?percent+'%':''
 const size=n=>(n/1024).toFixed(1)+' KB'
 $('#transferBytes').textContent=total?size(received)+' / '+size(total):''
 $('#transferSource').textContent=p.source||''
}
function readyToRestart(){
 const reason=canRestart()
 if(reason)return deferRestart(reason)
 $('#transferTitle').textContent='更新已就绪'
 $('#transferActions').innerHTML=cancelButton()+'<button id="transferLater" onclick="deferRestart()">稍后重启</button>'+restartButton()
 $('#transferLater').focus()
 paint()
 let remaining=3
 const tick=()=>{
  $('#transferHint').textContent=remaining+' 秒后自动重启，题库和学习进度会保留。'
  if(remaining--===0)restartUpdate($('#transferActions .primary'))
 }
 restartTimer=setInterval(tick,1000)
 tick()
}
async function downloadFromNotice(){
 if(cancelling||!availableUpdate||availableUpdate.full||updateDownload||restarting||updateDialog.open)return
 const u=availableUpdate
 if(u.pending)return
 checkEpoch++
 showTransfer(u)
 transferId=crypto.randomUUID()
 updateDownload=api('update',{action:'download',version:u.latest,transfer:transferId})
 const job=updateDownload
 let timer
 const pollProgress=async()=>{
  try{
   const p=await api('update',{action:'progress'})
   if(job===updateDownload&&p.version===u.latest){
    transferProgress(p)
    $('#transferTitle').textContent=p.phase==='connecting'?'正在准备更新':p.phase==='downloading'?'正在下载更新':'正在校验更新'
   }
  }catch{/* The download request reports its own errors. */}
  if(job===updateDownload)timer=setTimeout(pollProgress,180)
 }
 timer=setTimeout(pollProgress,80)
 try{
  const result=await job
  if(job!==updateDownload||cancelling)return
  if(result.cancelled){updateDownload=null;updateDialog.close();return say('已取消更新。')}
  if(!result.pending)throw Error('未能确认下载完成，请重试。')
  updateDownload=null
  rememberUpdate(result)
  if(route==='settings')updatePanel('state')
  const total=result.size||u.size
  transferProgress({phase:'ready',received:total,total,source:result.source||u.source})
  if(result.desktop)readyToRestart()
  else{
   updateDialog.close()
   say('更新已下载，请退出服务并重新打开知序。')
  }
 }catch(e){
  if(job!==updateDownload||cancelling)return
  updateDownload=null
  updateDialog.close()
  showUpdateNotice(e.message)
  if(route==='settings')updatePanel('state')
  say(e.message||'更新未完成，请重试。')
 }finally{clearTimeout(timer)}
}
async function updatePanel(action){
 if(action==='download')return downloadFromNotice()
 const box=$('#updateBox')
 if(!box)return
 const repo=$('#updateRepo')?.value.trim()||''
 const old=box.innerHTML
 if(action!=='state'){checkEpoch++;lastChecked=Date.now()}
 box.textContent=action=='check'?'正在检查可用更新…':'正在读取版本信息…'
 try{
  const r=action==='state'&&updateDownload?await updateDownload:action==='state'&&availableUpdate?availableUpdate:await api('update',{action,repo})
  rememberUpdate(r)
  if(!box.isConnected)return
  const base=r.repo?'https://github.com/'+r.repo+'/releases/latest':''
  const linkToFull='<a class="btn" target="_blank" rel="noopener noreferrer" href="'+esc(r.fullUrl)+'">下载完整版</a>'
  let message=r.message||'启动时和运行期间每 10 分钟检查新版，不上传题库和 AI 配置。'
  let controls=button('检查更新',"updatePanel('check')",'refresh-cw')
  if(!r.repo){
   message='尚未配置更新源。首次使用请填写发布者提供的 GitHub 仓库地址，通过签名验证后自动保存。'
   controls='<input id="updateRepo" aria-label="GitHub 仓库地址" placeholder="用户名/仓库名" style="max-width:340px">'+controls
  }else if(r.pending){
   message='更新已下载并通过校验。请保存作答，退出所有知序窗口并重新打开，更新将在启动时安装。'
   if(r.desktop)message='更新已下载并通过校验。点击立即重启，知序会关闭当前窗口、安装更新并自动重新打开。也可以稍后再重启。'
   controls=tag('重启后生效','green')+cancelButton()+(r.desktop?restartButton():'')
  }else if(r.newer){
   message='发现新版本 '+r.latest+(r.full?'，运行环境已变化，请下载完整包覆盖升级。':'，更新包约 '+Math.ceil(r.size/1024)+' KB。'+(r.desktop?'校验成功后将自动重启，可稍后重启。':''))
   controls=r.full?linkToFull:primary('下载更新','downloadFromNotice()','download')
  }else if(action=='check')message='当前已是最新版本。'
  box.innerHTML='<div class="row wrap">'+tag('当前版本 '+esc(r.version),'blue')+(base?'<a target="_blank" rel="noopener noreferrer" href="'+esc(base)+'">'+'GitHub</a>':'')+(r.gitee?'<a target="_blank" rel="noopener noreferrer" href="https://gitee.com/'+esc(r.gitee)+'/releases">Gitee</a>':'')+'</div><p>'+esc(r.source?'本次线路 · '+r.source+'　':r.gitee?'Gitee 优先，GitHub 备用。':'')+esc(message)+'</p><div class="row wrap">'+controls+'</div>'
  paint()
 }catch(e){
  box.innerHTML=old
  if($('#updateRepo'))$('#updateRepo').value=repo
  say(e.message)
 }

}


const providers=[
 ['DeepSeek','https://api.deepseek.com/chat/completions','chat','deepseek-flash',true,'https://platform.deepseek.com/api_keys'],
 ['OpenAI','https://api.openai.com/v1/chat/completions','chat','',true,'https://platform.openai.com/api-keys'],
 ['Claude','https://api.anthropic.com/v1/messages','messages','',true,'https://console.anthropic.com/'],
 ['Gemini','https://generativelanguage.googleapis.com/v1beta/openai/chat/completions','chat','',true,'https://aistudio.google.com/apikey'],
 ['自定义接口','','chat','',false,'']
]
let editingProvider='',editorConfig,providerBusy=false
function providerLabel(c){
 return c.name||providers.find(row=>row[1]===c.url)?.[0]||new URL(c.url).host
}
function profileList(){
 const c=S.connection
 if(!c.providerEditor)return card('AI 服务',tiny('当前服务版本较旧，请完全退出并重新启动知序后再设置 AI 服务。'))
 const items=c.configured?[c,...c.profiles]:c.profiles
 const rows=items.map(p=>{
  const active=p===c,name=providerLabel(p),id=esc(p.id||'')
  return '<li class="providerRow'+(active?' inUse':'')+'" data-provider="'+id+'">'+
   '<span class="providerIcon" aria-hidden="true">'+esc([...name][0].toUpperCase())+'</span>'+
   '<div class="grow"><div class="providerName"><b title="'+esc(name)+'">'+esc(name)+'</b>'+
   (active?tag('使用中','blue'):'')+(!p.remember?tag('仅本次'):'')+(active&&c.status==='连接异常'?tag(c.status,'red'):'')+'</div>'+
   '<small title="'+esc(p.url)+'">'+esc(p.url)+'</small></div>'+
   '<div class="providerModel" title="'+esc(p.model)+'">'+icon('box',16)+'<bdi>'+esc(p.model)+'</bdi></div>'+
   '<div class="row providerActions">'+(active?'':button('使用','manageProvider(this,true)','check'))+
   button('编辑','editProvider(this)','pencil')+button(active?'断开':'移除','manageProvider(this,false)',active?'unlink':'trash-2','link danger')+'</div></li>'
 }).join('')
 const title='AI 服务'+(items.length?' '+tag(items.length+' 家'):'')
 return card(title,(rows?'<ul class="providerList" aria-label="AI 供应商" tabindex="0">'+rows+'</ul>':tiny('尚未连接。添加供应商后，可使用 AI 解题、识别与批改。'))+
  (rows?tiny('点击「使用」切换默认供应商和模型。仅在助手中切换，不影响导入和批改。'):''),
  button('添加供应商','editProvider()','plus'))
}
function updateProviders(reply,message,showFirst=false){
 const scroll=$('.providerList')?.scrollTop
 S.connection=reply;S.remote=reply.configured;S.vision=reply.vision
 if(route==='ai')connectionPage()
 else if(route==='settings')settings()
 paint()
 if(!showFirst&&scroll&&$('.providerList'))$('.providerList').scrollTop=scroll
 say(message)
}
async function manageProvider(btn,activate){
 if(providerBusy)return
 const id=btn.closest('li').dataset.provider
 const p=id?S.connection.profiles.find(x=>x.id===id):S.connection
 if(!p)return say('连接已变更，请刷新页面。')
 const name=providerLabel(p)
 if(!activate&&!await askUser('将清除「'+name+'」保存的密钥，其他供应商会保留。',id?'移除':'断开连接',id?'移除供应商':'断开当前连接'))return
 providerBusy=true
 btn.disabled=true
 try{
  const reply=await api('connection',{action:activate?'default':id?'remove':'disconnect',provider:id})
  if(activate)assistantChoice=null
  updateProviders(reply,activate?'已启用 '+name+' · '+reply.model:id?'已移除供应商':'已断开连接',activate)
 }catch(e){say(e.message)}
 finally{providerBusy=false;btn.disabled=false}
}
function connectionPage(){
 main.innerHTML=head('连接 AI',importDraft?primary('返回导入','go(importDraft.path)','arrow-left'):'')+profileList()+
 card('使用说明','<p>选择预设或填写可信的自定义接口。测试和验证会发送简短请求，可能产生费用。只修改超时无需调用模型。</p>'+
 '<p>使用 AI 时，服务商会收到相关题目、资料片段、图片或作答。请妥善保管密钥。</p>'+tiny('未连接时仍可按原文标记提取文字、练习和批改客观题。'))
}
function editProvider(btn){
 if(providerBusy||providerDialog.open)return
 const c=S.connection
 editingProvider=btn?btn.closest('li').dataset.provider:c.configured?'new':''
 editorConfig=editingProvider?c.profiles.find(p=>p.id===editingProvider):c
 const p=editorConfig
 if(btn&&!p)return say('供应商已变更，请刷新页面。')
 providerDialog.innerHTML='<div class="row between title"><h2 id="editorTitle">'+(btn?'编辑供应商':'添加供应商')+'</h2>'+
 '<button class="plain" aria-label="关闭供应商设置" onclick="providerDialog.close()">'+icon('x')+'</button></div>'+
 '<div class="providerEditor">'+
 '<div id="services">'+providers.map(([name],i)=>button(name,'preset('+i+')')).join('')+'</div>'+
 '<label>供应商名称（选填）<input id="providerName" maxlength="60" placeholder="默认使用接口域名" value="'+esc(p?.name||'')+'"></label>'+
 '<div class="keyHeader"><label for="keyInput">API Key</label><a id="getKey" target="_blank" rel="noopener noreferrer">获取密钥 ↗</a></div>'+
 '<div class="secret"><input id="keyInput" type="password" spellcheck="false" autocomplete="off" placeholder="粘贴 API Key"><button class="plain" aria-label="显示或隐藏密钥" onclick="revealKey()">'+icon('eye')+'</button></div>'+
 field('接口地址','<input type="url" spellcheck="false" placeholder="中转站填 https://你的域名 或 https://你的域名/v1" id="serviceUrl">')+
 '<div class="row wrap">'+field('接口格式','<select id="protocol"><option value="chat">Chat Completions</option><option value="messages">Anthropic Messages</option><option value="responses">OpenAI Responses</option></select>')+
 field('默认模型 '+link('获取可用模型',"connectAI('models')"),'<input id="modelId" maxlength="200" placeholder="搜索模型或输入模型 ID" spellcheck="false">')+'</div><div id="modelPicker" class="aiModels"></div>'+
 timeoutFields(p)+
 '<label class="row"><input type="checkbox" id="vision">模型支持图片识别与图形批改</label>'+
 '<label class="row"><input type="checkbox" id="remember" '+(p?.remember!==false?'checked':'')+'>在此 Windows 账户加密保存密钥</label>'+tiny('取消勾选后，密钥仅在这次服务运行期间有效。')+
 '<div class="providerFooter"><div id="connectionResult" role="status"></div>'+
 '<div class="actions">'+button('取消','providerDialog.close()')+button('测试连接',"connectAI('test')",'activity')+
 '<button class="primary" id="providerSave" onclick="connectAI(\'save\')">验证并保存</button></div></div></div>'
 const i=providers.findIndex(row=>row[1]===p?.url)
 preset(i<0?4:i,!!p)
 for(const el of $$('.providerEditor input,.providerEditor select'))el.addEventListener('input',()=>{
   $('#connectionResult').textContent=''
   if(['serviceUrl','protocol','keyInput'].includes(el.id)){
    keyHint()
    clearModelPicker()
    if(el.id=='serviceUrl'){
     $('#getKey').hidden=true
     $$('#services button').forEach((b,i)=>b.classList.toggle('selected',i==4))
    }
   }
   if(el.id=='modelId'&&$('#serviceUrl').value==providers[0][1])$('#vision').checked=el.value=='deepseek-flash'
   if(el.id=='modelId')showModelOptions(el.value)
   syncProviderSave()
 })
 paint()
 providerDialog.showModal()
 providerDialog.scrollTop=0
 $('#providerName').focus({preventScroll:true})
}
providerDialog.addEventListener('close',()=>{
 if(providerDialog.open)return
 providerDialog.replaceChildren()
 editorConfig=null
})
function keyHint(){
 const c=editorConfig
 const same=c&&(c.configured||c.id)&&c.url==$('#serviceUrl').value.trim()&&c.protocol==$('#protocol').value
 $('#keyInput').placeholder=same?'已保存密钥，留空继续使用':'粘贴此接口的 API Key'
}
function revealKey(){
 const el=$('#keyInput')
 el.type=el.type=='password'?'text':'password'
 el.nextElementSibling.innerHTML=icon(el.type=='password'?'eye':'eye-off')
 paint()
}
function preset(i,restore=false){
 const [,url,protocol,model,vision,href]=providers[i],c=editorConfig
 $$('#services button').forEach((el,j)=>el.classList.toggle('selected',j===i))
 $('#keyInput').value=''
 $('#keyInput').type='password'
 $('#serviceUrl').value=restore?c.url:url
 $('#protocol').value=restore?c.protocol:protocol
 $('#modelId').value=restore?c.model:model
 $('#vision').checked=restore?c.vision:vision
 $('#getKey').hidden=!href
 $('#getKey').href=href
 clearModelPicker()
 $('#connectionResult').textContent=''
 keyHint()
 syncProviderSave()
}
function clearModelPicker(){
 const list=$('#modelPicker')
 list.models=[]
 list.replaceChildren()
}
function showModelOptions(query=''){
 const list=$('#modelPicker'),input=$('#modelId')
 list.replaceChildren()
 for(const name of list.models){
  if(!name.toLowerCase().includes(query.trim().toLowerCase()))continue
  list.append(optionButton(name,input.value===name,()=>{
   input.value=name
   input.dispatchEvent(new Event('input'))
   list.replaceChildren()
   input.focus()
  }))
 }
 list.scrollTop=0
}
function readImageFile(file){
 return new Promise((resolve,reject)=>{
  if(!file||!file.type.startsWith('image/'))return reject(Error('请选择图片文件（PNG / JPG / WEBP）'))
  const fr=new FileReader()
  fr.onload=()=>resolve(fr.result)
  fr.onerror=()=>reject(Error('读取图片失败'))
  fr.readAsDataURL(file)
 })
}
let zoomState={scale:1,x:0,y:0,drag:false,sx:0,sy:0}
function openZoom(src){
 let dlg=$('#zoomModal')
 if(!dlg){
  dlg=document.createElement('dialog')
  dlg.id='zoomModal'
  dlg.innerHTML='<div class="zoomBar"><span id="zoomPct">100%</span><div class="row">'+
   button('缩小','zoomStep(-0.25)','zoom-out')+button('放大','zoomStep(0.25)','zoom-in')+
   button('还原','zoomReset()','maximize-2')+button('关闭',"$('#zoomModal').close()",'x')+
   '</div></div><div class="zoomStage" id="zoomStage"><img id="zoomImg" draggable="false"></div>'
  document.body.append(dlg)
  const stage=dlg.querySelector('#zoomStage'),img=dlg.querySelector('#zoomImg')
  dlg.addEventListener('click',e=>{if(e.target===dlg||e.target===stage)dlg.close()})
  stage.addEventListener('wheel',e=>{e.preventDefault();zoomStep(e.deltaY<0?0.2:-0.2)},{passive:false})
  img.addEventListener('dblclick',()=>{zoomState.scale=zoomState.scale>1.2?1:2.2;zoomState.x=0;zoomState.y=0;applyZoom()})
  stage.addEventListener('pointerdown',e=>{if(e.target!==img)return;zoomState.drag=true;zoomState.sx=e.clientX-zoomState.x;zoomState.sy=e.clientY-zoomState.y;img.setPointerCapture(e.pointerId)})
  stage.addEventListener('pointermove',e=>{if(!zoomState.drag)return;zoomState.x=e.clientX-zoomState.sx;zoomState.y=e.clientY-zoomState.sy;applyZoom()})
  stage.addEventListener('pointerup',()=>{zoomState.drag=false})
  stage.addEventListener('pointercancel',()=>{zoomState.drag=false})
  paint()
 }
 $('#zoomImg').src=src
 zoomReset()
 if(!dlg.open)dlg.showModal()
}
function applyZoom(){
 const img=$('#zoomImg')
 if(!img)return
 img.style.transform='translate('+zoomState.x+'px,'+zoomState.y+'px) scale('+zoomState.scale+')'
 img.style.cursor=zoomState.scale>1?'grab':'zoom-in'
 $('#zoomPct').textContent=Math.round(zoomState.scale*100)+'%'
}
function zoomStep(delta){
 zoomState.scale=Math.min(5,Math.max(0.5,Math.round((zoomState.scale+delta)*100)/100))
 if(zoomState.scale<=1){zoomState.x=0;zoomState.y=0}
 applyZoom()
}
function zoomReset(){zoomState.scale=1;zoomState.x=0;zoomState.y=0;applyZoom()}
function providerData(){
 return {provider:editingProvider,name:$('#providerName').value.trim(),key:$('#keyInput').value.trim(),
  url:$('#serviceUrl').value.trim(),model:$('#modelId').value.trim(),protocol:$('#protocol').value,
  vision:$('#vision').checked,remember:$('#remember').checked,
  timeouts:{connect_timeout:$('#connectTimeout').valueAsNumber,read_timeout:$('#readTimeout').valueAsNumber}}
}
function onlyTimeouts(data){
 const p=editorConfig
 return p&&!data.key&&['name','url','model','protocol','vision','remember'].every(k=>data[k]===p[k])&&
  Object.keys(data.timeouts).some(k=>data.timeouts[k]!==p[k])
}
function syncProviderSave(){
 $('#providerSave').textContent=onlyTimeouts(providerData())?'保存超时设置':'验证并保存'
}
providerDialog.addEventListener('cancel',e=>{if(providerBusy)e.preventDefault()})
async function connectAI(action){
 const panel=$('.providerEditor'),el=$('#connectionResult')
 if(providerBusy||panel.inert)return
 const data=providerData(),local=action==='save'&&onlyTimeouts(data)
 const invalid=panel.querySelector('.timeoutFields input:invalid')
 el.className='red'
 if(invalid){
  el.textContent='请输入 '+invalid.min+'–'+invalid.max+' 之间的整数秒。'
  invalid.focus()
  return
 }
 if(!local&&!providers.some(p=>p[1]&&p[1]===data.url)){
  let u
  try{u=new URL(data.url)}catch{return el.textContent='请输入正确的 HTTPS 接口地址'}
  const localHttp=u.protocol==='http:'&&['127.0.0.1','localhost'].includes(u.hostname)
  if(u.protocol!=='https:'&&!localHttp)return el.textContent='只能使用 HTTPS 接口（本机可用 http://127.0.0.1）'
  if(data.key&&!await askUser('即将把 API Key 发送至 '+u.host+'。请确认该域名属于你信任的服务商。','继续','确认服务商'))return
 }
 const saving=action==='save',close=providerDialog.querySelector('.title button')
 if(saving)providerBusy=close.disabled=true
 panel.inert=true
 el.className='blue'
 el.textContent=local?'正在保存超时设置…':action==='models'?'正在获取可用模型…':'正在验证接口和模型…'
 try{
  const reply=local?await api('ai-timeouts',{provider:data.provider,...data.timeouts}):await api('connection',{action,...data})
  if(saving){
   providerDialog.close()
   updateProviders(reply,local?'超时设置已保存':data.provider?'供应商已保存':'已连接并保存',!data.provider)
   if(data.provider==='new'&&$('.providerList'))$('.providerList').scrollTop=$('.providerList').scrollHeight
   return
  }
  if(!el.isConnected||!providerDialog.open)return
  el.className='green'
  if(action==='models'){
   const list=$('#modelPicker')
   list.models=reply.models
   showModelOptions()
   el.textContent='已获取 '+list.models.length+' 个模型，可搜索或手动填写模型 ID。'
   list.scrollIntoView({block:'nearest'})
  }else el.textContent='测试成功 · '+reply.latency+' ms。尚未保存。'
 }catch(error){el.className='red';el.textContent=error.message}
 finally{
  panel.inert=false
  if(saving)providerBusy=close.disabled=false
 }
}

