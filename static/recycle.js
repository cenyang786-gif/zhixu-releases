// One selection per bank. A filter or page change never expands the selection.
let questionSelection=null,recentDeletion=0
function beginSelection(b=route==='bank'?bid:Number(filter.b)){
 if(!b){
  const choices=S.banks.filter(x=>pool(x.id).length)
  if(choices.length===1)return beginSelection(choices[0].id)
  pop('选择要管理的题库',field('题库',names('batchBank',choices,0,'请选择题库'))+
   tiny('可在同一题库内跨页、跨学科勾选。')+'<div class="actions">'+primary('开始选择',"if($('#batchBank').value)beginSelection(Number($('#batchBank').value))")+'</div>')
  return
 }
 modal.close()
 if(route!=='bank'&&filter.b!=b){filter={b:String(b)};pageNo=0}
 if(questionSelection?.b!==b)questionSelection={b,ids:new Set()}
 showQuestionPage()
}
function showQuestionPage(){
 listQuestions()
 $('#questions').scrollIntoView({block:'start'})
}
function batchTools(count){
 if(!questionSelection)return '<div class="row between wrap batchTools">'+tiny('共 '+count+' 道题')+
  (count?button('批量选择','beginSelection()','list-checks','beginSelection'):'')+'</div>'
 return '<div class="batchBar row between wrap">'+
  '<div class="row wrap"><label class="row"><input type="checkbox" id="checkPage" onchange="selectPage(this.checked)">全选本页</label>'+
  '<b id="selectionTotal" role="status"></b></div>'+
  '<div class="row wrap">'+link('查看已选','reviewBatch()')+link('清空选择','questionSelection.ids.clear();syncBatch()')+
  button('退出多选','questionSelection=null;listQuestions()')+
  '<button id="deleteSelected" class="danger" onclick="deleteSelectedQuestions(this)">'+icon('trash-2',16)+'删除所选</button></div></div>'
}
function batchRow(q){
 return '<label class="qrow batchRow"><input class="questionCheck" type="checkbox" value="'+q.id+'" onchange="toggleQuestion(this)">'+
  '<span class="grow"><span class="row wrap">'+tag(q.subject,'violet')+tag(q.type,'blue')+tiny(esc(q.chapter))+'</span>'+
  '<span class="batchBody">'+esc(q.body||'原图题目')+'</span></span></label>'
}
function toggleQuestion(box){
 const id=Number(box.value)
 if(box.checked)questionSelection.ids.add(id)
 else questionSelection.ids.delete(id)
 syncBatch()
}
function selectPage(checked){
 for(const box of $$('#questions .questionCheck')){
  if(checked)questionSelection.ids.add(Number(box.value))
  else questionSelection.ids.delete(Number(box.value))
 }
 syncBatch()
}
function syncBatch(){
 const all=$('#checkPage')
 if(!all||!questionSelection)return
 const ids=questionSelection.ids,boxes=$$('#questions .questionCheck')
 let here=0
 for(const box of boxes){
  box.checked=ids.has(Number(box.value))
  if(box.checked)here++
 }
 all.disabled=!boxes.length
 all.checked=!!here&&here===boxes.length
 all.indeterminate=!!here&&!all.checked
 $('#selectionTotal').textContent='已选 '+ids.size+' 题'+(ids.size>here?' · 本页外 '+(ids.size-here)+' 题':'')
 for(const btn of $$('.batchBar .link,#deleteSelected'))btn.disabled=!ids.size
}
function reviewBatch(){
 const chosen=questionSelection
 const rows=pool(chosen.b).filter(q=>chosen.ids.has(q.id))
 pop('查看已选题目',tiny('取消勾选即可从本次删除范围移除。')+'<div class="batchReview">'+rows.map(batchRow).join('')+
  '</div><div class="actions">'+primary('完成','modal.close()','check')+'</div>')
 for(const box of $$('.batchReview .questionCheck'))box.checked=true
}
function deleteSelectedQuestions(btn){
 const {b,ids}=questionSelection
 return previewDeletion({b,kind:'selected',ids:[...ids]},btn)
}
function trashButton(){
 const n=S.trash?.length||0
 return button('回收站'+(n?' · '+n:''),'showTrash()','trash-2','openTrash')
}
function notifyDeletion(id){
 recentDeletion=id
 questionSelection=null
 $('#toast').classList.remove('show')
}
function updateUndo(){
 const el=$('#undoNotice'),entry=S.trash?.find(t=>t.id===recentDeletion)
 el.hidden=!entry||route==='practice'
 if(el.hidden){el.replaceChildren();return}
 const what=entry.kind==='bank'?'整个题库':entry.kind==='file'?'资料及关联题目':entry.amount+' 道题'
 el.innerHTML='<span>'+what+'已移入回收站</span>'+button('撤销','restoreTrash('+entry.id+',this)','undo-2','undoNow')+
  link('查看回收站','showTrash()')+'<button class="plain" aria-label="关闭撤销提示" onclick="recentDeletion=0;updateUndo()">'+icon('x',16)+'</button>'
 paint()
}
function showTrash(){
 const entries=S.trash||[]
 pop('回收站','<p>'+tiny('删除的内容保存在这台电脑上，关闭软件后也能恢复。彻底删除后无法撤销。')+'</p>'+
  (entries.length?entries.map(t=>'<div class="trashEntry"><div class="row wrap between"><b>'+esc(t.name)+'</b>'+tiny(date(t.created))+'</div>'+
   '<div class="row wrap between"><span>'+esc(t.title)+' · '+t.amount+' 题</span><div class="row">'+
   button('恢复','restoreTrash('+t.id+',this)','undo-2','restoreTrash')+button('彻底删除','purgeTrash('+t.id+',this)','','link danger')+'</div></div></div>').join(''):empty('回收站为空')))
}
async function restoreTrash(id,btn){
 if(btn.disabled)return
 btn.disabled=true
 try{
  const result=await api('restore-deletion',{id})
  if(recentDeletion===id)recentDeletion=0
  const inside=btn.closest('dialog')===modal
  await render(true)
  if(inside&&modal.open){
   if(S.trash.length)showTrash()
   else modal.close()
  }
  say('已恢复到「'+bank(result.b).name+'」 · '+result.restored+' 题')
 }finally{btn.disabled=false}
}
async function purgeTrash(id,btn){
 const t=S.trash.find(t=>t.id===id)
 if(!t||!await askUser('彻底删除「'+t.name+'」中的「'+t.title+'」及相关记录（'+t.amount+' 题）？\n彻底删除后无法恢复。','彻底删除'))return
 btn.disabled=true
 try{
  const result=await api('purge-deletion',{id,permanent:true})
  await render(true)
  if(modal.open)showTrash()
  if(result.cleanupFailed)say('记录已移除，部分本地文件被占用，未能清理。')
 }finally{btn.disabled=false}
}
