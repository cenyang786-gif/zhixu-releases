// Desktop uses the Windows typing panel. In a browser keep one recognizer
// bound to the current answer box, never to a selector on the next question.
let activeDictation=null
function voiceToolbar(){
 const help=window.chrome?.webview?'Windows 在线听写 · Win + H · 在系统面板停止':'普通话 · 浏览器可能使用在线语音服务'
 return '<div class="voiceBar"><button type="button" id="voiceButton">'+icon('mic',16)+
  '<span>语音输入</span></button><span role="status" id="voiceHint">'+help+'</span></div>'
}
function stopDictation(){
 activeDictation?.cancel()
}
function bindDictation(){
 const btn=$('#voiceButton'),hint=$('#voiceHint')
 const fields=[...$$('#answers .blank,#answers textarea')]
 let target=fields.find(field=>!field.value.trim())||fields[0]
 if(!target)return
 const idle=hint.textContent
 const label=document.createElement('span')
 if(fields.length>1){
  label.className='voiceTarget'
  btn.after(label)
 }
 function selectTarget(field){
  if(target!==field){
   stopDictation()
   hint.textContent=idle
  }
  target=field
  label.textContent='第 '+(fields.indexOf(field)+1)+' 空'
 }
 selectTarget(target)
 const fallback=/Windows/.test(navigator.userAgent)?'请在答题框内按 Win + H 听写':'请使用系统输入法的语音功能'
 const Speech=window.SpeechRecognition||window.webkitSpeechRecognition
 btn.onmousedown=e=>e.preventDefault()
 btn.onclick=async()=>{
  const text=target
  if(busy||!text.isConnected||text.matches(':disabled'))return
  if(activeDictation){
   activeDictation.finish()
   return
  }
  text.focus({preventScroll:true})
  if(text.getBoundingClientRect().bottom>innerHeight)text.scrollIntoView({block:'nearest'})
  if(window.chrome?.webview){
   btn.disabled=true
   try{
    const result=await api('voice-typing')
    if(target===text)hint.textContent=result.opened?'在系统面板点麦克风停止 · 未打开可按 Win + H':fallback
   }catch{hint.textContent=fallback}
   finally{btn.disabled=false}
   return
  }
  if(!Speech){hint.textContent=fallback;return}
  let recognition,last=0
  function reset(message){
   if(activeDictation!==session)return
   activeDictation=null
   btn.disabled=false
   btn.querySelector('span').textContent='语音输入'
   btn.classList.remove('listening')
   hint.textContent=message
  }
  const session={
   cancel(){
    reset(idle)
    try{recognition.abort()}catch{}
   },
   finish(){
    btn.disabled=true
    hint.textContent='正在完成识别…'
    try{recognition.stop()}catch{session.cancel()}
   }
  }
  activeDictation=session
  try{
   recognition=new Speech()
   recognition.lang='zh-CN'
   recognition.continuous=true
   recognition.interimResults=false
   recognition.onstart=()=>{
    if(activeDictation===session&&!btn.disabled)hint.textContent='正在听写 · 完成后点停止，再核对文字'
   }
   recognition.onresult=e=>{
    if(activeDictation!==session||!text.isConnected||busy||text.matches(':disabled'))return
    for(let i=Math.max(last,e.resultIndex);i<e.results.length;i++){
     const part=e.results[i]
     if(!part.isFinal)continue
     last=i+1
     text.setRangeText(part[0].transcript,text.selectionStart,text.selectionEnd,'end')
     text.dispatchEvent(new Event('input',{bubbles:true}))
    }
   }
   recognition.onerror=e=>{
    const msg={'not-allowed':'请允许麦克风权限','audio-capture':'未检测到麦克风',
     'no-speech':'没有听到声音，请重试','network':'语音服务连接失败'}[e.error]
    reset((msg||'语音识别不可用')+' · '+fallback)
   }
   recognition.onend=()=>reset(last?'已停止，请核对文字后提交':idle)
   btn.querySelector('span').textContent='停止听写'
   btn.classList.add('listening')
   hint.textContent='正在启动麦克风…'
   recognition.start()
  }catch{reset(fallback)}
 }
 for(const field of fields){
  field.addEventListener('focus',()=>selectTarget(field))
  field.addEventListener('blur',e=>{if(e.relatedTarget!==btn)stopDictation()})
 }
 btn.onblur=e=>{if(e.relatedTarget!==target&&!btn.disabled)stopDictation()}
}
window.addEventListener('hashchange',stopDictation)
window.addEventListener('pagehide',stopDictation)
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopDictation()})
