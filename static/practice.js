const memoryMode='背题模式'
const modes=['顺序全量',memoryMode,'随机全量','错题优先全量','按条件练习','未做题目','错题重做','历史错题','收藏题目','不熟悉','重点复习','易错题','智能复习','模拟考试']
let current,saving=Promise.resolve(),busy=false,autoSave
function setup(id=0,mode=modes[0],subject=filter.subject){
 if(!S.banks.length)return upload()
 if(!id&&subject)id=pool().find(q=>q.subject===subject)?.b
 pop('开始练习',field('选择题库',names('bank',S.banks,id,'','setupSubjects()'))+'<div id="subjectSetup"></div>'+field('练习模式',sel('mode',modes,mode,'','rangeFields(true)'))+'<div id="ranges"></div><div class="rangeFooter"><div id="rangeInfo" aria-live="polite"></div><div id="startAction"></div></div>')
 setupSubjects(subject)
}
function rangeFields(keep=false){
 const old=(id,value)=>keep&&$('#'+id)?$('#'+id).value:value
 const shuffleOptions=$('#shuffleOptions')?.checked
 const random=keep?$('#random')?.checked:undefined
 const b=Number($('#bank').value),subject=$('#runSubject').value,qs=scopedQuestions(pool(b),subject),mode=$('#mode').value,exam=mode=='模拟考试'
 $('#modal h2').textContent=mode===memoryMode?memoryMode:'开始练习'
 for(const option of $('#runSubject').options){
  if(!option.value||option.value==='*')continue
  const rows=scopedQuestions(pool(b),option.value)
  option.textContent=option.value+' · '+(mode===memoryMode?'可背 '+rows.filter(q=>q.has_original).length+' / ':'')+rows.length+' 题'
 }
 if(!subject){
  $('#rangeInfo').textContent=''
  $('#startAction').textContent=''
  previewId++
  $('#ranges').innerHTML=tiny(qs.length?(mode===memoryMode?'选择学科后，逐题显示资料里的标准答案和解析。':'选择学科后可设置本轮题目范围。'):'题库暂无题目')
  return
 }
 $('#ranges').innerHTML=(mode.includes('全量')?'<p>本轮将包含「'+esc(subject==='*'?'全部学科':subject)+'」全部 '+qs.length+' 道题，新导入的题目在下一轮加入。</p>':
 field('题型',sel('ty',unique(qs,'type'),old('ty',filter.type),'全部题型','previewRun()'))+field('章节',sel('ch',unique(qs,'chapter'),old('ch',filter.chapter),'全部章节','previewRun()'))+field('知识点',sel('tp',unique(qs,'topic'),old('tp',filter.topic),'全部知识点','previewRun()'))+
 (exam?'<div class="row">'+field('题量（留空为全部）',inp('amount','','number'))+field('时长（分钟）',inp('minutes',60,'number'))+'</div>':'')+
 '<label class="row"><input type="checkbox" id="random" '+((random??exam)?'checked':'')+'>随机排序</label>')+
 '<label class="row"><input type="checkbox" id="shuffleOptions" '+(shuffleOptions?'checked':'')+'>打乱选项（单选、多选，每次返回重新排列）</label>'+
 (S.files.some(f=>f.b==b&&!f.checked&&(subject=='*'||f.subject==subject||qs.some(q=>q.file===f.id)))?'<p class="warn">当前题库还有未核对的资料。请先核对原文，以免漏题或题干中含有答案。</p>':'')
 previewRun()
}
let previewId=0
function runOptions(){
 const val=k=>$('#'+k)?.value
 return {b:Number(val('bank')),subject:val('runSubject'),mode:val('mode'),type:val('ty'),chapter:val('ch'),topic:val('tp'),random:$('#random')?.checked,shuffle_options:$('#shuffleOptions')?.checked,count:val('amount'),minutes:val('minutes')}
}
function clearPracticeFilters(){
 for(const id of ['ty','ch','tp'])if($('#'+id))$('#'+id).value=''
 previewRun()
}
async function previewRun(){
 const seq=++previewId,options=runOptions(),info=$('#rangeInfo'),action=$('#startAction')
 $('#modalMsg')?.remove()
 info.textContent='正在统计题目…'
 action.replaceChildren()
 try{
  const {total,available,attempted}=await api('range-preview',options)
  if(!info.isConnected||seq!==previewId)return
  const smart=options.mode==='智能复习'
  info.innerHTML='<b>'+(smart&&total?'共 '+total+' 题 · 待复习 '+available+' 题':'可练 '+available+' / '+total+' 题')+'</b>'
  if(options.mode===memoryMode&&total){
   info.innerHTML='<b>可背 '+available+' / '+total+' 题</b>'+tiny('打开题目即显示原文答案，不计分。'+(total>available?'另有 '+(total-available)+' 道题没有已确认的原文答案，已跳过。':''))
   if(available)action.innerHTML=primary('开始背题','startRun()','book-open')
   else{
    info.innerHTML+=tiny('请调整筛选或到导入报告核对答案。')
    action.innerHTML=options.type||options.chapter||options.topic?button('清除筛选','clearPracticeFilters()','rotate-ccw'):button('查看题库',"go('bank/"+options.b+"')",'library')
   }
  }else if(available){
   if(options.mode==='重点复习'||options.mode==='易错题')info.innerHTML+=tiny(options.mode==='重点复习'?'包含易错题和手动标记不会的题。':'累计答错 2 次加入，连续答对 3 次或标记已掌握后移出。')
   if(smart)info.innerHTML+=tiny('优先练习易错题，也包含标记不会和已到复习时间的题。')
   action.innerHTML=primary('开始','startRun()','play')
  }else if(total&&['重点复习','易错题'].includes(options.mode)){
   info.innerHTML+=tiny('当前范围暂无'+options.mode+'，可切换学科或练习模式。')
  }else if(total){
   const why=smart?(attempted?'暂时没有到期或标记不会的题。':'这些题都还没做过，也未标记不会。'):'当前范围暂无符合「'+esc(options.mode)+'」条件的题目。'
   info.innerHTML+=tiny(why+'可改用按条件练习。')
   const title=options.chapter||options.topic?'练当前范围':'练全部'+esc(options.type||'题目')
   action.innerHTML=primary(title+' · '+total+' 题','startRun(true)','play')
  }else{
   info.innerHTML+=tiny('当前题型、章节和知识点没有交集，请调整筛选。')
   action.innerHTML=button('清除筛选','clearPracticeFilters()','rotate-ccw')
  }
  paint()
 }catch(e){
  if(!info.isConnected||seq!==previewId)return
  info.textContent=e.message
  action.innerHTML=button('重新统计','previewRun()')
 }
}
async function startRun(all=false){
 const options=runOptions()
 if(!options.subject)return say('请先选择学科')
 if(all)options.mode='按条件练习'
 const btn=$('#startAction button')
 btn.disabled=true
 try{
  const r=await api('new',options)
  go('practice/'+r.r)
 }finally{btn.disabled=false}
}
async function practice(r){
 const n=targetN;targetN=undefined
 await saving
 if(route!='practice')return
 const data=await api('session',{r,n})
 if(route=='practice'&&bid==r)draw(data)
}
function readValue(){
 const board=$('#board')
 if(board)return board.pendingDrawing||(board.dataset.used?board.toDataURL():null)
 if($('#long'))return $('#long').value
 if($('.blank'))return $$('.blank').map(el=>el.value)
 return $$('input[name="pick"]:checked').map(el=>el.value).sort().join('')
}
function cache(){
 if(!current||current.run.mode===memoryMode||current.run.done||current.result||busy||!$('#work'))return
 const value=readValue(),snapshot=current,{id:r,pos:n}=current.run,q=current.q.id
 saving=saving.catch(()=>{}).then(()=>api('session',{r,n,q,op:'draft',value})).then(()=>{snapshot.value=value}).catch(e=>{say('草稿未保存 · '+e.message);throw e})
}
async function move(op,n,{type,focus=true}={}){
 if(busy||!current)return
 if(current.run.done&&['submit','hide','reveal','end-practice'].includes(op))return
 const memory=current.run.mode===memoryMode
 if(memory&&!['read','end-practice','memory-type'].includes(op))return
 if(op==='end-practice'&&!confirm(memory?'结束本轮背题？已看进度会保留在学习记录中。':'结束本轮练习？未提交的答案会保留为草稿，不计分。可从学习记录中继续。'))return
 clearTimeout(autoSave)
 const r=current.run.id,here=current.run.pos
 const missed=op==='reset-item'?current.result?.checks?.findIndex(ok=>!ok):-1
 const value=memory||op==='reset-item'?undefined:readValue()
 if(op=='finish'&&!confirm('确认交卷？提交后将无法继续修改。'))return
 stopDictation()
 if(!current.result&&op!='submit'&&op!='end-practice')cache()
 busy=true
 $('#work').inert=true
 const wait=setTimeout(()=>{if($('#wait'))$('#wait').textContent='正在批改，请稍候…'},500)
 try{
  await saving
  const data=await api('session',{r,n:n??here,q:current.q.id,op,value,type})
  if(data.run.done&&activeRunId===r)activeRunId=0
  if(memory&&op==='end-practice'&&route==='practice'&&bid==r)return leave()
  if(route=='practice'&&bid==r){
   draw(data)
   if(n!=null||op==='memory-type'||op==='end-practice'||op==='resume-practice')window.scrollTo(0,0)
   if(focus&&!memory&&(op==='reset-item'||op==='read'&&n!=null))focusAnswer(missed)
   if(op==='submit')$('.verdict')?.scrollIntoView({block:'nearest'})
  }
 }finally{
  busy=false;clearTimeout(wait)
  if($('#work'))$('#work').inert=false
  if($('#wait'))$('#wait').textContent=''
 }
}
function focusAnswer(missed=-1){
 const answers=$('#answers')
 if(!answers||answers.disabled||$('dialog[open]'))return
 const blanks=[...answers.querySelectorAll('.blank')]
 const target=blanks.find(el=>!el.value.trim())||blanks[missed]||blanks[0]||answers.querySelector('textarea')||
  answers.querySelector('input[name=pick]:checked')||answers.querySelector('input[name=pick]')
 if(!target)return
 target.focus({preventScroll:true})
 if(target.type==='text'||target.tagName==='TEXTAREA')target.setSelectionRange(target.value.length,target.value.length)
 const box=target.getBoundingClientRect()
 const top=$('.actionSlot[data-slot="0"]:not(:empty)')||$('.questionNav')
 if(box.bottom>innerHeight||box.top<(top?.getBoundingClientRect().bottom||0))target.scrollIntoView({block:'nearest'})
}
function questionNav(n,total,lastAction){
 const prev=n?button('上一题',"move('read',"+(n-1)+')','arrow-left'):
  '<button disabled>'+icon('arrow-left')+'上一题</button>'
 const next=n+1<total?primary('下一题',"move('read',"+(n+1)+')','arrow-right'):lastAction
 return '<div class="questionNav" role="group" aria-label="切换题目">'+prev+
  '<span aria-live="polite">第 <b>'+(n+1)+'</b> / '+total+' 题</span>'+next+'</div>'
}
function inputArea(q,v,locked,exam){
 const ty=S.types.indexOf(q.type)
 if(ty<=2&&(ty==2||q.options.length)){
  const choices=ty==2?[['正确','正确'],['错误','错误']]:q.display_options||q.options
  const keys=ty===2?'1 / T 正确，2 / F 错误':'按 '+esc(q.options.map(o=>o[0]).join(' / '))+' 或 1–'+choices.length+(ty===1?' 多选，再按取消':' 选答')
  const hint=locked?'':'<div class="pickHint">'+keys+' · '+(exam?'双击或 Enter 保存本题，单独交卷':ty===1?'双击最后一项或按 Enter 提交':'双击选项或按 Enter 提交')+'</div>'
  return hint+choices.map(([a,t],i)=>'<label class="option"><input name="pick" data-letter="'+(q.display_options?q.options[i][0]:a)+'" type="'+(ty==1?'checkbox':'radio')+'" value="'+a+'" '+(String(v).includes(a)?'checked':'')+'><span>'+esc(t)+'</span></label>').join('')
 }
 if(ty==3)return Array.from({length:q.blanks},(_,i)=>'<input class="blank" value="'+esc(v?.[i])+'" placeholder="第 '+(i+1)+' 空">').join('')
 if(ty==9)return board(locked)
 return (ty===5&&!locked?voiceToolbar():'')+'<textarea spellcheck="false" id="long" class="'+(ty==10?'code':'')+'" rows="'+(ty>=6?12:6)+'" placeholder="'+(ty==10?'在这里输入代码，按 Tab 缩进':'请填写你的答案')+'"></textarea>'
}
function confirmPick(){
 if(!current.run.deadline)return move('submit')
 // Exams save this answer but never trigger early grading or hand-in.
 if(current.run.pos+1<current.nav.length)return move('read',current.run.pos+1)
 clearTimeout(autoSave)
 cache()
 const snapshot=current
 saving.then(()=>{if(current===snapshot)say('本题已保存，检查后请点击交卷')},()=>{})
}
function doubleClickPick(e){
 const pick=e.target.closest('.option')?.querySelector('input[name=pick]')
 if(!pick||pick.matches(':disabled')||e.button!==0||busy||current.result||current.run.done)return
 // Both native clicks have already run. Include this checkbox even if it
 // started unchecked, preserving all other selections and original keys.
 pick.checked=true
 changed()
 confirmPick()
}
function practiceKeys(run,q,result){
 const keys=['← / → / ↑ / ↓ 切题']
 if(!run.done){
  if(result)keys.unshift('Enter 下一题')
  else{
   const ty=S.types.indexOf(q.type)
   if(ty===2||(ty<2&&q.options.length))keys.unshift('Shift + ↑ / ↓ 定位选项','空格选择')
   else if(ty===3)keys.unshift(run.deadline?'Enter 下一空 / 下一题':'Enter 下一空 / 提交')
   else if(!run.deadline&&ty!==9)keys.unshift('Ctrl + Enter 提交')
   if(!run.deadline)keys.push('V 查看/隐藏答案')
  }
 }
 return tiny('快捷键：'+keys.join(' · '))
}
function optionSwitch(run,q){
 if(run.done||run.deadline||!S.types.slice(0,2).includes(q.type))return ''
 return '<label class="row optionSwitch"><input id="runShuffleOptions" type="checkbox" '+(run.shuffle_options?'checked':'')+' onchange="reorderRun(\'options\',this.checked)">打乱选项 · 返回时重排</label>'
}
function choiceOrderHint(run,q){
 if(!run.shuffle_options||!S.types.slice(0,2).includes(q.type))return ''
 return tag(q.display_options?'返回时重排选项':'本题保留原序',q.display_options?'blue':'')
}
function answerText(text,cls=''){
 if(!text)return ''
 return '<div class="answerText"><pre class="'+cls+'"><span>'+esc(text)+'</span></pre>'+
  '<button type="button" class="copyAnswer" aria-label="复制答案" title="复制答案" onclick="copyAnswerText(this)">'+icon('copy',17)+icon('check',17)+'</button></div>'
}
async function copyAnswerText(btn){
 const pre=btn.previousElementSibling
 try{
  await navigator.clipboard.writeText(pre.textContent)
 }catch{
  // Some embedded browsers disable the asynchronous clipboard API.
  if(!btn.isConnected)return
  const selection=window.getSelection()
  selection.selectAllChildren(pre)
  let copied=false
  try{copied=document.execCommand('copy')}catch{}
  if(!copied)return say('已选中答案，请按 Ctrl+C 复制')
  selection.removeAllRanges()
 }
 if(!btn.isConnected)return
 btn.classList.add('copied')
 btn.title='已复制'
 say('答案已复制')
 clearTimeout(btn.copyTimer)
 btn.copyTimer=setTimeout(()=>{btn.classList.remove('copied');btn.title='复制答案'},1600)
}
function displayedAnswer(ref){
 const q=current.q
 if(!q.display_options||!ref?.letters||ref.status!=='已确认')return ''
 const keys=q.display_options.flatMap(([original],i)=>ref.letters.includes(original)?[q.options[i][0]]:[])
 if(keys.length!==ref.letters.length)return ''
 return answerText(keys.join('、'),'roundAnswer')+tiny('原题答案为 '+esc(ref.answer)+'。解析和修改答案使用原题字母。')
}
function feedback(ref,result){
 let points=''
 if(result?.points)for(const [k,v] of Object.entries(result.points))points+='<p>'+esc(k)+' · '+esc(Array.isArray(v)?v.join('、'):v)+'</p>'
 const src=ref.source,kp=ref.knowledge_source||current.q.knowledge_source
 const v=result&&verdict(result.score)
 const note=result?.score==null?(result?.note===ref.status?'':result?.note):result.points?'AI 辅助核对，请对照原文复核。':''
 const closeBtn=!result&&!current.run.done&&!current.run.deadline?button('收起',"move('hide')",'x','plain'):''
 const headRow=title=>closeBtn?'<div class="row between"><h3>'+title+'</h3>'+closeBtn+'</div>':'<h3>'+title+'</h3>'
 const roundAnswer=displayedAnswer(ref)
 const answerBlock=roundAnswer?headRow('正确答案（按当前顺序）')+roundAnswer+(ref.image?'<img class="original" src="'+ref.image+'">':''):(ref.answer||ref.image)?
  headRow(src?(ref.generated?'标准答案（知识点出题）':src.method=='自定义修改'?'自定义标准答案':'原文标准答案'):esc(ref.status))+answerText(ref.answer)+(ref.image?'<img class="original" title="点击放大查看" src="'+ref.image+'">':''):
  headRow(link(esc(ref.status),'edit('+current.q.id+')','file-search'))+(ref.suggestions||[]).map(a=>'<pre>候选答案 · '+esc(a)+'</pre>').join('')+'<p>'+(ref.status=='答案待确认'?'已提取 '+(ref.candidates_count||1)+' 条候选答案，尚未在导入报告中确认。':'暂未匹配到本题答案，可对照原件补录答案或上传答案图片。')+' '+link('修改答案','openAnswerEditor()','pencil')+' '+link('导入报告',"go('report/"+current.q.file+"')",'file-search')+'</p>'
 const kpBlock=(ref.generated||current.q.generated||kp)?
  '<div class="kpSource"><h3>题目来源知识点</h3>'+(current.q.topic?'<p class="kpTitle">知识点：'+esc(current.q.topic)+'</p>':'')+(kp?'<pre>'+esc(kp)+'</pre>':'')+'</div>':''
 return '<div class="feedback '+(v?.style||'')+'">'+
 (result?'<div class="verdict" role="status"><span aria-hidden="true">'+icon(v.symbol,22)+'</span><h3>'+v.title+'</h3></div>'+
 (note?tiny(esc(note)):'')+(result.checks?.map((ok,i)=>tag('第 '+(i+1)+' 空 '+(ok?'✓':'×'),ok?'green':'red')).join('')||'')+points:'')+
 (result&&(result.cause||result.score!=null&&result.score<100)&&!current.run.deadline?
  '<div class="row wrap space">'+tiny('本次错因')+['自己做错','识别有误','标准答案有误'].map((s,i)=>button(s,'setCause('+i+')','',result.cause===s?'selected':'')).join('')+(result.cause&&result.cause!=='自己做错'?tiny('已从错题统计中排除本次作答'):'')+'</div>':'')+
 answerBlock+
 (ref.analysis?'<h3>解析</h3><pre>'+esc(ref.analysis)+'</pre>':'')+
 kpBlock+
 (src?link(esc(file(src.file).name)+' · 第 '+src.page+' 页 · '+esc(src.method),'viewAnswerSource()','file-search'):'')+'</div>'
}
function viewAnswerSource(){const a=current.ref.source;source(a.file,a.page,current.ref.knowledge_source||a.original_answer||a.answer)}
function viewStem(){
 const q=current.q
 if(!current.ref)return pop('题目原文','<pre>'+esc(q.body)+'</pre>'+(q.image?'<img class="original" src="'+q.image+'">':'')+tiny(q.generated?'本题由原文知识点自动出题，来源知识点为「'+(q.topic||q.chapter||'当前页')+'」。主动查看答案或提交后可查看完整知识点原文。':'整页可能包含答案。主动查看答案或提交后可打开原件。'))
 source(q.file,q.page,q.knowledge_source||q.body)
}
function examReport(nav){
 const graded=nav.filter(i=>i.score!=null),wrong=graded.filter(i=>i.score<100),sum=rows=>rows.reduce((a,x)=>a+x.score,0)
 const total=graded.length?Math.round(sum(graded)/graded.length)+' / 100':'暂无可评分题目'
 return card('考试报告','<h2>'+total+'</h2><p>正确率 '+pct(graded.length-wrong.length,graded.length)+'　计分 '+graded.length+' 题　未评分 '+(nav.length-graded.length)+' 题</p>'+
 unique(nav,'type').map(t=>{const items=graded.filter(i=>i.type==t);return tag(t+' '+(items.length?Math.round(sum(items)/items.length)+' 分':'未评分'))}).join('')+
 '<p>薄弱知识点 / 章节 · '+esc(unique(wrong,'topic').join('、')||'暂无')+'</p><div class="row wrap">错题 '+(wrong.map(i=>link('第 '+(i.n+1)+' 题',"move('read',"+i.n+')')).join('')||'无')+'</div>'+tiny('各题等权，未评分题不计入总分。点击题号查看作答和原文答案。'))
}
function practiceReport(nav){
 const submitted=nav.filter(i=>i.answered),graded=submitted.filter(i=>i.score!=null)
 const wrong=graded.filter(i=>i.score<100),correct=graded.length-wrong.length,left=nav.length-submitted.length
 return card('本轮练习报告',
  '<div class="row wrap">'+tag('已提交 '+submitted.length+' / '+nav.length,'blue')+tag('正确 '+correct,'green')+
  tag('未完全正确 '+wrong.length,wrong.length?'red':'')+tag('待核对 '+(submitted.length-graded.length))+tag('未提交 '+left)+'</div>'+
  '<p>正确率 '+pct(correct,graded.length)+'　'+tiny('仅统计已判定的题目，部分正确计入未完全正确。')+'</p>'+
  (wrong.length?'<div class="row wrap">回看错题 '+wrong.map(i=>link('第 '+(i.n+1)+' 题',"move('read',"+i.n+')')).join('')+'</div>':'')+
  (left?tiny('未提交的答案已保留，可在学习记录中继续本轮。'):''),
  left?primary('继续本轮',"move('resume-practice')",'play'):'')
}
function typeSwitchBar(run,live){
 const memory=run.mode===memoryMode
 if(live||collectionFor(run))return ''
 const counts=memory?{...run.memory_counts}:{}
 if(!memory||run.legacy_memory)for(const q of scopedQuestions(pool(run.b),run.subject)){
  if(memory&&(!q.has_original||q.type===current.q.type))continue
  counts[q.type]=(counts[q.type]||0)+1
 }
 const avail=S.types.filter(t=>counts[t])
 if(avail.length<2)return ''
 const active=memory?(run.legacy_memory?current.q.type:run.memory_type):run.mode.startsWith('专项 · ')?run.mode.slice(5):''
 const label=run.subject&&run.subject!='*'?run.subject:'全部学科'
 const total=Object.values(counts).reduce((a,b)=>a+b,0)
 return '<div class="typeBar" role="group" aria-label="切换题型"><span class="typeBarLabel">'+esc(label)+' · 切换题型</span>'+
  ['',...avail].map(t=>'<button class="typePill '+(active===t?'selected':'')+'" aria-pressed="'+(active===t)+'" value="'+esc(t)+'" onclick="switchPracticeType(this.value)">'+esc(t||'全部题型')+' <b>'+(t?counts[t]:total)+'</b></button>').join('')+'</div>'
}
async function switchPracticeType(ty){
 if(busy||!current)return
 const run=current.run
 if(run.mode===memoryMode){
  if(ty!==(run.legacy_memory?current.q.type:run.memory_type))await move('memory-type',undefined,{type:ty})
  return
 }
 const active=run.mode.startsWith('专项 · ')?run.mode.slice(5):''
 if(ty===active)return
 clearTimeout(autoSave)
 if(!current.result)cache()
 await saving
 const subject=run.subject||(unique(pool(run.b),'subject').length===1?unique(pool(run.b),'subject')[0]:'*')
 await openTypedRun(run.b,subject,ty)
}
async function openTypedRun(b,subject,ty){
 const labels=unique(pool(b),'subject')
 const resolved=subject||(labels.length===1?labels[0]:'*')
 if(!resolved)return say('请先选择一门学科')
 if(ty){
  const mode='专项 · '+ty
  const ongoing=S.runs.find(r=>r.b==b&&!r.done&&!r.deadline&&r.mode===mode&&(resolved==='*'?r.subject==='*'||labels.length===1:r.subject===resolved))
  if(ongoing)return go('practice/'+ongoing.id)
  const r=await api('new',{b,subject:resolved,mode,type:ty})
  return go('practice/'+r.r)
 }
 const ongoing=S.runs.find(r=>r.b==b&&!r.done&&!r.deadline&&r.mode!==memoryMode&&!r.mode.startsWith('专项 · ')&&r.mode!='单题练习'&&(resolved==='*'?r.subject==='*'||labels.length===1:r.subject===resolved))
 if(ongoing)return go('practice/'+ongoing.id)
 const r=await api('new',{b,subject:resolved,mode:'顺序全量'})
 go('practice/'+r.r)
}
async function reorderRun(order,enabled){
 if(busy||!current)return
 const run=current.run
 clearTimeout(autoSave)
 if(!current.result)cache()
 busy=true
 $('#work').inert=true
 try{
  await saving
  const data=await api('session',{r:run.id,n:run.pos,op:order==='options'?'shuffle-options':'reorder',order,enabled})
  if(route=='practice'&&bid==run.id){
   draw(data)
   const names={shuffle:'已打乱剩余题目顺序',sequence:'已恢复题目顺序',wrong:'已按错题优先重排',unanswered:'已将未做题排到前面'}
   say(order==='options'?(data.run.shuffle_options?'每次返回此题都会重新打乱可移动的选项':'已恢复原题选项顺序'):names[order]||'已重新排序')
  }
 }finally{
  busy=false
  if($('#work'))$('#work').inert=false
  if($('#runShuffleOptions'))$('#runShuffleOptions').checked=!!current.run.shuffle_options
 }
}
function toggleMemoryAnswer(){
 const answer=$('#memoryAnswer'),btn=$('#memoryToggle')
 answer.hidden=!answer.hidden
 btn.setAttribute('aria-expanded',String(!answer.hidden))
 btn.textContent=answer.hidden?'显示答案':'收起答案'
}
// Rendering replaces the entire card. Restore its own scroll position before
// measuring the active button, without moving the surrounding question page.
function followNumber(previous=0){
 const grid=$('.navigator .numbers'),active=grid?.querySelector('.here')
 if(!active)return
 active.setAttribute('aria-current','step')
 grid.scrollTop=previous
 const bounds=grid.getBoundingClientRect(),item=active.getBoundingClientRect()
 const top=bounds.top+grid.clientTop,bottom=top+grid.clientHeight
 if(item.top<top+3||item.bottom>bottom-3){
  grid.scrollTop+=(item.top+item.bottom-top-bottom)/2
 }
}
window.addEventListener('resize',()=>{
 if(route==='practice')followNumber($('.navigator .numbers')?.scrollTop)
})
function drawMemory({run,q,nav,ref},scrollTop){
 const n=run.pos,total=nav.length,seen=nav.filter(i=>i.seen).length
 const choices=S.types.indexOf(q.type)<2&&q.options.length
 const stem=choices?q.stem:q.body
 const src=ref?.source
 const edited=src?.method==='自定义修改',roundAnswer=displayedAnswer(ref)
 const answer=ref?'<div class="memoryAnswer"><div class="row between wrap"><h3>'+icon('book-open',18)+(roundAnswer?'正确答案（按当前顺序）':edited?'标准答案'+tag('已修改','blue'):'原文标准答案')+'</h3>'+
  '<div class="row wrap">'+layoutTool('edit',link('修改答案','openAnswerEditor()','pencil'))+layoutTool('options',optionLink(q))+
  layoutTool('reveal','<button id="memoryToggle" class="link" aria-controls="memoryAnswer" aria-expanded="true" onclick="toggleMemoryAnswer()">收起答案</button>')+'</div></div>'+
  '<div id="memoryAnswer">'+(roundAnswer||answerText(ref.answer))+
  (ref.image?'<img class="original" alt="答案图片" src="'+ref.image+'">':'')+
  (ref.analysis?'<h3>'+(edited?'解析 / 补充说明':'原文解析')+'</h3><pre>'+esc(ref.analysis)+'</pre>':'')+
  link(esc(file(src.file)?.name)+' · 第 '+src.page+' 页','viewAnswerSource()','file-search')+'</div></div>':
  '<p class="warn">原文答案已变更或待确认。'+link('核对原文','edit('+q.id+')','file-search')+'</p>'
 const next=nav.findIndex(i=>!i.seen)
 const finish=button('结束背题',"move('end-practice')",'check')
 const last=run.done?primary('再背一轮','setup(current.run.b,memoryMode,current.run.subject)','rotate-ccw'):
  next>=0?primary('返回未看题',"move('read',"+next+')','arrow-right'):primary('完成本轮',"move('end-practice')",'check')
 main.innerHTML=head(memoryMode,layoutButton()+button('切换学科','setup(current.run.b,memoryMode,current.run.subject)','sliders-horizontal')+
  (!run.done?finish:'')+button('返回题库','leave()','arrow-left'),tiny(esc(runTitle(run))+' · 只记录浏览进度，不计分'))+
  typeSwitchBar(run,false)+'<div class="study"><section id="work" class="memory">'+questionNav(n,total,last)+
  '<div class="questionMeta row between wrap"><div class="row wrap">'+
  tag(q.subject,'violet')+tag(q.type,'blue')+choiceOrderHint(run,q)+tiny(esc(q.chapter))+'</div>'+markButtons(q)+'</div>'+
  '<div class="stem">'+esc(stem)+'</div>'+(q.image?'<img class="original" alt="题目截图" src="'+q.image+'">':'')+
  (choices?'<div class="memoryChoices">'+(q.display_options||q.options).map(([key,text])=>'<div class="'+(ref?.letters?.includes(key)?'correctOption':'')+'">'+esc(text)+'</div>').join('')+'</div>':'')+
  '<div class="actionSlot" data-slot="2"></div>'+answer+'<div class="row wrap between space">'+layoutTool('source',link('查看原题','viewStem()','file-search'))+
  '<div id="masteryStatus">'+masteryStatus(q)+'</div></div><div class="actionSlot" data-slot="3"></div>'+
  '</section><section class="navigator"><div class="row between"><h2>背题进度</h2>'+tag(run.done?'已结束':seen===total?'已看完':'进行中','blue')+
  '</div><p id="count">已看 '+seen+' / '+total+' · 剩余 '+(total-seen)+'</p>'+progress(seen,total)+optionSwitch(run,q)+
  '<div class="numbers">'+nav.map(i=>'<button class="'+(i.seen?'filled ':'')+(i.n===n?'here':'')+'" onclick="move(\'read\','+i.n+')">'+(i.n+1)+'</button>').join('')+
  '</div>'+tiny('蓝底已看 · ← / → 切题 · V 显隐答案')+'</section></div>'
 applyPracticeLayout()
 paint()
 followNumber(scrollTop)
}
function draw(data){
 stopDictation()
 const scrollTop=current?.run.id===data.run.id?$('.navigator .numbers')?.scrollTop:0
 const before=question(data.q.id)
 if(before&&(before.master!==data.q.master||before.wrong!==data.q.wrong)){
  before.master=data.q.master
  before.wrong=data.q.wrong
  updateNavCounts()
 }
 current=data
 activeRunId=data.run.done?0:data.run.id
 const {run,q,nav,value,result,ref}=data,n=run.pos,total=nav.length,exam=!!run.deadline,live=exam&&!run.done
 const done=nav.filter(i=>live?i.filled:i.answered).length,marked=nav[n].marked
 clearInterval(ticker)
 if(run.mode===memoryMode)return drawMemory(data,scrollTop)
 const group=collectionFor(run),ended=run.done&&done<total
 const last=done<total?primary('返回未答题',"move('read',"+nav.findIndex(i=>live?!i.filled:!i.answered)+')','arrow-right'):
  !live?primary('再练一轮',group?'practiceCollection(false,current.run)':'setup('+run.b+',current.run.mode,current.run.subject)','rotate-ccw'):''
 main.innerHTML=head(group?group.title+'练习':esc(runTitle(run)),layoutButton()+(!live&&!group?button('切换模式',"setup("+run.b+",'"+esc(run.mode)+"','"+esc(run.subject||'')+"')",'sliders-horizontal'):'')+(!exam&&!run.done?button('结束做题',"move('end-practice')",'check'):'')+button(group?'返回'+group.title:'返回题库','leave()','arrow-left'),tiny((group?esc(bank(file(q.file).b)?.name):esc(run.mode))+' · '+(ended?'本轮已结束':run.done?'本轮已完成':done+' / '+total+' 题')))+
 (run.done?(exam?examReport(nav):practiceReport(nav)):'')+typeSwitchBar(run,live)+
 '<div class="study"><section id="work">'+questionNav(n,total,last)+
 '<div class="questionMeta row between wrap"><div class="row wrap">'+tag(q.subject,'violet')+tag(q.type,'blue')+choiceOrderHint(run,q)+(q.generated?tag('知识点出题','green'):'')+tiny(esc([q.chapter,q.topic&&'来源知识点：'+q.topic].filter(Boolean).join(' · ')))+'</div>'+
 (live?button(marked?'取消标记':'待检查',"move('mark')",'flag',marked?'selected':''):markButtons(q))+'</div>'+
 '<div class="stem">'+esc(q.options.length&&S.types.indexOf(q.type)<2?q.stem:q.body)+'</div>'+
 (!live?'<div id="masteryStatus">'+masteryStatus(q)+'</div>':'')+
 (q.image?'<img class="original" src="'+q.image+'">':'')+
 '<fieldset '+(result||run.done?'disabled':'')+' id="answers">'+inputArea(q,value,!!result||!!run.done,exam)+'</fieldset>'+
 '<div class="row between wrap space answerActions">'+(live?tiny('考试中 · 作答自动保存'):'<div class="row wrap">'+layoutTool('source',link('查看原文','viewStem()','file-search'))+layoutTool('edit',link('修改答案','openAnswerEditor()','pencil'))+layoutTool('options',optionLink(q))+layoutTool('review',reviewStatus(q))+'</div>')+
 '<div class="row wrap">'+layoutTool('reveal',!exam&&!run.done&&!result?(!ref?button('查看答案',"move('reveal')",'eye'):button('隐藏答案',"move('hide')",'eye-off')):'')+layoutTool('submit',!exam&&!run.done&&!result?primary('提交答案',"move('submit')",'check'):!exam&&result?button('重做本题',"move('reset-item')",'rotate-ccw'):'')+'</div></div>'+
 '<div class="actionSlot" data-slot="2"></div><span id="wait"></span>'+(ref?feedback(ref,result):'')+'<div class="actionSlot" data-slot="3"></div>'+
 (!live?tiny(esc(file(q.file).name)+' · 第 '+q.page+' 页 · 原题号 '+esc(q.num||'未编号')):'')+
 practiceKeys(run,q,result)+
 '</section><section class="navigator"><div class="row between"><h2>答题卡</h2>'+(live?'<b id="clock"></b>':tag(ended?'本轮结束':run.done?'本轮完成':'进行中','blue'))+'</div><p id="count">已答 '+done+' / '+total+' · 剩余 '+(total-done)+'</p>'+progress(done,total)+optionSwitch(run,q)+
 (!exam&&!run.done&&total>1?'<div class="orderTools">'+button('打乱题序',"reorderRun('shuffle')",'shuffle')+button('恢复题序',"reorderRun('sequence')",'list-ordered')+button('错题优先',"reorderRun('wrong')",'flame')+button('未做优先',"reorderRun('unanswered')",'circle-dashed')+'</div>':'')+
 '<div class="numbers">'+nav.map(i=>'<button class="'+((live?i.filled:i.answered)?'filled ':'')+(i.seen?'seen ':'')+(i.marked?'marked ':'')+(n==i.n?'here':'')+'" onclick="move(\'read\','+i.n+')">'+(i.n+1)+'</button>').join('')+'</div>'+tiny('蓝底已答 · 圆点已看 · 方向键可上下左右跳题'+(exam?' · 橙色待检查':''))+
 (!exam&&done>0?'<div class="space">'+button('重置本轮进度','resetCurrentRun()','rotate-ccw','danger')+'</div>':'')+
 (live?primary('交卷',"move('finish')",'send'):'')+'</section></div>'
 applyPracticeLayout()
 if($('#board'))bindBoard(value)
 // Setting the value after parsing keeps an initial newline in a code answer.
 if($('#long'))$('#long').value=value??''
 if($('#long')?.classList.contains('code'))$('#long').onkeydown=e=>{if(e.key=='Tab'){e.preventDefault();e.target.setRangeText('    ',e.target.selectionStart,e.target.selectionEnd,'end');changed()}}
 $('#answers').oninput=changed
 $('#answers').ondblclick=doubleClickPick
 if($('#voiceButton'))bindDictation()
 if(live){
  const end=Date.now()+(run.deadline-data.now)*1000
  function tick(){const s=Math.max(0,Math.ceil((end-Date.now())/1000));if($('#clock'))$('#clock').textContent=Math.floor(s/60)+':'+String(s%60).padStart(2,'0')
   if(!s&&!busy){clearInterval(ticker);move('read')}}
  ticker=setInterval(tick,500);tick()
 }
 paint()
 followNumber(scrollTop)
}
function changed(){
 clearTimeout(autoSave)
 autoSave=setTimeout(cache,280)
 if(current.run.deadline){
  const v=readValue(),n=current.run.pos,filled=Array.isArray(v)?v.some(Boolean):!!v
  current.nav[n].filled=filled
  $('.here').classList.toggle('filled',filled)
  const done=current.nav.filter(i=>i.filled).length
  $('#count').textContent='已答 '+done+' / '+current.nav.length+' · 剩余 '+(current.nav.length-done)
  $('.navigator .bar i').style.width=done/current.nav.length*100+'%'
 }
}
const markTypes={
 fav:['star','收藏','已收藏'],
 master:['circle-check-big','标记已掌握','取消掌握'],
 focus:['flag','标记不会','已标记不会']
}
function markButtons(q){
 return '<div class="markActions" role="group" aria-label="题目标记">'+Object.entries(markTypes).map(([key,[symbol,off,on]])=>
  '<button type="button" data-mark="'+key+'" aria-pressed="'+!!q[key]+'" onclick="toggleFlag(this)">'+icon(symbol)+'<span>'+(q[key]?on:off)+'</span></button>'
 ).join('')+'</div>'
}
function masteryStatus(q){
 if(!q.streak&&!q.master&&!q.frequent)return ''
 if(q.frequent)return '<div class="row wrap masteryState">'+mistakeTag(q)+tiny('已加入重点复习，连对 3 次后移除易错标记。')+(q.streak?tag('已连对 '+q.streak+' / 3 次','blue'):'')+'</div>'
 return '<div class="row wrap masteryState">'+(q.master?tag('已掌握','green'):tag('已连对 '+q.streak+' / 3 次','blue'))+tiny(q.master?'回答错误或部分正确时会移出已掌握。':'连续答对 3 次自动掌握。')+'</div>'
}
async function toggleFlag(btn){
 if(busy||!current||btn.hasAttribute('aria-busy'))return
 const q=current.q,k=btn.dataset.mark
 btn.setAttribute('aria-busy','true')
 try{
  const saved=await api('flag',{id:q.id,k})
  if(!btn.isConnected||current?.q!==q)return
  if(saved[k]==null)return move('read')
  q[k]=saved[k]
  if(k==='master'){
   q.streak=saved.streak
   q.frequent=saved.frequent
   $('#masteryStatus').innerHTML=masteryStatus(q)
  }
  Object.assign(question(q.id),saved)
  btn.dataset.feedback=q[k]?'on':'off'
  btn.setAttribute('aria-pressed',String(!!q[k]))
  btn.querySelector('span').textContent=markTypes[k][q[k]?2:1]
  updateNavCounts()
  if(k==='master')say(q.master?'已加入「已掌握」':'已取消掌握，重新累计连对次数')
  if(k==='focus')say(q.focus?'已加入「不会的题」':'已取消标记')
 }finally{btn.removeAttribute('aria-busy')}
}
async function resetCurrentRun(){
 if(!current||busy)return
 if(!confirm('确认重置本轮进度？本轮所有已作答记录将被清空，并从第 1 题重新开始。'))return
 await move('reset-run',0)
 say('本轮进度已重置')
}
async function leave(){
 clearTimeout(autoSave);cache();await saving
 const {run}=current
 if(run.mode===memoryMode)return goFiltered('bank/'+run.b,{subject:run.subject==='*'?'':run.subject})
 go(collectionFor(run)?.route||'bank/'+run.b)
}
let ansEditState={aimage:null,aimage_data:null,clear_crop:false,preview:''}
function optionLink(q){return S.types.slice(0,2).includes(q.type)?link('修改选项','openAnswerEditor(true)','list-checks'):''}
async function openAnswerEditor(optionsOpen=false){
 if(!current||busy)return
 const item=current
 const q=await api('detail',{id:item.q.id})
 if(current!==item||route!=='practice'||busy)return
 const src=q.source||{}
 ansEditState={aimage:src.image||null,aimage_data:null,clear_crop:false,preview:src.image?'/answer-image/'+src.image:(current.ref?.image||'')}
 pop(optionsOpen?'修改选项与答案':'自定义修改答案',(item.q.display_options?'<p class="warn">请按下方原题顺序编辑选项和答案，保存后会自动换算本轮字母。</p>':'')+'<p class="excerpt">'+esc(item.q.body||'图形题')+'</p>'+editTools(q,item.q.id,optionsOpen)+
  (item.run.mode===memoryMode?tiny('保存后，背题和练习将使用新答案。已提交的客观题可能重新判定对错，上传的原文件保持不变。'):'')+
  (q.status=='答案待确认'?[...new Set((q.candidates||[]).map(a=>a.answer).filter(Boolean))].map(a=>'<label class="row"><input type="radio" name="suggestedAnswer" value="'+esc(a)+'" onchange="document.querySelector(\'#customAns\').value=this.value"><span>'+esc(a)+'</span></label>').join(''):'')+
  field('标准答案','<textarea id="customAns"  rows="4" placeholder="输入自定义标准答案（多空填空题请用中文分号 ； 分隔）">'+esc(q.answer||'')+'</textarea>')+
  field('解析 / 补充说明（可选）','<textarea id="customExplain" rows="3" placeholder="可填写解题思路或补充笔记">'+esc(q.analysis||'')+'</textarea>')+
  '<div class="row wrap space"><label class="btn" style="margin:0;flex:none">'+icon('image-plus',17)+'上传答案图片<input type="file" id="customImgInput" accept="image/*" hidden></label>'+
  link('清除答案图片','clearCustomAnsImg()','trash-2')+tiny('也支持直接按 Ctrl+V 粘贴截图 · 点击图片可放大')+'</div>'+
  '<div id="customImgPreview"></div>'+
  '<div class="actions">'+button('取消','modal.close()')+primary('保存答案','saveCustomAnswer(this)','check')+'</div>')
 renderCustomAnsPreview()
 $('#customImgInput').onchange=async e=>{
  const f=e.target.files?.[0]
  if(!f)return
  ansEditState.aimage_data=await readImageFile(f)
  ansEditState.aimage=null
  ansEditState.clear_crop=true
  ansEditState.preview=ansEditState.aimage_data
  renderCustomAnsPreview()
 }
 modal.onpaste=async e=>{
  if(!$('#customAns'))return
  const item=[...(e.clipboardData?.items||[])].find(x=>x.type.startsWith('image/'))
  if(!item)return
  e.preventDefault()
  ansEditState.aimage_data=await readImageFile(item.getAsFile())
  ansEditState.aimage=null
  ansEditState.clear_crop=true
  ansEditState.preview=ansEditState.aimage_data
  renderCustomAnsPreview()
  say('已粘贴答案图片')
 }
}
function renderCustomAnsPreview(){
 const box=$('#customImgPreview')
 if(!box)return
 box.innerHTML=ansEditState.preview?'<img class="original" title="点击放大查看" src="'+ansEditState.preview+'">':tiny('暂无答案图片')
}
function clearCustomAnsImg(){
 ansEditState={aimage:null,aimage_data:null,clear_crop:true,preview:''}
 if($('#customImgInput'))$('#customImgInput').value=''
 renderCustomAnsPreview()
}
async function saveCustomAnswer(btn){
 if(current.run.mode===memoryMode&&!$('#customAns').value.trim()&&!ansEditState.preview)return say('请填写标准答案或添加答案图片')
 btn.disabled=true
 try{
  await api('edit-answer',{...choiceData(),id:current.q.id,answer:$('#customAns').value,analysis:$('#customExplain').value,aimage:ansEditState.aimage,aimage_data:ansEditState.aimage_data,clear_crop:ansEditState.clear_crop,r:current.run.id,n:current.run.pos})
  modal.onpaste=null
  modal.close()
  await move('read')
  say('标准答案已保存')
 }finally{btn.disabled=false}
}
function board(locked){
 return '<div class="row wrap">'+(locked?'':sel('tool',['自由绘制','直线','箭头','矩形','圆形','文字标注'])+button('撤销','undo()','undo')+button('清空','erase()','trash'))+'</div><canvas id="board" width="900" height="540"></canvas>'
}
let stack=[],canvas,ctx
function snapshot(){return [ctx.getImageData(0,0,900,540),canvas.dataset.used||'']}
function restore([img,used]){ctx.putImageData(img,0,0);canvas.dataset.used=used}
function undo(){if(stack.length){restore(stack.pop());changed()}}
function erase(){if(canvas.pendingDrawing)return;stack.push(snapshot());ctx.fillStyle='white';ctx.fillRect(0,0,900,540);canvas.dataset.used='';changed()}
function bindBoard(v){
 stack=[];canvas=$('#board');ctx=canvas.getContext('2d')
 ctx.fillStyle='white';ctx.fillRect(0,0,900,540);ctx.strokeStyle=ctx.fillStyle='#1d2a40';ctx.lineWidth=3;ctx.lineCap='round';ctx.font='23px sans-serif'
 if(v){
  // A fast retry followed by navigation must not save a blank canvas during decoding.
  const image=new Image(),c=ctx
  c.canvas.pendingDrawing=v
  image.onload=()=>{c.drawImage(image,0,0);c.canvas.dataset.used='1';delete c.canvas.pendingDrawing}
  image.onerror=()=>{if(c.canvas.isConnected)say('画图答案加载失败，请重新打开本题。原图已保留。')}
  image.src=v
 }
 if(current.result||current.run.done)return
 let active=false,x,y,tool
 function pos(e){const box=canvas.getBoundingClientRect();return [(e.clientX-box.left)*900/box.width,(e.clientY-box.top)*540/box.height]}
 canvas.onpointerdown=e=>{
  if(canvas.pendingDrawing)return
  tool=$('#tool').value;[x,y]=pos(e);stack.push(snapshot());if(stack.length>35)stack.shift()
  if(tool=='文字标注'){const s=prompt('输入文字');if(s){ctx.fillStyle='#1d2a40';ctx.fillText(s,x,y);canvas.dataset.used='1';changed()}return}
  active=true;canvas.setPointerCapture(e.pointerId);ctx.beginPath();ctx.moveTo(x,y)
 }
 canvas.onpointermove=e=>{
  if(!active)return
  const [a,b]=pos(e)
  if(tool!='自由绘制'){restore(stack.at(-1));ctx.beginPath();ctx.moveTo(x,y)}
  if(tool=='圆形'){ctx.beginPath();ctx.arc(x,y,Math.hypot(a-x,b-y),0,Math.PI*2)}
  else if(tool=='矩形')ctx.rect(x,y,a-x,b-y)
  else {ctx.lineTo(a,b);if(tool=='箭头'){const t=Math.atan2(b-y,a-x);for(const k of [t-.45,t+.45]){ctx.moveTo(a,b);ctx.lineTo(a-18*Math.cos(k),b-18*Math.sin(k))}}}
  ctx.stroke();canvas.dataset.used='1'
 }
 canvas.onpointerup=canvas.onpointercancel=()=>{active=false;changed()}
}
window.addEventListener('keydown',e=>{
 if(route!='practice'||!current||busy||modal.open||$('#updateDialog')?.open||$('#supportDialog')?.open||e.altKey||e.metaKey||e.isComposing)return
 const el=document.activeElement
 const inText=el&&(el.tagName=='TEXTAREA'||el.tagName=='SELECT'||el.isContentEditable||(el.tagName=='INPUT'&&!['radio','checkbox','button','submit'].includes(el.type)))
 const {run,q,nav,result,ref}=current,n=run.pos,total=nav.length,exam=!!run.deadline,ty=S.types.indexOf(q.type)
 if(e.repeat&&e.key==='Enter'&&(!inText||e.ctrlKey||el.classList.contains('blank'))){e.preventDefault();return}
 if(inText){
  if(el.classList.contains('blank')&&e.key=='Enter'&&!e.shiftKey&&!e.ctrlKey){
   e.preventDefault()
   const blanks=$$('.blank'),idx=blanks.indexOf(el)
   if(idx>=0&&idx<blanks.length-1)blanks[idx+1].focus()
   else if(!exam&&!result)move('submit')
   else if(n<total-1)move('read',n+1)
  }else if(el.id=='long'&&e.key=='Enter'&&e.ctrlKey&&!exam&&!result){
   e.preventDefault();move('submit')
  }
  return
 }
 if(e.ctrlKey)return
 if(el?.matches('[data-mark],.questionNav button,.actionSlot button,.layoutButton,.typePill,.copyAnswer,#voiceButton')&&(e.key==='Enter'||e.key===' '))return
 const picks=$$('#answers:not(:disabled) input[name=pick]')
 if(picks.length&&e.shiftKey&&['ArrowUp','ArrowDown'].includes(e.key)){
  e.preventDefault()
  const i=picks.indexOf(el),step=e.key==='ArrowUp'?-1:1
  picks[i<0?(step>0?0:picks.length-1):(i+step+picks.length)%picks.length].focus()
  return
 }
 if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))e.preventDefault()
 // Arrow navigation must be able to pass through text questions without
 // turning the next arrow into a caret movement.
 const jump=index=>move('read',index,{focus:false})
 if(e.key=='ArrowLeft'&&n>0)return jump(n-1)
 if(e.key=='ArrowRight'&&n<total-1)return jump(n+1)
 if(e.key=='ArrowUp'||e.key=='ArrowDown'){
  const grid=$('.numbers')
  const cols=grid?Math.max(1,getComputedStyle(grid).gridTemplateColumns.trim().split(/\s+/).length):5
  if(e.key=='ArrowUp'&&n>=cols)return jump(n-cols)
  if(e.key=='ArrowDown'){
   const next=n+cols<total?n+cols:(Math.floor(n/cols)<Math.floor((total-1)/cols)?total-1:-1)
   if(next>=0)return jump(next)
  }
 }
 if(run.mode===memoryMode){
  if(e.key==='Enter'&&!el?.closest('button,a')&&n<total-1){e.preventDefault();move('read',n+1)}
  if(e.key.toLowerCase()==='v'&&ref){e.preventDefault();toggleMemoryAnswer()}
  return
 }
 if(run.done)return
 if(e.key=='Enter'){
  e.preventDefault()
  if(picks.length&&!result){
   if(readValue())return confirmPick()
   picks[0].focus()
   return say('请先选择答案')
  }
  if(!exam&&!result){
   const v=readValue(),has=Array.isArray(v)?v.some(Boolean):!!v
   if(has)return move('submit')
  }else if(n<total-1)return move('read',n+1)
  return
 }
 if((e.key=='v'||e.key=='V')&&!exam&&!result){e.preventDefault();return move(ref?'hide':'reveal')}
 if(e.key=='Escape'&&!exam&&!result&&ref){e.preventDefault();return move('hide')}
 if(result||(exam&&run.done))return
 if(!picks.length)return
 let target=null
 if(ty==2){
  if(/^[1tTyY]$/.test(e.key))target=picks.find(x=>x.value=='正确')
  else if(/^[2fFnN]$/.test(e.key))target=picks.find(x=>x.value=='错误')
 }else if(ty<=1){
  if(/^[1-8]$/.test(e.key))target=picks[Number(e.key)-1]
  else if(/^[a-hA-H]$/.test(e.key))target=picks.find(x=>x.dataset.letter==e.key.toUpperCase())
 }
 if(target){
  e.preventDefault()
  if(e.repeat)return
  target.focus({preventScroll:true})
  target.closest('.option').scrollIntoView({block:'nearest'})
  target.checked=ty==1?!target.checked:true
  changed()
 }
})


async function setCause(index){
 const {id:r,pos:n}=current.run
 await api('cause',{r,n,cause:['自己做错','识别有误','标准答案有误'][index]})
 await move('read')
}
