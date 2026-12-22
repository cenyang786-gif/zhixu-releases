const aiDrawer=$('#aiDrawer'),aiFeed=$('#aiFeed'),aiInput=$('#aiInput'),aiForm=$('#aiComposer')
const aiStatus=$('#aiStatus'),aiContext=$('#aiContext')
const aiTools=$('#aiTools'),aiRefresh=$('#aiRefresh')
let activeChat=null

function solveButton(){
 return '<button class="aiSolve" aria-haspopup="dialog" title="优先读取本地解析；首次解题将本题、参考答案及已提交的作答发给已连接的模型" onclick="openAssistant(current)">'+icon('sparkles',16)+'AI 解题</button>'
}
function retainTutor(previous,next){
 if(!previous?.tutor||previous.run.id!==next.run.id||previous.q.id!==next.q.id)return
 if((next.ref&&previous.tutor.scope.signature!==next.q.tutor_signature)||
    JSON.stringify(previous.q.display_options)!==JSON.stringify(next.q.display_options)||
    !!previous.result!==!!next.result)return
 next.tutor=previous.tutor
}
function openAssistant(item=null){
 if(aiDrawer.open||item&&!item.ref)return
 document.body.classList.remove('menu')
 const {q,run}=item||{}
 // Retain an in-flight explanation while the same question is still displayed.
 const chat=item?.tutor||{scope:item?{r:run.id,q:q.id,signature:q.tutor_signature}:{},explanation:'',turns:[],draft:''}
 if(item)item.tutor=chat
 activeChat=chat
 $('#aiTitle').textContent=item?'AI 解题':'AI 助手'
 aiContext.hidden=!item
 aiContext.open=false
 if(item){
  const choices=S.types.slice(0,2).includes(q.type)&&q.options.length
  const stem=choices?q.stem:q.body
  aiContext.querySelector('summary').textContent=`第 ${run.pos+1} 题 · ${q.type}　${stem}`
  aiContext.querySelector('div').textContent=choices?[stem,...(q.display_options||q.options).map(row=>row[1])].join('\n'):stem
 }else{
  aiContext.querySelector('summary').textContent=''
  aiContext.querySelector('div').textContent=''
 }
 aiInput.placeholder=item?'继续追问这道题…':'输入你想了解的问题…'
 aiInput.value=chat.draft
 aiFeed.replaceChildren()
 if(chat.explanation)appendChat('assistant',chat.explanation,true)
 for(const turn of chat.turns){
  appendChat('user',turn.question)
  appendChat('assistant',turn.answer,false,turn.sources)
 }
 if(chat.pending&&chat.message)appendChat('user',chat.message)
 updateComposer()
 aiDrawer.showModal()
 aiFeed.scrollTop=0
 if(item&&!chat.explanation&&!chat.stale&&!chat.error&&!chat.pending){
  sendChat('')
 }
}
function appendChat(role,text,solution=false,sources=[]){
 const entry=document.createElement('div')
 entry.className='aiMessage '+role+(solution?' solution':'')
 entry.setAttribute('aria-label',role==='user'?'你':'AI 助手')
 if(solution){
  for(const line of text.split(/\r?\n/)){
   if(/^(正确答案|考查知识点|解题步骤|选项分析|知识拓展|错因分析)[：:]?$/.test(line.trim())){
    const title=document.createElement('h3')
    title.textContent=line.trim()
    entry.append(title)
   }else entry.append(line+'\n')
  }
 }else entry.textContent=text
 if(sources.length){
  const links=document.createElement('div')
  links.className='aiSources'
  links.append('搜索来源')
  for(const [i,source] of sources.entries()){
   const a=document.createElement('a')
   a.href=source.url
   if(a.protocol!=='https:')continue
   a.rel='noopener noreferrer'
   a.target='_blank'
   a.textContent=(i+1)+'. '+source.title+' · '+a.hostname
   links.append(a)
  }
  entry.append(links)
 }
 aiFeed.append(entry)
 aiFeed.scrollTop=solution?0:role==='user'?aiFeed.scrollHeight:entry.offsetTop-aiFeed.offsetTop-16
}
function updateComposer(){
 const chat=activeChat
 aiTools.hidden=!chat.explanation&&!chat.stale
 $('#aiSource').textContent=chat.stale?'原解析已过期':chat.cached?'本地解析':'已保存到本地'
 aiRefresh.disabled=!!chat.pending||!S.remote
 aiForm.hidden=!S.remote
 aiForm.classList.toggle('chooseOnly',!!chat.stale||!!chat.scope.q&&!chat.explanation)
 renderAssistantControls(chat)
 aiForm.querySelector('[type=submit]').disabled=chat.pending||!aiInput.value.trim()
 aiStatus.replaceChildren()
 if(chat.pending)aiStatus.textContent=chat.message?(chat.web?'正在联网搜索并回答…':'正在回答…'):chat.refresh?'正在重新解析…':'正在读取或生成解析…'
 else if(!S.remote){
  aiStatus.innerHTML=(chat.stale?'题目已修改，原解析已过期。':'')+'请先连接模型，再'+(chat.explanation?'追问或重新解析。':'使用 AI 助手。')+button('去连接 AI',"aiDrawer.close();go('ai')",'unplug')
  paint()
 }else if(chat.error){
  aiStatus.textContent=chat.error
  const retry=document.createElement('button')
  retry.textContent='重试'
  retry.onclick=()=>sendChat(chat.message,chat.refresh)
  aiStatus.append(retry)
 }else if(chat.stale)aiStatus.textContent='题目或参考答案已修改，请重新解析。'
}
aiRefresh.onclick=async()=>{
 if(await askUser('将再次调用模型，可能产生费用。成功后替换本题解析并清除临时追问，继续吗？','重新解析'))sendChat('',true)
}
async function sendChat(message,refresh=false){
 const chat=activeChat
 if(!chat||chat.pending||(!S.remote&&(message||refresh))||(!message&&!chat.scope.q)||
    (message&&chat.scope.q&&!chat.explanation))return
 chat.web=!!message&&!!chat.web
 const options={provider:assistantChoice.provider,model:assistantChoice.profile.model,effort:assistantChoice.effort,web:chat.web}
 chat.pending=true
 chat.refresh=refresh
 chat.error=''
 chat.message=message
 if(aiInput.value.trim()===message)chat.draft=aiInput.value=''
 if(message)appendChat('user',message)
 updateComposer()
 if(!aiForm.hidden&&!aiForm.classList.contains('chooseOnly'))aiInput.focus()
 try{
  // The context window limits what is sent, not what the reader can scroll back to.
  const {answer,cached,stale,sources}=await api('ai-chat',{...chat.scope,message,refresh,options,turns:message?chat.turns.filter(t=>t.provider===options.provider).slice(-12).map(({question,answer})=>({question,answer})):[]})
  if(stale){chat.stale=true;return}
  if(message){chat.turns.push({provider:options.provider,question:message,answer,sources});chat.web=false}
  else{
   Object.assign(chat,{explanation:answer,cached,stale:false,turns:[]})
   if(activeChat===chat)aiFeed.replaceChildren()
  }
  if(activeChat===chat)appendChat('assistant',answer,!message,sources)
 }catch(error){
  chat.error=error.message
  if(message&&!chat.draft)chat.draft=message
  if(activeChat===chat){
   if(message)aiFeed.lastElementChild?.remove()
   aiInput.value=chat.draft
  }
 }finally{
  chat.pending=false
  if(activeChat===chat){
   updateComposer()
   if(!message&&aiDrawer.open&&!aiForm.hidden&&aiDrawer.matches(':focus-within')&&
      (document.activeElement===aiDrawer||document.activeElement===aiDrawer.querySelector('.aiTop button')))aiInput.focus()
  }
 }
}
aiInput.oninput=()=>{
 activeChat.draft=aiInput.value
 aiForm.querySelector('[type=submit]').disabled=activeChat.pending||!aiInput.value.trim()
}
aiInput.onkeydown=e=>{
 if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
  e.preventDefault()
  if(!e.repeat)aiForm.requestSubmit()
 }
}
aiForm.onsubmit=e=>{
 e.preventDefault()
 const text=aiInput.value.trim()
 if(text)sendChat(text)
}
aiDrawer.addEventListener('close',()=>{
 if(aiDrawer.open)return
 aiPicker.close()
 if(activeChat)activeChat.web=false
 activeChat=null
 aiFeed.replaceChildren()
 aiStatus.replaceChildren()
 aiInput.value=''
})
aiDrawer.onclick=e=>{
 if(e.target===aiDrawer&&e.clientX<aiDrawer.getBoundingClientRect().left)aiDrawer.close()
}
window.addEventListener('hashchange',()=>{
 aiDrawer.close()
 if(current)delete current.tutor
})
