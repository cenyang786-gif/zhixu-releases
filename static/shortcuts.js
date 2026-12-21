const shortcutButton=()=>button('快捷键设置','openShortcuts()','keyboard','shortcutButton')
const shortcutGroups=[
 ['切题与作答',['prev','next','up','down','submit','text','pickPrev','pickNext']],
 ['答案与标记',['reveal','retry','fav','focus','master']],
 ['选择题与判断题',['true','false',...Array.from('ABCDEFGH',c=>'choice'+c)]]
]
function keyName(value){
 return value.replace('ArrowLeft','←').replace('ArrowRight','→').replace('ArrowUp','↑').replace('ArrowDown','↓').replaceAll('+',' + ')
}
const practiceKeyHint=action=>keyName(S.shortcuts[action])
function keyStroke(e){
 const key=e.key.length===1?e.key.toUpperCase():e.key
 return (e.ctrlKey?'Ctrl+':'')+(e.shiftKey?'Shift+':'')+key
}
function shortcutConflict(id,key,draft){
 if(/^[1-8YN]$/.test(key))return '与固定选答键 '+key+' 冲突'
 if(!/^(Shift\+)?([A-Z0-9]|Arrow(Left|Right|Up|Down)|PageUp|PageDown|Home|End|Enter|F[2489])$|^Ctrl\+(Shift\+)?(Enter|Arrow(Left|Right|Up|Down))$/.test(key))
  return '此键由系统或输入框使用，请换一个键'
 if(id==='text'&&!key.startsWith('Ctrl+')&&!/^(Shift\+)?F[2489]$/.test(key))
  return '文字作答需使用 Ctrl 组合键或 F2、F4、F8、F9，以免误提交'
 const scope=a=>a.startsWith('choice')?'choice':['true','false'].includes(a)?'judge':''
 const other=Object.keys(draft).find(a=>a!==id&&draft[a]===key&&(!scope(id)||!scope(a)||scope(a)===scope(id)))
 return other?'快捷键冲突，'+keyName(key)+' 已用于「'+S.shortcutDefaults[other][0]+'」，请先修改该项':''
}
function openShortcuts(){
 if(busy)return
 const defs=S.shortcutDefaults,draft={...S.shortcuts}
 pop('快捷键设置','<div id="shortcutEditor"><p>点击按键后按下新组合。可用字母、方向键、翻页键、F2 / F4 / F8 / F9，或搭配 Shift。Ctrl 可搭配方向键或 Enter。</p>'+
  '<div class="keyList">'+shortcutGroups.map(([title,ids])=>'<h3>'+title+'</h3><div class="keyGrid">'+ids.map(id=>
   '<label>'+esc(defs[id][0])+'<button type="button" data-bind="'+id+'" aria-label="设置'+esc(defs[id][0])+'"></button></label>'
  ).join('')+'</div>').join('')+
  '<p>固定按键：1–8 按位置选择，Y / N 判断，空格勾选，Esc 收起。普通字母不会干扰文字输入。填空框内按 Enter 跳到下一空或提交。</p></div>'+
  '<div id="keyMessage" role="status"></div><div class="layoutFooter">'+button('恢复默认','','rotate-ccw','link resetKeys')+
  button('取消','modal.close()')+primary('保存快捷键','','check')+'</div></div>')
 modal.classList.add('shortcutDialog')
 const editor=$('#shortcutEditor'),msg=$('#keyMessage'),save=editor.querySelector('.primary')
 let recording=null
 function show(message='',error=false){
  msg.classList.toggle('keyError',error)
  msg.textContent=message||'保存后对本机所有题库生效'
  save.disabled=!!recording
  for(const b of editor.querySelectorAll('[data-bind]')){
   const id=b.dataset.bind
   b.textContent=recording===id?'请按键…':keyName(draft[id])
   b.setAttribute('aria-pressed',String(recording===id))
   b.title='默认 '+keyName(defs[id][1])
   b.classList.toggle('remapped',defs[id][1]!==draft[id])
  }
 }
 editor.querySelector('.resetKeys').onclick=()=>{
  for(const id in defs)draft[id]=defs[id][1]
  recording=null
  show('已恢复默认，点击保存后生效')
 }
 for(const b of editor.querySelectorAll('[data-bind]')){
  b.onclick=()=>{
   recording=recording===b.dataset.bind?null:b.dataset.bind
   show(recording?'正在设置「'+defs[recording][0]+'」，按 Esc 取消录入':'')
  }
  b.onblur=()=>{if(recording){recording=null;show()}}
  b.onkeydown=e=>{
   if(!recording||e.key==='Tab')return
   e.preventDefault()
   if(e.repeat||e.isComposing||['Control','Shift','Meta','Alt'].includes(e.key))return
   if(e.key==='Escape'){recording=null;show();return}
   const key=keyStroke(e)
   const problem=e.altKey||e.metaKey?'请避开 Alt 和系统组合键':shortcutConflict(recording,key,draft)
   if(problem)return show(problem,true)
   draft[recording]=key
   recording=null
   show()
  }
 }
 save.onclick=async()=>{
  if(recording||editor.inert)return
  editor.inert=true
  try{
   const data=await api('practice-shortcuts',{shortcuts:draft})
   S.shortcuts=data.shortcuts
   refreshKeyHints()
   if(editor.isConnected&&modal.open){
    modal.close()
    if(route==='practice'){
     if(document.activeElement?.classList.contains('shortcutButton'))document.activeElement.blur()
     focusAnswer()
    }
   }
   say('快捷键已保存')
  }catch(e){show(e.message,true)}
  finally{editor.inert=false}
 }
 show()
}
function pickHint(q,exam){
 const ty=S.types.indexOf(q.type)
 const keys=ty===2?'1 / '+practiceKeyHint('true')+' 正确，2 / '+practiceKeyHint('false')+' 错误':
  '按 '+q.options.map(([letter])=>practiceKeyHint('choice'+letter)).join(' / ')+' 或 1–'+q.options.length+(ty===1?' 多选，再按取消':' 选答')
 return keys+' · '+(ty===1?'双击最后一项':'双击选项')+'或按 '+practiceKeyHint('submit')+(exam?' 保存本题，单独交卷':' 提交')
}
function refreshKeyHints(){
 if(route!=='practice'||!current)return
 const {q,run,result}=current
 if($('.pickHint'))$('.pickHint').textContent=pickHint(q,run.deadline)
 if($('#practiceHints'))$('#practiceHints').innerHTML=practiceKeys(run,q,result)
 if($('#memoryHints'))$('#memoryHints').textContent='蓝底已看 · '+practiceKeyHint('prev')+' / '+practiceKeyHint('next')+' 切题 · '+practiceKeyHint('reveal')+' 显隐答案'
}
function practiceKeys(run,q,result){
 const keys=[['prev','next','up','down'].map(practiceKeyHint).join(' / ')+' 切题']
 if(!run.done){
  if(result)keys.unshift(practiceKeyHint('submit')+' 下一题',practiceKeyHint('retry')+' 重做')
  else{
   const ty=S.types.indexOf(q.type)
   if(ty===2||(ty<2&&q.options.length))keys.unshift(practiceKeyHint('pickPrev')+' / '+practiceKeyHint('pickNext')+' 定位选项','空格选择')
   else if(ty===3)keys.unshift(run.deadline?'Enter 下一空 / 下一题':'Enter 下一空 / 提交')
   else if(!run.deadline&&ty!==9)keys.unshift(practiceKeyHint('text')+' 提交')
   if(!run.deadline)keys.push(practiceKeyHint('reveal')+' 查看/隐藏答案')
  }
 }
 return tiny('快捷键：'+esc(keys.join(' · ')))
}
function moveByKey(action,n,total){
 const jump=index=>move('read',index,{focus:false})
 if(action==='prev')return n>0&&jump(n-1)
 if(action==='next')return n+1<total&&jump(n+1)
 const grid=$('.numbers')
 const cols=grid?Math.max(1,getComputedStyle(grid).gridTemplateColumns.trim().split(/\s+/).length):5
 if(action==='up')return n>=cols&&jump(n-cols)
 if(Math.floor(n/cols)<Math.floor((total-1)/cols))return jump(Math.min(n+cols,total-1))
}
window.addEventListener('keydown',e=>{
 if(route!=='practice'||!current||!$('#work')||busy||$('dialog[open]')||e.altKey||e.metaKey||e.isComposing||e.defaultPrevented)return
 const el=document.activeElement
 const {run,q,nav,result,ref}=current,n=run.pos,total=nav.length,exam=!!run.deadline,ty=S.types.indexOf(q.type)
 const key=keyStroke(e),bindings=S.shortcuts
 const action=Object.keys(bindings).find(id=>bindings[id]===key&&
  (!id.startsWith('choice')||ty<2)&&(!['true','false'].includes(id)||ty===2))
 const navKey=['prev','next','up','down'].includes(action)
 if(el?.matches('textarea,select,input:not([type=checkbox],[type=radio])')||el?.isContentEditable){
  if(el.classList.contains('blank')&&key==='Enter'){
   e.preventDefault()
   if(e.repeat)return
   const blanks=$$('.blank'),idx=blanks.indexOf(el)
   if(idx>=0&&idx<blanks.length-1)blanks[idx+1].focus()
   else if(!exam&&!result)move('submit')
   else if(n<total-1)move('read',n+1)
  }else if(el.id==='long'&&action==='text'&&!exam&&!result){
   e.preventDefault()
   if(!e.repeat)move('submit')
  }else if(el.closest('#answers')&&navKey&&(e.ctrlKey||/^F[2489]$/.test(e.key))){
   e.preventDefault();moveByKey(action,n,total)
  }
  return
 }
 if(key==='Escape'&&$('#answerFlash')){dismissFlash();return}
 if(el?.closest('button,a')&&(key==='Enter'||key===' '))return
 if(navKey){e.preventDefault();return moveByKey(action,n,total)}
 // Disable native radio traversal even after the navigation arrows are remapped.
 if(el?.name==='pick'&&e.key.startsWith('Arrow'))e.preventDefault()
 if(e.repeat&&action){e.preventDefault();return}
 if(['fav','master','focus'].includes(action)){
  e.preventDefault()
  $('#work [data-mark="'+action+'"]')?.click()
  return
 }
 if(run.mode===memoryMode){
  if(action==='submit'&&n<total-1){e.preventDefault();move('read',n+1)}
  if(action==='reveal'&&ref){e.preventDefault();toggleMemoryAnswer()}
  return
 }
 if(action==='retry'&&result&&!exam){e.preventDefault();return move('reset-item')}
 if(run.done)return
 const picks=$$('#answers:not(:disabled) input[name=pick]')
 if(picks.length&&(action==='pickPrev'||action==='pickNext')){
  e.preventDefault()
  const i=picks.indexOf(el),step=action==='pickPrev'?-1:1
  picks[i<0?(step>0?0:picks.length-1):(i+step+picks.length)%picks.length].focus()
  return
 }
 if(action==='submit'){
  e.preventDefault()
  if(picks.length&&!result){
   if(readValue())return confirmPick()
   picks[0].focus()
   return say('请先选择答案')
  }
  if(!exam&&!result){
   const v=readValue()
   if(Array.isArray(v)?v.some(Boolean):!!v)return move('submit')
  }else if(n<total-1)return move('read',n+1)
  return
 }
 if(action==='reveal'&&!exam&&!result){e.preventDefault();return move(ref?'hide':'reveal')}
 if(key==='Escape'&&!exam&&!result&&ref){e.preventDefault();return move('hide')}
 if(result||!picks.length)return
 let target
 if(/^[1-8]$/.test(key))target=picks[Number(key)-1]
 else if(ty===2){
  if(action==='true'||key==='Y')target=picks[0]
  if(action==='false'||key==='N')target=picks[1]
 }else if(action?.startsWith('choice'))target=picks.find(x=>x.dataset.letter===action.slice(6))
 if(target){
  e.preventDefault()
  if(e.repeat)return
  target.focus({preventScroll:true})
  target.closest('.option').scrollIntoView({block:'nearest'})
  target.checked=ty===1?!target.checked:true
  changed()
 }
})
