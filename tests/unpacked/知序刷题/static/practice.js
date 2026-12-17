const modes=['顺序全量','随机全量','错题优先全量','按条件练习','未做题目','错题重做','历史错题','收藏题目','不熟悉','重点复习','智能复习','模拟考试']
let current,saving=Promise.resolve(),busy=false,autoSave
function setup(id=0,mode=modes[0]){
 if(!S.banks.length)return upload()
 pop('开始练习',field('选择题库',names('bank',S.banks,id,'','rangeFields()'))+field('练习模式',sel('mode',modes,mode,'','rangeFields()'))+'<div id="ranges"></div><div class="actions">'+primary('开始','startRun()','play')+'</div>')
 rangeFields()
}
function rangeFields(){
 const b=Number($('#bank').value),qs=pool(b),mode=$('#mode').value,exam=mode=='模拟考试'
 $('#ranges').innerHTML=(mode.includes('全量')?'<p>本轮将包含当前题库全部 '+qs.length+' 道题，新导入的题目在下一轮加入。</p>':
 field('题型',sel('ty',unique(qs,'type'),filter.type,'全部题型'))+field('章节',sel('ch',unique(qs,'chapter'),filter.chapter,'全部章节'))+field('知识点',sel('tp',unique(qs,'topic'),filter.topic,'全部知识点'))+
 (exam?'<div class="row">'+field('题量（留空为全部）',inp('amount','','number'))+field('时长（分钟）',inp('minutes',60,'number'))+'</div>':'')+
 '<label class="row"><input type="checkbox" id="random" '+(exam?'checked':'')+'>随机排序</label>')+
 (mode=='智能复习'?tiny('包括到期的已做题和重点题。错题立即到期，连续答对后逐步延长复习间隔。'):'')+
 (S.files.some(f=>f.b==b&&!f.checked)?'<p class="warn">当前题库还有未核对的资料。请先核对原文，以免漏题或题干中含有答案。</p>':'')
}
async function startRun(){
 const val=k=>$('#'+k)?.value
 const r=await api('new',{b:Number(val('bank')),mode:val('mode'),type:val('ty'),chapter:val('ch'),topic:val('tp'),random:$('#random')?.checked,count:val('amount'),minutes:val('minutes')})
 go('practice/'+r.r)
}
async function practice(r){
 const n=targetN;targetN=undefined
 await saving
 if(route!='practice')return
 const data=await api('session',{r,n})
 if(route=='practice'&&bid==r)draw(data)
}
function readValue(){
 if($('#board'))return $('#board').dataset.used?$('#board').toDataURL():null
 if($('#long'))return $('#long').value
 if($('.blank'))return $$('.blank').map(el=>el.value)
 return $$('input[name="pick"]:checked').map(el=>el.value).join('')
}
function cache(){
 if(!current||current.result||busy||!$('#work'))return
 const value=readValue(),r=current.run.id,n=current.run.pos
 saving=saving.catch(()=>{}).then(()=>api('session',{r,n,op:'draft',value})).catch(e=>{say('草稿未保存 · '+e.message);throw e})
}
async function move(op,n){
 if(busy)return
 clearTimeout(autoSave)
 const r=current.run.id,here=current.run.pos
 const value=readValue()
 if(op=='finish'&&!confirm('确认交卷？提交后将无法继续修改。'))return
 if(!current.result&&op!='submit')cache()
 busy=true
 $('#work').inert=true
 const wait=setTimeout(()=>{if($('#wait'))$('#wait').textContent='正在批改，请稍候…'},500)
 try{
  await saving
  const data=await api('session',{r,n:n??here,op,value})
  if(route=='practice'&&bid==r){draw(data);if(n!=null)window.scrollTo(0,0)}
 }finally{
  busy=false;clearTimeout(wait)
  if($('#work'))$('#work').inert=false
  if($('#wait'))$('#wait').textContent=''
 }
}
function inputArea(q,v,locked){
 const ty=S.types.indexOf(q.type)
 if(ty<=2&&(ty==2||q.options.length)){
  const choices=ty==2?[['正确','正确'],['错误','错误']]:q.options
  return choices.map(([a,t])=>'<label class="option"><input name="pick" type="'+(ty==1?'checkbox':'radio')+'" value="'+a+'" '+(String(v).includes(a)?'checked':'')+'><span>'+esc(t)+'</span></label>').join('')
 }
 if(ty==3)return Array.from({length:q.blanks},(_,i)=>'<input class="blank" value="'+esc(v?.[i])+'" placeholder="第 '+(i+1)+' 空">').join('')
 if(ty==9)return board(locked)
 return '<textarea spellcheck="false" id="long" class="'+(ty==10?'code':'')+'" rows="'+(ty>=6?12:6)+'" placeholder="'+(ty==10?'在这里输入代码，按 Tab 缩进':'请填写你的答案')+'">'+esc(v)+'</textarea>'
}
function feedback(ref,result){
 let points=''
 if(result?.points)for(const [k,v] of Object.entries(result.points))points+='<p>'+esc(k)+' · '+esc(Array.isArray(v)?v.join('、'):v)+'</p>'
 const src=ref.source,score=result?.score
 return '<div class="feedback '+(score==null?'':score==100?'good':'bad')+'">'+
 (result?'<h3>'+(score==null?'作答已记录':score==100?'回答正确 · 100 分':score==0?'回答错误 · 0 分':'部分正确 · '+score+' 分')+'</h3>'+tiny(esc(result.note))+
 (result.checks?.map((ok,i)=>tag('第 '+(i+1)+' 空 '+(ok?'✓':'×'),ok?'green':'red')).join('')||'')+points:'')+
 '<h3>'+(src?'原文标准答案':ref.status)+'</h3><pre>'+esc(ref.answer)+'</pre>'+(ref.image?'<img class="original" src="'+ref.image+'">':'')+
 (ref.analysis?'<pre>'+esc(ref.analysis)+'</pre>':'')+(src?link(esc(file(src.file).name)+' · 第 '+src.page+' 页 · '+esc(src.method),'viewAnswerSource()','file-search'):'')+'</div>'
}
function viewAnswerSource(){const a=current.ref.source;source(a.file,a.page,a.answer)}
function viewStem(){
 const q=current.q
 if(!current.ref)return pop('题目原文','<pre>'+esc(q.body)+'</pre>'+(q.image?'<img class="original" src="'+q.image+'">':'')+tiny('整页可能包含答案。主动查看答案或提交后可打开原件。'))
 source(q.file,q.page,q.body)
}
function examReport(nav){
 const graded=nav.filter(i=>i.score!=null),wrong=graded.filter(i=>i.score<100),sum=rows=>rows.reduce((a,x)=>a+x.score,0)
 const total=graded.length?Math.round(sum(graded)/graded.length)+' / 100':'暂无可评分题目'
 return card('考试报告','<h2>'+total+'</h2><p>正确率 '+pct(graded.length-wrong.length,graded.length)+'　计分 '+graded.length+' 题　未评分 '+(nav.length-graded.length)+' 题</p>'+
 unique(nav,'type').map(t=>{const items=graded.filter(i=>i.type==t);return tag(t+' '+(items.length?Math.round(sum(items)/items.length)+' 分':'未评分'))}).join('')+
 '<p>薄弱知识点 / 章节 · '+esc(unique(wrong,'topic').join('、')||'暂无')+'</p><div class="row wrap">错题 '+(wrong.map(i=>link('第 '+(i.n+1)+' 题',"move('read',"+i.n+')')).join('')||'无')+'</div>'+tiny('各题等权，未评分题不计入总分。点击题号查看作答和原文答案。'))
}
function draw(data){
 current=data
 const {run,q,nav,value,result,ref}=data,n=run.pos,total=nav.length,exam=!!run.deadline,live=exam&&!run.done
 const done=nav.filter(i=>live?i.filled:i.answered).length,marked=nav[n].marked
 clearInterval(ticker)
 main.innerHTML=head(esc(bank(run.b).name),button('返回题库','leave()','arrow-left'),tiny(run.mode+' · '+(run.done?'本轮已完成':done+' / '+total+' 题')))+
 (exam&&run.done?examReport(nav):'')+
 '<div class="study"><section id="work"><div class="row between wrap"><div class="row wrap">'+tag(q.type,'blue')+tiny('第 '+(n+1)+' / '+total+' 题　'+esc(q.chapter)+' '+esc(q.topic))+'</div><div class="row wrap">'+
 (live?button(marked?'取消标记':'待检查',"move('mark')",'flag',marked?'selected':''):button(q.fav?'已收藏':'收藏',"toggleFlag('fav')",'star',q.fav?'selected':'')+button(q.focus?'已标记不会':'标记不会',"toggleFlag('focus')",'flag',q.focus?'selected':''))+'</div></div>'+
 '<div class="stem">'+esc(q.options.length&&S.types.indexOf(q.type)<2?q.body.split(q.options[0][1])[0]:q.body)+'</div>'+
 (q.image?'<img class="original" src="'+q.image+'">':'')+
 '<fieldset '+(result?'disabled':'')+' id="answers">'+inputArea(q,value,!!result)+'</fieldset>'+
 '<div class="row between wrap space">'+(live?tiny('考试中 · 作答自动保存'):link('查看原文','viewStem()','file-search')+tag(q.status))+
 '<div class="row wrap">'+(!exam&&!ref?button('查看答案',"move('reveal')"):'')+(!exam&&!result?primary('提交答案',"move('submit')",'check'):'')+'</div></div>'+
 '<span id="wait"></span>'+(ref?feedback(ref,result):'')+
 '<div class="row between space">'+(n?button('上一题',"move('read',"+(n-1)+')','arrow-left'):'<span></span>')+
 (n<total-1?button('下一题',"move('read',"+(n+1)+')','arrow-right'):done<total?button('返回未答题',"move('read',"+nav.findIndex(i=>live?!i.filled:!i.answered)+')'):!live?button('再练一轮','setup('+run.b+',current.run.mode)','','primary'):'')+'</div>'+
 (!live?tiny(esc(file(q.file).name)+' · 第 '+q.page+' 页 · 原题号 '+esc(q.num||'未编号')):'')+
 '</section><section class="navigator"><div class="row between"><h2>答题卡</h2>'+(live?'<b id="clock"></b>':tag(run.done?'本轮完成':'进行中','blue'))+'</div><p id="count">已答 '+done+' / '+total+' · 剩余 '+(total-done)+'</p>'+progress(done,total)+
 '<div class="numbers">'+nav.map(i=>'<button class="'+((live?i.filled:i.answered)?'filled ':'')+(i.seen?'seen ':'')+(i.marked?'marked ':'')+(n==i.n?'here':'')+'" onclick="move(\'read\','+i.n+')">'+(i.n+1)+'</button>').join('')+'</div>'+tiny('蓝底已答 · 圆点已看'+(exam?' · 橙色待检查':''))+
 (live?primary('交卷',"move('finish')",'send'):'')+'</section></div>'
 if($('#board'))bindBoard(value)
 if($('#long')?.classList.contains('code'))$('#long').onkeydown=e=>{if(e.key=='Tab'){e.preventDefault();e.target.setRangeText('    ',e.target.selectionStart,e.target.selectionEnd,'end');changed()}}
 $('#answers').oninput=changed
 if(live){
  const end=Date.now()+(run.deadline-data.now)*1000
  function tick(){const s=Math.max(0,Math.ceil((end-Date.now())/1000));if($('#clock'))$('#clock').textContent=Math.floor(s/60)+':'+String(s%60).padStart(2,'0')
   if(!s&&!busy){clearInterval(ticker);move('read')}}
  ticker=setInterval(tick,500);tick()
 }
 paint()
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
async function toggleFlag(k){await api('flag',{id:current.q.id,k});await move('read')}
async function leave(){clearTimeout(autoSave);cache();await saving;go('bank/'+current.run.b)}
function board(locked){
 return '<div class="row wrap">'+(locked?'':sel('tool',['自由绘制','直线','箭头','矩形','圆形','文字标注'])+button('撤销','undo()','undo')+button('清空','erase()','trash'))+'</div><canvas id="board" width="900" height="540"></canvas>'
}
let stack=[],canvas,ctx
function snapshot(){return [ctx.getImageData(0,0,900,540),canvas.dataset.used||'']}
function restore([img,used]){ctx.putImageData(img,0,0);canvas.dataset.used=used}
function undo(){if(stack.length){restore(stack.pop());changed()}}
function erase(){stack.push(snapshot());ctx.fillStyle='white';ctx.fillRect(0,0,900,540);canvas.dataset.used='';changed()}
function bindBoard(v){
 stack=[];canvas=$('#board');ctx=canvas.getContext('2d')
 ctx.fillStyle='white';ctx.fillRect(0,0,900,540);ctx.strokeStyle=ctx.fillStyle='#1d2a40';ctx.lineWidth=3;ctx.lineCap='round';ctx.font='23px sans-serif'
 if(v){const image=new Image(),c=ctx;image.onload=()=>c.drawImage(image,0,0);image.src=v;canvas.dataset.used='1'}
 if(current.result)return
 let active=false,x,y,tool
 function pos(e){const box=canvas.getBoundingClientRect();return [(e.clientX-box.left)*900/box.width,(e.clientY-box.top)*540/box.height]}
 canvas.onpointerdown=e=>{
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

