// Subjects belong to files within a bank. A question may override its file.
const subjectNames=()=>[...new Set([...S.files.map(f=>f.subject),...S.questions.map(q=>q.subject)])].filter(Boolean)
const regularBanks=()=>S.banks.filter(b=>!b.subject_library)
function subjectCardList(compact=false){
 const b=S.subjectLibrary
 if(!b)return ''
 const groups=new Map()
 for(const q of pool(b)){
  if(!groups.has(q.subject))groups.set(q.subject,[])
  groups.get(q.subject).push(q)
 }
 if(!groups.size)return ''
 const entries=[...groups].sort(([a],[b])=>Number(a==='未分类')-Number(b==='未分类')||a.localeCompare(b,'zh-CN'))
 const cards=(compact?entries.slice(0,4):entries).map(([name,rows],i)=>{
  const done=rows.filter(q=>q.attempts).length
  return '<div class="subjectUnit"><button class="subjectPractice" data-subject="'+esc(name)+'" onclick="practiceSubject(this)">'+
   badge(courseIcon(name),name==='未分类'?'orange':['blue','green','violet','orange'][i%4])+
   '<div class="grow"><b>'+esc(name)+'</b>'+tiny(rows.length+' 题 · 已做 '+done+' 题')+'</div>'+icon('play',16)+'</button>'+
   '<div class="row between">'+tiny('已完成 '+pct(done,rows.length))+
   '<button class="link" data-subject="'+esc(name)+'" onclick="viewSubject(this)">查看题目'+icon('chevron-right',14)+'</button></div>'+progress(done,rows.length)+'</div>'
 }).join('')
 const grid='<div class="subjectGrid">'+cards+'</div>'
 if(compact)return grid
 return card('我的学科 · '+groups.size,grid,link('管理学科',"go('bank/"+b+"')",'settings-2'))
}
function viewSubject(btn){
 goFiltered('bank/'+S.subjectLibrary,{subject:btn.dataset.subject})
}
async function practiceSubject(btn){
 if(btn.disabled)return
 const b=S.subjectLibrary,subject=btn.dataset.subject
 btn.disabled=true
 try{
  const {r}=await api('new',{b,subject,mode:'顺序全量',resume_subject:true})
  go('practice/'+r)
 }finally{btn.disabled=false}
}
const courseList=()=>'<datalist id="courseList">'+opts(subjectNames())+'</datalist>'
function courseIcon(s){
 if(/虚拟化|云计算|操作系统/.test(s))return 'server'
 if(/体系结构|架构|网络/.test(s))return 'network'
 if(/软件工程|编程|程序/.test(s))return 'code-xml'
 return s=='未分类'?'folder-question':'book-open'
}
function bankSubjects(qs){
 const labels=unique(qs,'subject')
 return labels.length?'<div class="subjectTags">'+labels.map(t=>tag(t+' '+qs.filter(q=>q.subject===t).length,t==='未分类'?'orange':'blue')).join('')+'</div>':''
}
function courseCards(qs){
 const labels=unique(qs,'subject')
 if(!labels.length)return ''
 return '<section class="coursePanel"><div class="title between"><h2>按学科学习</h2>'+tiny(labels.length+' 门学科 · 单击筛选，双击直接做题')+'</div><div class="courses">'+
 ['',...labels].map((s,i)=>{
  const rows=s?qs.filter(q=>q.subject===s):qs
  const active=s===(filter.subject||'')
  return '<button class="courseCard '+(active?'chosen':'')+'" title="单击筛选，双击直接开始做题" aria-pressed="'+active+'" onclick="selectCourse('+i+')" ondblclick="openCourse('+i+')">'+
   badge(i?courseIcon(s):'layers',s=='未分类'?'orange':['blue','green','violet','blue'][i%4])+
   '<div class="grow"><b>'+esc(s||'全部学科')+'</b>'+tiny(rows.length+' 题 · 已做 '+rows.filter(q=>q.attempts).length)+'</div>'+(active?icon('check-circle-2',17):'')+'</button>'
 }).join('')+'</div></section>'
}
let lastCourseClick={b:0,i:-1,at:0},openingCourse=false
function selectCourse(i){
 const now=Date.now()
 if(lastCourseClick.b===bid&&lastCourseClick.i===i&&now-lastCourseClick.at<450){
  lastCourseClick={b:0,i:-1,at:0}
  return openCourse(i)
 }
 lastCourseClick={b:bid,i,at:now}
 const name=['',...unique(pool(bid),'subject')][i]
 filter={subject:name}
 pageNo=0
 bankPage()
 paint()
}
async function openCourse(i){
 if(openingCourse)return
 const labels=unique(pool(bid),'subject')
 const name=['',...labels][i]
 const subject=name||(labels.length===1?labels[0]:'*')
 if(!subject)return
 openingCourse=true
 try{
  const ongoing=S.runs.find(r=>r.b==bid&&!r.done&&!r.deadline&&r.mode!==memoryMode&&(subject==='*'?r.subject==='*'||labels.length===1:r.subject===subject))
  if(ongoing)return go('practice/'+ongoing.id)
  const r=await api('new',{b:bid,subject,mode:'顺序全量'})
  go('practice/'+r.r)
 }finally{openingCourse=false}
}
function editSubject(fid,id=0){
 const f=file(fid),q=question(id)
 const current=q?.subject||f.subject
 const desc=id?'仅修改这道题的学科，已开始的练习保持原题单。':'修改后，本文件中未单独指定学科的题目会一起移动，作答记录保留。'
 pop(id?'调整题目学科':'调整文件学科','<p class="excerpt">'+esc(q?.body||f.name)+'</p>'+
  field('学科名称','<input id="courseName" maxlength="48" list="courseList" placeholder="输入或选择学科" value="'+esc(current)+'">')+courseList()+
  tiny(desc)+'<div class="actions">'+button(id?'跟随文件':'重新识别','saveSubject('+fid+','+id+',true)')+primary('保存','saveSubject('+fid+','+id+',false)','check')+'</div>')
 $('#courseName').select()
}
async function saveSubject(f,q,reset){
 const name=$('#courseName').value.trim()
 if(!name&&!reset)return say('请输入学科名称')
 const reply=await api('subject',{f,q,name:reset?'':name})
 modal.close()
 filter={};pageNo=0
 await render(true)
 say('已调整为「'+reply.subject+'」')
}
async function previewSubjects(rows,remove){
 const files=rows.map(row=>row.file),area=$('#chosen')
 if(!files.length){area.innerHTML='';return}
 const old=$('#newName')
 if(!old.value||old.value===old.dataset.auto){
  const folder=rows[0].path.split('/')[0]
  const sameFolder=rows.every(row=>row.path.startsWith(folder+'/'))
  old.value=sameFolder?folder:files.length>1?'综合复习 · '+new Date().toLocaleDateString('zh-CN'):files[0].name.replace(/\.[^.]+$/,'')
  old.dataset.auto=old.value
 }
 area.innerHTML='<div class="row between"><b>按文件分学科</b>'+tiny(files.length+' 份资料')+'</div>'+tiny('模板按每题填写的学科分类。这里手动指定学科会覆盖整份文件。')+
 '<div class="fileCourses">'+files.map((f,i)=>{
  const dup=S.files.find(x=>x.name===f.name)
  const path=rows[i].path
  return '<div class="courseFile"><span title="'+esc(path)+'">'+icon('file-text',16)+'<span>'+esc(f.name)+
   (path!==f.name?tiny(esc(path.slice(0,path.lastIndexOf('/')))):'')+
   (dup?' '+tag('同名 · '+(bank(dup.b)?.name||'题库'),'orange'):'')+'</span></span>'+
   '<input aria-label="第 '+(i+1)+' 份文件的学科" class="courseInput" list="courseList" maxlength="48" placeholder="自动识别">'+
   '<button class="removeUpload plain" aria-label="移除 '+esc(path)+'" title="从本次导入移除">'+icon('x',16)+'</button></div>'
 }).join('')+'</div>'+courseList()
 paint()
 const fields=$$('.courseInput')
 fields.forEach((el,i)=>{
  if(rows[i].subject!==undefined){el.value=rows[i].subject;el.dataset.changed='1'}
  el.oninput=()=>{el.dataset.changed='1';rows[i].subject=el.value}
 })
 area.querySelectorAll('.removeUpload').forEach((btn,i)=>btn.onclick=()=>remove(i))
 const r=await api('subject-preview',{b:Number($('#target').value),destination:uploadDestination(),names:files.map(f=>f.name)})
 fields.forEach((el,i)=>{
  if(!el.isConnected||el.dataset.changed)return
  el.placeholder=r.labels[i]=='未分类'?'待识别，可填写':'自动 · '+r.labels[i]
  el.title=el.placeholder
  if(r.labels[i]!='未分类')el.value=r.labels[i]
  el.dataset.suggested=el.value
 })
}
function scopedQuestions(qs,subject){return !subject||subject==='*'?qs:qs.filter(q=>q.subject===subject)}
function setupSubjects(requested,initial){
 const labels=unique(pool(Number($('#bank').value)),'subject')
 const found=labels.includes(requested)||requested==='*'
 const value=labels.length===1?labels[0]:found?requested:''
 $('#subjectSetup').innerHTML=field('选择学科','<select id="runSubject" onchange="rangeFields()">'+
   (labels.length!=1?'<option value="">请选择一门学科</option>':'')+
   labels.map(s=>'<option value="'+esc(s)+'" '+(value==s?'selected':'')+'>'+esc(s)+' · '+pool(Number($('#bank').value)).filter(q=>q.subject==s).length+' 题</option>').join('')+
   (labels.length>1?'<option value="*" '+(value=='*'?'selected':'')+'>全部学科（混合练习）</option>':'')+'</select>')
 rangeFields(false,initial)
}
