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

// Animate only the newly submitted answer. Rereading a question stays quiet.
function animateVerdict(){
 const {result,run}=current
 const row=$('#work .feedback .verdict')
 if(!row||!result||run.deadline)return
 const target=$('#work .feedback .pickCompare')||row
 // Keep the options on screen when bringing a long question's verdict into view.
 if(row.getBoundingClientRect().top<92)row.scrollIntoView({block:'center'})
 else if(target.getBoundingClientRect().bottom>innerHeight-60)
  target.scrollIntoView({block:'end'})
 if(result.score==null||matchMedia('(prefers-reduced-motion: reduce)').matches)return
 if(result.score===100){
  const burst=document.createElement('div')
  burst.className='victoryBurst'
  burst.setAttribute('aria-hidden','true')
  // Fan out above and below the title, leaving the lettering unobstructed.
  for(let i=0;i<24;i++){
   const piece=document.createElement('i')
   const x=i<6?-30+i*8:20+(i-6)*12
   const y=(i%2?1:-1)*(i<6?17+(i%3)*5:21+(i*7)%11)
   piece.style.setProperty('--x',x+'px')
   piece.style.setProperty('--y',y+'px')
   piece.style.setProperty('--turn',(i%2?1:-1)*(90+i*17)+'deg')
   piece.style.animationDelay=(110+i*12)+'ms'
   burst.append(piece)
  }
  row.append(burst)
  burst.lastChild.onanimationend=()=>burst.remove()
 }
 $('#work').classList.add('justGraded')
}
