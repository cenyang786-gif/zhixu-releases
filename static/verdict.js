let flashTimer
function dismissFlash(){
 clearTimeout(flashTimer)
 $('#answerFlash')?.remove()
}
window.addEventListener('hashchange',dismissFlash)

function markAnswerOptions(){
 const {result,ref,run}=current
 if(result.score==null||!ref?.letters||ref.status!=='已确认'||(run.deadline&&!run.done))return
 const picks=$$('#answers input[name=pick]')
 if(!picks.length)return
 const mine=[],right=[],extra=[],missing=[]
 // value is the original key for grading. Only display the current screen key.
 for(const pick of picks){
  const valid=ref.letters.includes(pick.value),key=pick.dataset.letter
  if(valid)right.push(key)
  if(pick.checked)mine.push(key)
  if(!valid&&!pick.checked)continue
  const option=pick.closest('.option')
  option.dataset.grade=valid?(pick.checked?'hit':'miss'):'wrong'
  option.dataset.marking=valid?(pick.checked?'✓ 选对':pick.type==='radio'?'✓ 正确答案':'漏选'):'✕ 错选'
  pick.setAttribute('aria-description',option.dataset.marking)
  if(valid&&!pick.checked)missing.push(key)
  if(!valid&&pick.checked)extra.push(key)
 }
 if(!right.length||result.score===100)return
 const summary=document.createElement('div')
 summary.className='pickCompare'
 function part(caption,values,style){
  const item=document.createElement('div')
  item.className=style
  const value=document.createElement('b')
  value.textContent=values.join('、')||'未选'
  item.append(caption,value)
  summary.append(item)
 }
 part('你的选择',mine,'userChoice')
 part('正确答案',right,'rightChoice')
 if(picks[0].type==='checkbox'){
  if(extra.length)part('错选',extra,'userChoice')
  if(missing.length)part('漏选',missing,'missedChoice')
 }
 $('.feedback .verdict')?.after(summary)
}
function showVerdictFlash(){
 const {result,run,q}=current
 const verdictRow=$('.feedback .verdict')
 if(!verdictRow||!result||run.deadline)return
 const summary=$('.feedback .pickCompare')
 const target=summary||verdictRow
 if(target.getBoundingClientRect().bottom>innerHeight-18||verdictRow.getBoundingClientRect().top<92){
  verdictRow.scrollIntoView({block:'center'})
 }
 if(result.score==null)return
 const v=verdict(result.score),good=result.score===100
 $('#work').classList.add('justGraded')
 const flash=document.createElement('div')
 flash.id='answerFlash'
 flash.className=v.style
 const note=good?(q.streak>1?'已连续答对本题 '+q.streak+' 次':'答对了，继续保持！'):'请对照下方标准答案'
 flash.innerHTML='<div class="flashIcon" aria-hidden="true">'+icon(v.symbol,29)+'</div>'+
  '<div class="flashBody"><strong>'+v.title+'</strong></div>'+
  '<button class="plain" aria-label="关闭答题提示" onclick="dismissFlash()">'+icon('x',17)+'</button>'
 const body=flash.querySelector('.flashBody')
 if(summary)body.append(summary.cloneNode(true))
 else body.insertAdjacentHTML('beforeend','<div>'+esc(note)+'</div>')
 document.body.append(flash)
 paint()
 flashTimer=setTimeout(dismissFlash,good?1650:3800)
}
