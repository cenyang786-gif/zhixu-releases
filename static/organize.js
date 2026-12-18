// The review is a temporary workspace. Original files never go through /upload here.
function changeTemplateMode(input){
 const ai=$('#organizeTemplate'),strict=$('#templateOnly')
 if(input.checked)(input===ai?strict:ai).checked=false
 $('#modal .actions .primary').innerHTML=ai.checked?icon('sparkles')+'开始整理并核对':icon('upload')+'开始导入'
 paint()
}

async function beginTemplateReview(files,data){
 if(!S.remote)return say('请先点击「连接 AI」配置云端模型，已选资料和题库名称会保留。')
 if(!confirm('使用 '+S.connection.model+' 整理 '+files.length+' 份资料？\n普通资料的正文将分段发至云端，图片和扫描页需发送整页图片。服务商可能按用量收费。\n原文件不会改变，逐题确认后才能导入。'))return
 const original=[...modal.childNodes],scroll=modal.scrollTop
 const subjects=data.getAll('subjects'),items=[]
 const sources=files.map((file,i)=>({file,i,assigned:subjects[i]||'',fallback:'',labels:new Set()}))
 const filename=(files.length===1?files[0].name.replace(/\.[^.]+$/,''):'学习资料')+'-已核对.xlsx'
 const target=data.get('b')?bank(data.get('b'))?.name:data.get('name').trim()||filename.slice(0,-5)
 let pending=false,writing=false,skippedParts=0,failures=[]
 pop('AI 整理成模板','<div id="templateReview"></div>',true)
 const root=$('#templateReview')
 const active=()=>root.isConnected&&modal.open
 function exit(){
  if(writing)return
  if((items.length||pending)&&!confirm('退出将停止后续整理，并放弃本次草稿。已发送的请求可能仍会计费。确认退出？'))return
  release()
  modal.className=''
  modal.replaceChildren(...original)
  modal.scrollTop=scroll
  paint()
 }
 function onCancel(e){e.preventDefault();exit()}
 function release(){
  modal.removeEventListener('cancel',onCancel)
  modal.removeEventListener('close',release)
 }
 modal.addEventListener('cancel',onCancel)
 modal.addEventListener('close',release)
 modal.querySelector('.plain').onclick=exit
 const approved=()=>items.filter(x=>x.state==='confirmed')
 const statuses={draft:'待核对',confirmed:'已确认',skip:'已跳过'}
 function summary(){
  const count=approved().length,drafts=items.filter(x=>x.state==='draft').length
  return '已确认 '+count+' 题 · 待核对 '+drafts+' 题 · 已跳过 '+(items.length-count-drafts)+' 题'
 }
 function footer(){
  return '<div class="organizeFooter"><div id="draftError" role="alert"></div><div class="row between wrap"><div class="grow">'+
   '<b id="counts">'+summary()+'</b>'+tiny('导入到「'+esc(target)+'」 · 仅保存已确认的题目')+'</div>'+
   '<div class="row wrap"><button id="saveSheet">'+icon('download',16)+'导出 Excel</button><button id="importSheet" class="primary">'+icon('upload',16)+'导入已确认题目</button></div></div></div>'
 }
 function updateCounts(){
  $('#counts').textContent=summary()
  $('#saveSheet').disabled=$('#importSheet').disabled=!approved().length
 }
 function bindFooter(){
  updateCounts()
  $('#saveSheet').onclick=()=>finish(true)
  $('#importSheet').onclick=()=>finish(false)
  paint()
 }
 async function finish(download){
  if(pending||!approved().length)return
  const rows=approved().map(x=>x.row)
  if(!download&&!confirm('将 '+rows.length+' 道已确认题目导入「'+target+'」？\n'+summary()+(failures.length?'\n还有 '+failures.length+' 处整理失败。':'')+'\n只保存核对后的 Excel 和题目，其他草稿会丢弃。'))return
  pending=writing=root.inert=true
  const btn=$(download?'#saveSheet':'#importSheet'),old=btn.innerHTML
  btn.textContent='正在校验模板…'
  try{
   const res=await fetch('/templates/confirmed',{method:'POST',headers:{'X-Study':1,'Content-Type':'application/json'},body:JSON.stringify({rows})})
   if(!res.ok)throw Error((await res.json()).error||'生成模板失败')
   const blob=await res.blob()
   if(!active())return
   if(download){
    const a=document.createElement('a')
    a.href=URL.createObjectURL(blob);a.download=filename
    document.body.append(a);a.click();a.remove()
    setTimeout(()=>URL.revokeObjectURL(a.href),60000)
   }else{
    const form=new FormData()
    form.append('b',data.get('b'));form.append('name',target)
    form.append('files',blob,filename);form.append('template_only','1')
    const result=await api('',form)
    release()
    go('bank/'+result.b)
   }
  }catch(e){if(active())$('#draftError').textContent=e.message}
  finally{btn.innerHTML=old;pending=writing=root.inert=false}
 }
 function knownSubject(value){
  const name=(value||'').trim()
  return ['未分类','未指定','未知','不详','待定','待识别','自动识别','学科','全部学科','*'].includes(name)?'':name
 }
 function subjectFor(d){
  if(d.subjectEdited||d.state==='confirmed')return d.row['学科']
  return knownSubject(d.row['学科'])||d.origin.fallback
 }
 function catalog(){
  const names=new Set([...subjectNames(),...sources.map(s=>s.fallback),...items.map(d=>d.row['学科'])])
  return '<datalist id="reviewCourses">'+opts([...names].filter(knownSubject))+'</datalist>'
 }
 // Read every file and section before opening review. A failed section can be retried on its own.
 async function organizeAll(jobs){
  if(pending||!active())return
  pending=true
  failures=[]
  root.innerHTML='<div class="organizeLoading" role="status"><b>正在整理全部资料</b><p></p><progress max="1"></progress><small></small></div>'
  modal.scrollTop=0
  function status(name,fraction,phase){
   root.querySelector('p').textContent=name
   root.querySelector('progress').value=fraction
   root.querySelector('small').textContent=phase+' · 已整理 '+items.length+' 题，完成后统一核对'
  }
  function collect(origin,drafts,partIndex,total,lines){
   const source=origin.file.name+(total>1?' · 第 '+(partIndex+1)+' / '+total+' 段':'')
   if(!drafts.length)skippedParts++
   for(const d of drafts){
    if(origin.assigned)d.row['学科']=origin.assigned
    const label=knownSubject(d.row['学科'])
    if(label)origin.labels.add(label)
    items.push({...d,lines:lines||d.lines,origin,partIndex,source,state:'draft'})
   }
  }
  try{
   for(const [j,job] of jobs.entries()){
    const {origin}=job,file=origin.file
    const label='第 '+(origin.i+1)+' / '+files.length+' 份 · '+file.name
    let sections
    if(job.part)sections=[job]
    else{
     status(label,j/jobs.length,'正在读取资料')
     const form=new FormData()
     form.append('files',file,file.name)
     form.append('b',data.get('b'))
     try{
      const r=await api('organize',form)
      if(!active())return
      origin.suggested=knownSubject(r.suggested)
      if(r.drafts){collect(origin,r.drafts,0,1);continue}
      sections=r.parts.map((part,k)=>({origin,part,k,total:r.parts.length}))
     }catch(e){
      if(!active())return
      failures.push({...job,error:e.message})
      continue
     }
    }
    for(const [n,section] of sections.entries()){
     const {part,k,total}=section
     status(label,(j+n/sections.length)/jobs.length,'正在整理第 '+(k+1)+' / '+total+' 段')
     try{
      const res=await api('organize-part',{part,subject:origin.assigned})
      if(!active())return
      collect(origin,res.drafts,k,total,part.lines)
     }catch(e){
      if(!active())return
      failures.push({...section,error:e.message})
     }
    }
   }
   // Use a unanimous, more specific course name for missing labels. Never undo a review on retry.
   for(const s of sources){
    if(s.reviewed)continue
    const one=s.labels.size===1?[...s.labels][0]:''
    s.fallback=one&&one.includes(s.suggested||'')?one:s.suggested||''
   }
   items.sort((a,b)=>a.origin.i-b.origin.i||a.partIndex-b.partIndex)
   finishView()
  }finally{pending=false}
 }
 function finishView(at){
  const first=items.findIndex(d=>d.state==='draft')
  const missing=items.filter(d=>!d.row['标准答案']?.trim()&&d.state==='draft').length
  let previous=null
  const list=items.map((d,i)=>{
   const heading=d.origin!==previous?'<div class="overviewFile">'+icon('file-text',15)+esc(d.origin.file.name)+'</div>':''
   previous=d.origin
   const answer=d.row['标准答案']?.trim()
   return heading+'<button data-jump="'+i+'"><span class="overviewNumber">'+(i+1)+'</span><span class="grow">'+
    '<small>'+esc(subjectFor(d)||'未分类')+' · '+esc(d.row['题型'])+'</small><span class="excerpt">'+esc(d.row['题干'])+'</span></span>'+
    '<span class="overviewAnswer excerpt">'+(answer?'答案　'+esc(answer):'<span class="draftWarning">待补答案</span>')+'</span>'+
    tag(statuses[d.state],d.state==='confirmed'?'green':'')+'</button>'
  }).join('')
  root.innerHTML='<div class="row between wrap draftHead"><b>核对总览 · '+files.length+' 份资料 · '+items.length+' 题</b>'+
   (first>=0?primary(items.every(d=>d.state==='draft')?'开始核对':'继续核对','','list-checks'):'')+'</div>'+
   tiny((missing?missing+' 题需补充答案。':'')+(skippedParts?skippedParts+' 段未找到题目。':'')+
    (items.length?'点任意题目对照原文并修改，只有确认后才会导入。':'请检查原文件、题型标记和识别设置。'))+
   (failures.length?'<div class="organizeFailure"><b>'+failures.length+' 处整理失败</b><button id="retryPart" class="link">仅重试失败部分</button>'+
    '<details><summary>查看原因</summary>'+failures.map(f=>tiny(esc(f.origin.file.name)+(f.part?' · 第 '+(f.k+1)+' 段':'')+' · '+esc(f.error))).join('')+'</details></div>':'')+
   '<div class="reviewList">'+list+'</div><button id="leaveReview" class="link">返回导入</button>'+footer()
  $('#leaveReview').onclick=exit
  if(first>=0)root.querySelector('.draftHead button').onclick=()=>renderDraft(first)
  if(failures.length)$('#retryPart').onclick=()=>organizeAll(failures)
  for(const b of root.querySelectorAll('[data-jump]'))b.onclick=()=>renderDraft(Number(b.dataset.jump))
  modal.scrollTop=0
  bindFooter()
  if(at!=null)root.querySelector('[data-jump="'+at+'"]')?.scrollIntoView({block:'nearest'})
 }
 function renderDraft(i){
  const d=items[i],r=d.row
  const source=d.lines.map(([n,p,t],j)=>{
   const page=!j||d.lines[j-1][1]!==p?'<small>第 '+p+' 页</small>':''
   const mark=n===d.key?'sourceKey':n>=d.start&&n<=d.end?'sourceStem':''
   return page+'<div class="'+mark+'">'+esc(t)+'</div>'
  }).join('')
  const textField=(key,n=1,ph='')=>field(key,'<textarea rows="'+n+'" data-key="'+key+'" placeholder="'+esc(ph)+'">'+esc(r[key])+'</textarea>')
  const choices=S.types.slice(0,2).includes(r['题型'])
  let count=Math.max(2,...Array.from('ABCDEFGH',(letter,k)=>r['选项'+letter]?k+1:0))
  root.innerHTML='<div class="row between wrap draftHead"><button class="link" id="showOverview">'+icon('list',16)+'返回总览</button><b>这道题和答案是你需要的吗？</b>'+
   '<select aria-label="切换核对题目" id="reviewIndex">'+items.map((x,k)=>'<option value="'+k+'" '+(i===k?'selected':'')+'>第 '+(k+1)+' 题 · '+statuses[x.state]+'</option>').join('')+'</select></div>'+
   '<div class="split draftSplit"><div class="transcript"><div class="row between wrap"><b>原文对照</b>'+tiny('蓝色为题目，绿色为答案位置')+'</div>'+
   tiny(esc(d.source))+(d.key&&d.key>d.end+1?'<div class="row"><button type="button" class="link" id="jumpStem">定位题干</button><button type="button" class="link" id="jumpKey">定位答案</button></div>':'')+
   '<div class="draftSource" tabindex="0">'+source+'</div></div>'+
   '<div id="draftFields"><div class="row">'+field('学科（选填）','<input maxlength="48" data-key="学科" list="reviewCourses" placeholder="留空归入未分类" value="'+esc(subjectFor(d))+'">')+
   field('题型','<select data-key="题型">'+opts(S.types,r['题型'])+'</select>')+'</div>'+
   catalog()+tiny('确认后，本文件中缺少学科的题目会自动沿用。')+
   textField('题干',3)+'<div id="draftOptions" '+(choices?'':'hidden')+'></div>'+
   '<div class="draftAnswer">'+textField('标准答案',2,'请按原文填写答案')+
   '<small id="answerTip"></small>'+(d.warning?'<small class="draftWarning">'+esc(d.warning)+'</small>':'')+'</div>'+
   '<details><summary>章节、知识点与解析</summary><div class="row">'+textField('章节')+textField('知识点')+'</div>'+textField('解析',3)+'</details></div></div>'+
   '<div class="row between wrap draftControls"><button id="prevDraft" '+(i?'':'disabled')+'>上一题</button>'+
   '<div class="row wrap"><button id="skipDraft">跳过这题</button><button id="acceptDraft" class="primary">'+icon('check',17)+'确认题目和答案</button></div></div>'+footer()
  const fieldset=$('#draftFields'),options=$('#draftOptions'),select=$('#reviewIndex')
  function edited(){
   d.state='draft'
   select.selectedOptions[0].textContent='第 '+(i+1)+' 题 · 待核对'
   $('#draftError').textContent=''
   updateCounts()
  }
  function optionFields(){
   const ty=S.types.indexOf(r['题型'])
   options.hidden=ty<0||ty>1
   $('#answerTip').textContent=['单选只填一个字母，如 D','多选填写多个字母，如 AC','填写正确或错误','题干用 ____ 标空，各空答案用中文分号隔开'][ty]||'对照原文核对答案，可直接修改。'
   options.innerHTML='<div class="draftOptionGrid">'+Array.from('ABCDEFGH'.slice(0,count),l=>textField('选项'+l)).join('')+'</div>'+
    '<div class="row"><button class="link" id="addChoice" '+(count===8?'disabled':'')+'>添加选项</button><button class="link" id="removeChoice" '+(count===2?'disabled':'')+'>移除末项</button></div>'
   $('#addChoice').onclick=()=>{count++;optionFields();edited()}
   $('#removeChoice').onclick=()=>{delete r['选项'+'ABCDEFGH'[--count]];optionFields();edited()}
  }
  optionFields()
  fieldset.oninput=e=>{
   const k=e.target.dataset.key
   if(!k)return
   r[k]=e.target.value
   if(k==='学科')d.subjectEdited=true
   if(k==='题型')optionFields()
   edited()
  }
  select.onchange=()=>renderDraft(Number(select.value))
  $('#showOverview').onclick=()=>finishView(i)
  $('#prevDraft').onclick=()=>renderDraft(i-1)
  function proceed(state){
   d.state=state
   const next=items.findIndex((x,j)=>j>i&&x.state==='draft')
   if(next>=0)renderDraft(next)
   else finishView(i)
  }
  $('#skipDraft').onclick=()=>proceed('skip')
  $('#acceptDraft').onclick=async()=>{
   if(pending)return
   pending=root.inert=true
   const row={...r,学科:fieldset.querySelector('[data-key="学科"]').value.trim()||'未分类'}
   if(options.hidden)for(const key of Object.keys(row))if(key.startsWith('选项'))delete row[key]
   try{
    await api('check-template',{rows:[row]})
    if(!active())return
    d.row=row
    d.origin.reviewed=true
    d.origin.fallback=knownSubject(row['学科'])
   }catch(e){
    if(active())$('#draftError').textContent=e.message
    return
   }finally{pending=root.inert=false}
   proceed('confirmed')
  }
  bindFooter()
  modal.scrollTop=0
  const panel=$('.draftSource'),focus=panel.querySelector('.sourceStem,.sourceKey')
  if(focus)panel.scrollTop=Math.max(0,focus.offsetTop-50)
  if($('#jumpKey')){
   $('#jumpKey').onclick=()=>panel.scrollTop=panel.querySelector('.sourceKey').offsetTop-40
   $('#jumpStem').onclick=()=>panel.scrollTop=panel.querySelector('.sourceStem').offsetTop-40
  }
 }
 await organizeAll(sources.map(origin=>({origin})))
}
