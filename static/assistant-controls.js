// Model choices are scoped to the current interface and window. No API key enters the picker.
const aiPicker=$('#aiPicker')
const effortNames={'':'默认',off:'关闭',low:'低',medium:'中',high:'高',max:'最高'}
let assistantChoice=null
function renderAssistantControls(chat){
 const c=S.connection
 const key=JSON.stringify([c.url,c.protocol,c.model,c.configured,c.vision,c.name,c.profiles?.map(p=>[p.id,p.url,p.model,p.protocol,p.vision])])
 if(assistantChoice?.key!==key){
  assistantChoice={key,provider:'',profile:c.assistant||{model:c.configured?c.model:'',efforts:[]},effort:''}
  chat.web=false
 }
 $('#aiNotice').textContent=chat.web?'本次已开启联网搜索 · 可能额外收费':chat.scope.q?'切题后清除追问 · AI 回答仅供参考':'AI 回答仅供参考'
 const {profile,effort}=assistantChoice
 const badge=$('#aiModel'),level=$('#aiEffort'),tools=$('#aiFeatures')
 const model=S.remote&&c.configured?profile.model:''
 badge.hidden=!model
 const provider=c.profiles?.find(p=>p.id===assistantChoice.provider)
 badge.querySelector('bdi').textContent=provider?provider.name+' · '+model:model
 badge.title=model?'当前模型 · '+badge.querySelector('bdi').textContent:''
 badge.setAttribute('aria-label','选择模型 '+model)
 level.textContent='推理 '+effortNames[effort]
 level.title='推理强度 · '+effortNames[effort]
 tools.setAttribute('aria-pressed',String(!!chat.web))
 tools.title=chat.web?'本次提问已开启联网搜索':'可用功能与联网搜索'
 if(tools.dataset.web!==String(!!chat.web)){
  tools.dataset.web=String(!!chat.web)
  tools.innerHTML=icon(chat.web?'globe':'sliders-horizontal',17)
  paint()
 }
 for(const b of [badge,level,tools])b.disabled=!!chat.pending
}
const aiTriggers=[...aiForm.querySelectorAll('[aria-haspopup="dialog"]')]
let pickerAnchor
function anchorPicker(){
 if(!aiPicker.open)return
 const drawer=aiDrawer.getBoundingClientRect(),anchor=pickerAnchor.getBoundingClientRect()
 const bottom=Math.max(8,Math.round(drawer.bottom-anchor.top)+6)
 const left=Math.max(10,Math.min(anchor.left-drawer.left,aiDrawer.clientWidth-aiPicker.offsetWidth-10))
 Object.assign(aiPicker.style,{bottom:bottom+'px',left:left+'px',maxHeight:Math.max(0,aiDrawer.clientHeight-bottom-10)+'px'})
}
const pickerResize=new ResizeObserver(anchorPicker)
for(const node of [aiDrawer,aiForm,aiForm.querySelector('.row')])pickerResize.observe(node)
for(const trigger of aiTriggers){
 trigger.setAttribute('aria-controls','aiPicker')
 trigger.setAttribute('aria-expanded','false')
}
function assistantPanel(title,trigger){
 if(aiPicker.open&&pickerAnchor===trigger){aiPicker.close();return}
 pickerAnchor=trigger
 for(const b of aiTriggers)b.setAttribute('aria-expanded',String(b===trigger))
 aiPicker.innerHTML='<div class="row between"><h3 id="aiPickerTitle">'+title+'</h3>'+button('','aiPicker.close()','x','plain')+'</div><div class="aiOptions"></div>'
 aiPicker.querySelector('button').setAttribute('aria-label','关闭设置')
 paint()
 if(!aiPicker.open)aiPicker.show()
 anchorPicker()
 aiPicker.scrollTop=0
 aiPicker.querySelector('button').focus({preventScroll:true})
 return aiPicker.querySelector('.aiOptions')
}
function optionButton(label,on,action){
 const b=document.createElement('button')
 b.type='button'
 b.className='aiOption'
 b.setAttribute('aria-pressed',String(on))
 b.textContent=label
 b.onclick=action
 return b
}
function applyChoice(){
 activeChat.web=false
 aiPicker.close()
 renderAssistantControls(activeChat)
}
$('#aiModel').onclick=async event=>{
 const defaults=S.connection,choice=assistantChoice
 const body=assistantPanel('选择模型',event.currentTarget)
 if(!body)return
 const providers=[{...defaults,id:'',name:'默认 · '+(defaults.name||new URL(defaults.url).host)},...(defaults.profiles||[])]
 body.innerHTML=(providers.length>1?'<select aria-label="选择供应商" id="aiProvider">'+providers.map(p=>
  '<option value="'+esc(p.id)+'" '+(choice.provider===p.id?'selected':'')+'>'+esc(p.name)+'</option>').join('')+'</select>':'')+
  '<input type="search"  maxlength="200" placeholder="搜索模型或输入模型 ID" aria-label="搜索模型或输入模型 ID">'+
  '<small></small><div class="aiModels"></div><small class="aiPickerNote"></small><small>只切换本窗口的 AI 助手与解题模型，导入和批改不变。</small>'
 const search=body.querySelector('input'),list=body.querySelector('.aiModels'),note=body.querySelector('.aiPickerNote')
 const selector=body.querySelector('select')
 let c,ids
 search.focus()
 async function choose(model){
  if(c.id===choice.provider&&model===choice.profile.model)return aiPicker.close()
  try{
   body.inert=true
   const profile=await api('assistant-options',{model,provider:c.id})
   if(!body.isConnected||!aiPicker.open)return
   choice.provider=c.id
   choice.profile=profile
   choice.effort=''
   applyChoice()
  }catch(e){note.textContent=e.message}
  finally{body.inert=false}
 }
 function show(){
  const query=search.value.trim()
  list.replaceChildren()
  for(const name of [...new Set(ids)].filter(x=>x.toLowerCase().includes(query.toLowerCase()))){
   const btn=optionButton(name,c.id===choice.provider&&name===choice.profile.model,()=>choose(name))
   if(name===c.model)btn.title='连接 AI 中保存的模型'
   list.append(btn)
  }
  if(query&&!ids.includes(query))list.append(optionButton('使用 ID「'+query+'」',false,()=>choose(query)))
 }
 search.oninput=show
 search.onkeydown=e=>{
  if(e.key==='Enter'&&!e.isComposing){e.preventDefault();list.firstElementChild?.click()}
  if(e.key==='ArrowDown'){e.preventDefault();list.firstElementChild?.focus()}
 }
 async function loadModels(){
  const target=providers.find(p=>p.id===(selector?.value||''))
  c=target
  search.value=''
  ids=choice.provider===c.id?[choice.profile.model,c.model]:[c.model]
  body.querySelector('small').textContent=new URL(c.url).host
  show()
  note.textContent='正在获取当前接口的模型…'
  try{
   const reply=await api('connection',{action:'models',protocol:c.protocol,url:c.url,provider:c.id})
   if(target!==c||!body.isConnected)return
   ids=ids.concat(reply.models.filter(x=>x.length<=200))
   note.textContent='列表来自当前接口，实际可用性以服务商权限为准。'
   show()
  }catch(e){if(target===c)note.textContent=e.message+'，可手动输入模型 ID。'}
 }
 if(selector){
  selector.onchange=()=>{
   const next=providers.find(p=>p.id===selector.value)
   if(!next.assistant){note.textContent='请重启知序以启用供应商切换。';selector.value=choice.provider;return}
   Object.assign(choice,{provider:next.id,profile:next.assistant,effort:''})
   activeChat.web=false
   renderAssistantControls(activeChat)
   loadModels()
  }
  body.lastElementChild.textContent='切换供应商会立即启用其默认模型，仅影响本窗口的助手与解题。不会转发其他供应商的追问记录。'
 }
 await loadModels()
}
$('#aiEffort').onclick=event=>{
 const {profile,effort}=assistantChoice
 const body=assistantPanel('推理强度',event.currentTarget)
 if(!body)return
 for(const id of ['',...profile.efforts]){
  body.append(optionButton(effortNames[id],effort===id,()=>{
   assistantChoice.effort=id
   aiPicker.close()
   renderAssistantControls(activeChat)
  }))
 }
 const help=document.createElement('small')
 help.textContent=profile.efforts.length?'用于后续问答和重新解析。强度越高，可能等待更久、消耗更多额度。':'未确认该模型支持调整推理强度，使用接口默认设置。'
 body.append(help)
}
$('#aiFeatures').onclick=event=>{
 const {profile}=assistantChoice,chat=activeChat
 const body=assistantPanel('可用功能',event.currentTarget)
 if(!body)return
 for(const [name,value] of [['文字问答','可用'],['连续追问','最近 12 轮'],['错因分析','提交后 AI 解题'],['题目图片识别',profile.vision?'已开启':'未开启或不支持']]){
  const line=document.createElement('div')
  line.className='aiAbility'
  line.textContent=name
  const state=document.createElement('small')
  state.textContent=value
  line.append(state)
  body.append(line)
 }
 const web=optionButton(chat.web?'联网搜索 · 已开启':'联网搜索 · 关闭',chat.web,()=>{
  chat.web=!chat.web
  aiPicker.close()
  renderAssistantControls(chat)
  aiInput.focus()
 })
 web.disabled=!profile.search||aiForm.classList.contains('chooseOnly')
 const help=document.createElement('small')
 help.textContent=!profile.search?'当前接口暂未接入联网搜索。':web.disabled?'首次解析完成后可联网追问。':
  '只对下一次提问生效。会向当前服务商发送搜索内容，可能额外收费。请勿输入隐私信息。'
 body.append(web,help)
}
aiPicker.addEventListener('close',()=>{
 if(!aiPicker.open)pickerAnchor?.setAttribute('aria-expanded','false')
})
function dismissPicker(e){
 if(aiPicker.open&&!aiPicker.contains(e.target)&&!aiTriggers.some(b=>b.contains(e.target)))aiPicker.close()
}
aiDrawer.addEventListener('pointerdown',dismissPicker,true)
aiDrawer.addEventListener('focusin',dismissPicker)
document.addEventListener('keydown',e=>{
 if(aiPicker.open&&e.key==='Escape'&&!e.isComposing){
  e.preventDefault()
  e.stopPropagation()
  aiPicker.close()
  pickerAnchor.focus({preventScroll:true})
 }
},true)
