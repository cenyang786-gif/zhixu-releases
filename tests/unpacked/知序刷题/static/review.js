let currentReport,editing,rects={},selectedPage
const sourceLink=id=>'<a class="btn" download href="/source/'+id+'">'+icon('download')+'下载原件</a>'
async function report(id){
 const f=file(id)
 if(!f)return go('banks')
 const r=await api('report',{f:id})
 currentReport=r
 const qs=S.questions.filter(q=>q.file==id),count=qs.length,pendingRows=qs.filter(q=>q.review||q.status=='答案待确认')
 const title=head('导入报告',button('回到题库',"go('bank/"+f.b+"')",'arrow-left')+sourceLink(id),tiny(esc(f.name)))
 if(pending(f)){main.innerHTML=title+card('正在处理',esc(f.state));paint();poll=setTimeout(()=>render(true),1800);return}
 if(r.error){main.innerHTML=title+card('解析失败',esc(r.error),button('重试','retry()'));paint();return}
 const diff=r.detected-count
 main.innerHTML=title+metrics([['scan-text','识别候选',r.detected,'编号行 '+r.numbered+' · AI 建议 '+r.ai],['list-checks','已提取',count,'已分类 '+qs.filter(q=>q.type).length+' 题','green'],['link','已匹配',qs.filter(q=>q.status=='已确认').length,'暂无答案 '+qs.filter(q=>q.status=='暂无标准答案').length+' 题','violet'],['circle-alert','待确认',pendingRows.length,'AI 失败 '+r.failed+' 段 · 读取异常或空页 '+r.issues.filter(x=>x[1].includes('空页')).length,'orange']])+
 card('完整性核对', '<p>'+tag(f.checked?'已核对 · 导入完成':'待核对',f.checked?'green':'orange')+'　共 '+f.total+' 页，'+(diff>0?'比识别候选少 '+diff+' 题':diff<0?'已补录 '+(-diff)+' 题':'候选与提取数一致')+'。候选数无法证明没有漏题，请逐页检查原件。</p><div class="row wrap">'+S.types.map(t=>tag(t+' '+qs.filter(q=>q.type==t).length)).join('')+'</div>'+
 (r.issues.length?'<details><summary>待核对片段与页面提示 · '+r.issues.length+'</summary>'+r.issues.map(([p,s])=>'<p>'+link('第 '+p+' 页','source('+id+','+p+')')+' '+esc(s)+'</p>').join('')+'</details>':'')+
 (r.keys.length?'<details><summary>独立答案与匹配情况 · '+r.keys.length+'</summary>'+r.keys.map(a=>'<p>'+link('第 '+a.page+' 页','source('+id+','+a.page+')')+'题号 '+esc(a.num)+' · 对应 '+a.count+' 题　'+esc(a.answer)+'</p>').join('')+'</details>':'')+
 (r.excluded?.length?'<details><summary>已排除的片段</summary>'+r.excluded.map(x=>'<p>'+esc(x.body)+'</p>').join('')+'</details>':'')+
 (!f.checked?'<div class="actions">'+field('核对原件后填写实际题数',inp('actual','','number'))+primary('确认已逐页核对','checkFile()','check')+'</div>':''),button('查看原文','source('+id+',1)','file-search'))+
 card('题目与答案',qs.sort((a,b)=>pendingRows.includes(b)-pendingRows.includes(a)).map(q=>'<div class="list"><div class="grow">'+tiny('第 '+q.page+' 页 · '+q.type+' · '+(q.review?'题目待确认 · ':'')+q.status)+'<div class="excerpt">'+esc(q.body||'图形题')+'</div></div>'+button('核对','edit('+q.id+')')+'</div>').join('')||empty('没有自动识别的题目，可从原文补录'),primary('从原文补录','edit()','plus'))
 paint()
}
async function retry(){await api('retry',{f:bid});render(true)}
async function checkFile(){
 const count=$('#actual').value
 if(!count)return say('请填写实际题数')
 await api('check',{f:bid,count});render(true)
}
async function source(f,p,match=''){
 const pg=await api('page',{f,p})
 const key=match.split('\n')[0].trim(),i=key?pg.txt.indexOf(key):-1
 const text=i<0?esc(pg.txt):esc(pg.txt.slice(0,i))+'<mark>'+esc(key)+'</mark>'+esc(pg.txt.slice(i+key.length))
 pop('原文 · '+esc(file(f).name),'<div class="actions">'+(p>1?button('上一页','source('+f+','+(p-1)+')'):'')+tiny(p+' / '+file(f).total+' 页 · '+esc(pg.mode))+(p<file(f).total?button('下一页','source('+f+','+(p+1)+')'):'')+sourceLink(f)+'</div><pre>'+text+'</pre>'+(pg.visual?'<img class="original" src="/source/'+f+'?p='+p+'">':''),true)
 modal.querySelector('mark')?.scrollIntoView({block:'center'})
}
async function edit(id){
 const q=id?await api('detail',{id}):{file:bid,page:1,type:S.types[11],candidates:[]}
 editing={...q,id}
 rects={crop:q.crop,acrop:q.source?.crop}
 const src=q.source||q
 pop(id?'核对原文':'补录原题','<div class="split"><div><div class="row">'+names('srcfile',S.files.filter(x=>x.b==file(bid).b&&x.total),bid,'','loadPage(1)')+button('','loadPage(selectedPage.p-1)','chevron-left')+button('','loadPage(selectedPage.p+1)','chevron-right')+'</div><div id="raw"></div></div><div>'+
 '<div class="row">'+field('原题号',inp('num',q.num))+field('题型',sel('kind',S.types,q.type))+'</div><div class="row">'+field('章节',inp('chap',q.chapter))+field('知识点',inp('topic',q.topic))+'</div>'+
 field('原题 · 第 <span id="qp">'+q.page+'</span> 页','<textarea id="body" rows="5" readonly>'+esc(q.body)+'</textarea>')+
 '<div class="row wrap">'+link('选区作为原题',"chooseText('body')")+link('框选题图',"chooseCrop('crop')")+link('清除题图',"clearCrop('crop')")+'</div><div id="crop"></div>'+
 (q.candidates.length?'<h3>候选答案</h3>'+q.candidates.map((a,i)=>button(esc(file(a.file).name)+' · 第 '+a.page+' 页 · '+esc(a.answer),'candidate('+i+')','','candidate')).join(''):'')+
 field('标准答案 · <span id="ap" data-file="'+src.file+'" data-page="'+src.page+'">'+esc(file(src.file).name)+' 第 '+src.page+' 页</span>','<textarea readonly id="ans" rows="3">'+esc(q.answer)+'</textarea>')+
 '<div class="row wrap">'+link('选区作为答案',"chooseText('ans')")+link('框选答案图',"chooseCrop('acrop')")+link('暂无答案','noAnswer()')+'</div><div id="acrop"></div>'+
 field('原文解析','<textarea readonly id="explain">'+esc(q.analysis)+'</textarea>')+link('选区作为解析',"chooseText('explain')")+'</div></div>'+
 '<div id="aiSuggestion"></div><div class="actions">'+(id?button('排除非题目','dismissQuestion()','','danger')+(S.remote?button('AI 辅助核对','suggest(this)','sparkles'):button('连接 AI',"go('ai')",'unplug')):'')+primary('确认并保存','saveReview()','check')+'</div>',true)
 await loadPage(q.page)
 showRects()
}
async function suggest(btn){
 const area=$('#aiSuggestion')
 btn.disabled=true
 area.textContent='正在核对原文候选…'
 try{
  const s=await api('suggest',{id:editing.id})
  if(!area.isConnected)return
  if(s.candidate!=null)candidate(s.candidate)
  $('#kind').value=s.type
  if(s.topic)$('#topic').value=s.topic
  area.textContent='建议题型为'+s.type+'。'+(s.candidate==null?'模型未选定候选答案。':'已选中第 '+(s.candidate+1)+' 个原文候选。')+'请对照原件确认后保存。'
 }catch(e){area.textContent=e.message}
 finally{btn.disabled=false}
}
async function loadPage(p){
 const f=Number($('#srcfile').value)
 if(p<1||p>file(f).total)return
 const pg=await api('page',{f,p})
 selectedPage=pg
 $('#raw').innerHTML=tiny('第 '+p+' / '+file(f).total+' 页 · 选中文字或拖动画框，再点击对应操作')+'<textarea readonly id="original" rows="14">'+esc(pg.txt)+'</textarea>'+(pg.visual?'<div class="frame"><img draggable="false" class="original" src="/source/'+f+'?p='+p+'"><div id="selection"></div></div>':'')
 const box=$('.frame')
 if(!box)return
 let start
 function pos(e){const b=box.getBoundingClientRect();return [Math.min(1,Math.max(0,(e.clientX-b.left)/b.width)),Math.min(1,Math.max(0,(e.clientY-b.top)/b.height))]}
 box.onpointerdown=e=>{start=pos(e);box.setPointerCapture(e.pointerId)}
 box.onpointermove=e=>{
  if(!start)return
  const [x,y]=pos(e),[a,b]=start
  pg.rect=[Math.min(x,a),Math.min(y,b),Math.max(x,a),Math.max(y,b)]
  $('#selection').style.cssText='left:'+pg.rect[0]*100+'%;top:'+pg.rect[1]*100+'%;width:'+Math.abs(x-a)*100+'%;height:'+Math.abs(y-b)*100+'%'
 }
 box.onpointerup=()=>start=null
}
function setSrc(f,p){const el=$('#ap');el.dataset.file=f;el.dataset.page=p;el.textContent=file(f).name+' 第 '+p+' 页'}
function noAnswer(){$('#ans').value='';$('#explain').value='';clearCrop('acrop');setSrc(bid,Number($('#qp').textContent))}
function candidate(i){const a=editing.candidates[i];noAnswer();$('#ans').value=a.answer;$('#explain').value=a.analysis;setSrc(a.file,a.page);$('#srcfile').value=a.file;loadPage(a.page)}
function chooseText(k){
 const el=$('#original'),s=el.value.slice(el.selectionStart,el.selectionEnd),{f,p}=selectedPage
 if(!s.trim())return say('请先选中原文中的文字')
 if(k=='body'){
  if(f!=bid)return say('请从当前文件选择原题')
  $('#qp').textContent=p
  clearCrop('crop')
 }else if(k=='ans'){noAnswer();setSrc(f,p)}
 else if(f!=$('#ap').dataset.file||p!=$('#ap').dataset.page)return say('解析应与答案在同一页')
 $('#'+k).value=s
}
function showRects(){for(const k of ['crop','acrop'])$('#'+k).textContent=rects[k]?'已附加原图选区':''}
function clearCrop(k){rects[k]=null;showRects()}
function chooseCrop(k){
 const {f,p,rect}=selectedPage
 if(!rect)return say('请在原图上拖出选区')
 if(k=='crop'){
  if(f!=bid)return say('请从当前文件选择原题')
  $('#qp').textContent=p
 }else {if(f!=$('#ap').dataset.file||p!=$('#ap').dataset.page)noAnswer();setSrc(f,p)}
 rects[k]=rect
 showRects()
}
async function saveReview(){
 const a=$('#ap').dataset
 await api('verify',{id:editing.id,f:bid,page:Number($('#qp').textContent),num:$('#num').value,type:$('#kind').value,body:$('#body').value,chapter:$('#chap').value,topic:$('#topic').value,af:Number(a.file),ap:Number(a.page),answer:$('#ans').value,analysis:$('#explain').value,...rects})
 modal.close();render(true)
}
async function dismissQuestion(){
 if(!confirm('确认这段不是题目？原文件和排除记录将保留。'))return
 await api('dismiss',{id:editing.id});modal.close();render(true)
}

