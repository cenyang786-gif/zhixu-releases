const toolNames={
 prev:'上一题',number:'题号',next:'下一题',fav:'收藏',master:'标记已掌握',focus:'标记不会',
 source:'查看原文',edit:'修改答案',options:'修改选项',review:'核对状态',reveal:'查看答案',submit:'提交答案'
}
const toolZones=['题卡顶部','题干上方','作答区下方','题卡底部']
const defaultTools=[['prev','number','next'],['fav','master','focus'],['source','edit','options','review','reveal','submit'],[]]
const toolPresets={
 '默认布局':defaultTools,
 '常用置顶':[['prev','number','reveal','submit','next'],defaultTools[1],['source','edit','options','review'],[]],
 '翻题靠下':[['number'],defaultTools[1],['prev','reveal','submit','next'],['source','edit','options','review']]
}
const layoutButton=()=>button('自定义布局','openPracticeLayout()','layout-template','layoutButton')
const layoutTool=(name,html)=>html?'<span class="layoutTool" data-tool="'+name+'">'+html+'</span>':''
const sameTools=(a,b)=>JSON.stringify(a)===JSON.stringify(b)

// Keep the original DOM nodes and their insertion points. Moving them never
// rebuilds a draft, a drawing canvas, a timer or an already collapsed answer.
const originalTools=new WeakMap()
function applyPracticeLayout(){
 const work=$('#work')
 if(!work)return
 const layout=S.practiceLayout
 let tools=originalTools.get(work)
 if(!tools&&!layout)return
 if(!tools){
  const bar=work.querySelector('.questionNav')
  bar.insertAdjacentHTML('beforebegin','<div class="actionSlot" data-slot="0"></div>')
  work.querySelector('.questionMeta').insertAdjacentHTML('beforeend','<div class="actionSlot" data-slot="1"></div>')
  tools=new Map()
  function remember(key,node){
   if(!node)return
   const anchor=document.createComment(key)
   node.before(anchor)
   tools.set(key,{node,anchor})
  }
  remember('prev',bar.firstElementChild)
  remember('number',bar.querySelector('[aria-live]'))
  remember('next',bar.querySelector('[aria-live]').nextElementSibling)
  for(const node of work.querySelectorAll('[data-tool],[data-mark]'))remember(node.dataset.tool||node.dataset.mark,node)
  originalTools.set(work,tools)
 }
 for(const {node,anchor} of tools.values())anchor.after(node)
 work.classList.toggle('customTools',!!layout)
 for(const slot of work.querySelectorAll('[data-slot]')){
  slot.replaceChildren()
  if(!layout)continue
  for(const key of layout[slot.dataset.slot]){
   const node=tools.get(key)?.node
   if(!node)continue
   if(node.dataset.mark){
    const wrap=document.createElement('div')
    wrap.className='markActions singleMark'
    wrap.append(node)
    slot.append(wrap)
   }else slot.append(node)
  }
 }
}

function openPracticeLayout(){
 if(route==='practice'&&busy)return
 let draft=structuredClone(S.practiceLayout||defaultTools)
 let selected='submit',dragging=null
 pop('自定义布局',
  '<div id="layoutEditor"><p>拖动按钮调整位置，或选中按钮后用下方控件移动。练习、背题和模拟考试共用布局，仅显示当前可用的操作。</p>'+
  '<div class="layoutPresets" role="group" aria-label="快捷布局">'+Object.keys(toolPresets).map(name=>'<button data-preset="'+name+'">'+name+'</button>').join('')+'</div>'+
  '<div id="layoutRows"></div><div id="layoutMove"></div>'+
  '<div class="layoutFooter">'+button('恢复默认','','rotate-ccw','link resetTools')+
  button('取消','modal.close()')+primary('保存布局','','check')+'</div></div>')
 modal.classList.add('layoutDialog')
 const editor=$('#layoutEditor'),rows=$('#layoutRows'),controls=$('#layoutMove')
 const zoneOf=key=>draft.findIndex(row=>row.includes(key))
 function renderSelection(){
  for(const chip of rows.querySelectorAll('[data-key]'))chip.setAttribute('aria-pressed',String(chip.dataset.key===selected))
  const zone=zoneOf(selected),i=draft[zone].indexOf(selected)
  controls.innerHTML='<b aria-live="polite">'+toolNames[selected]+'</b>'+
   '<select aria-label="移动到">'+toolZones.map((name,n)=>'<option value="'+n+'" '+(n===zone?'selected':'')+'>'+name+'</option>').join('')+'</select>'+
   '<button data-shift="-1" '+(i===0?'disabled':'')+' aria-label="左移">'+icon('chevron-left',16)+'左移</button>'+
   '<button data-shift="1" '+(i===draft[zone].length-1?'disabled':'')+' aria-label="右移">右移'+icon('chevron-right',16)+'</button>'
  paint()
 }
 function renderRows(){
  for(const btn of editor.querySelectorAll('[data-preset]'))btn.setAttribute('aria-pressed',String(sameTools(draft,toolPresets[btn.dataset.preset])))
  rows.innerHTML=draft.map((row,i)=>'<div class="layoutRow" data-zone="'+i+'"><strong>'+toolZones[i]+'</strong><div class="layoutChips">'+
   (row.map(key=>'<button draggable="true" data-key="'+key+'">'+icon('grip-vertical',14)+toolNames[key]+'</button>').join('')||
    '<span>拖到这里</span>')+'</div></div>').join('')
  renderSelection()
 }
 function moveTo(zone,before){
  if(before===selected)return
  const from=draft[zoneOf(selected)]
  from.splice(from.indexOf(selected),1)
  const row=draft[zone]
  row.splice(before?row.indexOf(before):row.length,0,selected)
  renderRows()
 }
 editor.onclick=e=>{
  const btn=e.target.closest('button')
  if(!btn)return
  if(btn.dataset.key){
   selected=btn.dataset.key
   renderSelection()
  }else if(btn.dataset.preset||btn.classList.contains('resetTools')){
   draft=structuredClone(toolPresets[btn.dataset.preset]||defaultTools)
   renderRows()
  }else if(btn.dataset.shift){
   const row=draft[zoneOf(selected)],i=row.indexOf(selected),j=i+Number(btn.dataset.shift)
   if(j<0||j>=row.length)return
   ;[row[i],row[j]]=[row[j],row[i]]
   renderRows()
   const next=controls.querySelector('[data-shift="'+btn.dataset.shift+'"]')
   ;(next.disabled?rows.querySelector('[aria-pressed=true]'):next).focus({preventScroll:true})
  }
 }
 controls.onchange=e=>{
  moveTo(Number(e.target.value))
  controls.querySelector('select').focus({preventScroll:true})
 }
 rows.ondragstart=e=>{
  const chip=e.target.closest('[data-key]')
  if(!chip)return
  dragging=chip.dataset.key
  e.dataTransfer.effectAllowed='move'
  e.dataTransfer.setData('text/plain',dragging)
  chip.classList.add('dragging')
 }
 function clearDrop(){
  for(const el of rows.querySelectorAll('.dropHere,.insertHere'))el.classList.remove('dropHere','insertHere')
 }
 function dropPoint(e){
  const zone=e.target.closest('[data-zone]')
  if(!dragging||!zone)return
  e.preventDefault()
  const chip=e.target.closest('[data-key]')
  const before=chip&&e.clientX>chip.getBoundingClientRect().left+chip.offsetWidth/2?chip.nextElementSibling:chip
  return {zone,before}
 }
 rows.ondragover=e=>{
  clearDrop()
  const dest=dropPoint(e)
  if(!dest)return
  dest.zone.classList.add('dropHere')
  dest.before?.classList.add('insertHere')
 }
 rows.ondragend=()=>{
  dragging=null
  clearDrop()
  rows.querySelector('.dragging')?.classList.remove('dragging')
 }
 rows.ondrop=e=>{
  const dest=dropPoint(e)
  if(!dest)return
  selected=dragging
  rows.ondragend()
  moveTo(Number(dest.zone.dataset.zone),dest.before?.dataset.key)
 }
 editor.querySelector('.primary').onclick=async()=>{
  const layout=sameTools(draft,defaultTools)?null:draft
  editor.inert=true
  try{
   const saved=await api('practice-layout',{layout})
   S.practiceLayout=saved.layout
   if(route==='practice')applyPracticeLayout()
   if(editor.isConnected)modal.close()
   say('布局已保存')
  }finally{editor.inert=false}
 }
 renderRows()
}
