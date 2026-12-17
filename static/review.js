let currentReport,editing,rects={},selectedPage,reviewImg={aimage:null,aimage_data:null,preview:''}
const sourceLink=id=>'<a class="btn" download href="/source/'+id+'">'+icon('download')+'下载原件</a>'
function batchButton(files){
 const ids=files.filter(f=>f.state==='待核对').map(f=>f.id)
 return ids.length?button('一键全部核对'+(ids.length>1?' · '+ids.length+' 份':''),'batchReview(this,['+ids.join(',')+'])','list-checks','primary'):''
}
async function batchReview(btn,ids){
 btn.disabled=true
 try{
  const r=await api('batch-review',{ids})
  await render(true)
  const msg='已核对 '+r.checked+' 份资料，新增确认 '+r.confirmed+' 道题'+(r.skipped?'，跳过 '+r.skipped+' 份状态已变更的资料':'')
  if(!r.remaining.length)return say(msg)
  const list=r.remaining.map(x=>{
   const q=question(x.id)
   const where=esc(file(x.file)?.name)+(q?' · 第 '+q.page+' 页':'')
   return '<div class="list"><div class="grow">'+tiny(where)+'<div class="excerpt">'+esc(q?.body||x.reason)+'</div>'+tag(esc(x.reason),'orange')+'</div>'+
    (q?button('核对本题','edit('+q.id+')'):button('查看报告',"go('report/"+x.file+"')"))+'</div>'
  }).join('')
  pop('还有 '+r.remaining.length+' 项需要核对','<p>'+msg+'。以下项目已保留，未自动更改答案。</p>'+list)
 }finally{btn.disabled=false}
}
function reviewStatus(q){
 const label=q.review?'题目待核对':q.status
 if(!q.review&&q.status=='已确认'){
  return tag(label)+(route==='practice'&&file(q.file)?.state==='待核对'?button('待核对','edit('+q.id+')','file-search','link reviewStatus'):'')
 }
 return button(esc(label),'edit('+q.id+')','file-search','link reviewStatus')
}
async function report(id){
 const f=file(id)
 if(!f)return go('banks')
 const r={issues:[],keys:[],detected:0,failed:0,ai:0,numbered:0,...await api('report',{f:id})}
 currentReport=r
 const qs=S.questions.filter(q=>q.file==id),count=qs.length,pendingRows=qs.filter(q=>q.review||q.status=='答案待确认')
 const title=head('导入报告',button(esc(f.subject),'editSubject('+id+')','pencil','subjectEdit')+(!pending(f)?button('重新解析','reparseFile()','refresh-cw')+button('删除资料','deleteFile('+id+')','trash-2','danger'):'')+button('回到题库',"go('bank/"+f.b+"')",'arrow-left')+sourceLink(id),tiny(esc(f.name)))
 if(pending(f)){main.innerHTML=title+card('正在处理',esc(f.state));paint();poll=setTimeout(()=>render(true),1800);return}
 if(r.error){main.innerHTML=title+card('解析失败',esc(r.error),button('重试','retry()'));paint();return}
 const diff=r.detected-count
 main.innerHTML=title+metrics([['scan-text','识别候选',r.detected,'编号行 '+r.numbered+' · AI 建议 '+r.ai+(r.generated?' · 知识点出题 '+r.generated:'')],['list-checks','已提取',count,'已分类 '+qs.filter(q=>q.type).length+' 题','green'],['link','已匹配',qs.filter(q=>q.status=='已确认').length,'暂无答案 '+qs.filter(q=>q.status=='暂无标准答案').length+' 题','violet'],['circle-alert','待确认',pendingRows.length,'AI 失败 '+r.failed+' 段 · 读取异常或空页 '+r.issues.filter(x=>x[1].includes('空页')).length,'orange']])+
 card('完整性核对', '<p>'+(f.checked?tag(r.batch_checked?'已核对 · 批量核对':'已核对 · 导入完成','green'):tag('待核对','orange')+' '+batchButton([f]))+'　共 '+f.total+' 页，'+(diff>0?'比识别候选少 '+diff+' 题':diff<0?'已补录 '+(-diff)+' 题':'候选与提取数一致')+'。候选数无法证明没有漏题，请逐页检查原件。</p><div class="row wrap">'+S.types.map(t=>tag(t+' '+qs.filter(q=>q.type==t).length)).join('')+'</div>'+
 (r.issues.length?'<details><summary>待核对片段与页面提示 · '+r.issues.length+'</summary>'+r.issues.map(([p,s])=>'<p>'+link('第 '+p+' 页','source('+id+','+p+')')+' '+esc(s)+'</p>').join('')+'</details>':'')+
 (r.keys.length?'<details><summary>独立答案与匹配情况 · '+r.keys.length+'</summary>'+r.keys.map(a=>'<p>'+link('第 '+a.page+' 页','source('+id+','+a.page+')')+'题号 '+esc(a.num)+' · 对应 '+a.count+' 题　'+esc(a.answer)+'</p>').join('')+'</details>':'')+
 (r.excluded?.length?'<details><summary>已排除的片段</summary>'+r.excluded.map(x=>'<p>'+esc(x.body)+'</p>').join('')+'</details>':'')+
 (!f.checked?'<div class="actions">'+field('核对原件后填写实际题数',inp('actual','','number'))+primary('确认已逐页核对','checkFile()','check')+'</div>':''),button('查看原文','source('+id+',1)','file-search'))+
 card('题目与答案',qs.sort((a,b)=>pendingRows.includes(b)-pendingRows.includes(a)).map(q=>'<div class="list"><div class="grow">'+tiny(esc(q.subject)+' · 第 '+q.page+' 页 · '+q.type+(q.generated?' · 知识点出题':'')+' · '+(q.review?'题目待确认 · ':'')+q.status+(q.topic?' · 来源：'+esc(q.topic):''))+'<div class="excerpt">'+esc(q.body||'图形题')+'</div></div>'+button('核对','edit('+q.id+')')+'</div>').join('')||empty('没有自动识别的题目，可从原文补录'),primary('从原文补录','edit()','plus'))
 paint()
}
async function retry(){await api('retry',{f:bid});render(true)}
async function reparseFile(){
 if(!confirm('重新解析这份资料，并对纯知识点自动出题？已手动核对的题目将保留。'))return
 await api('reparse',{f:bid});render(true)
}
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
 if(route==='practice'){
  if(busy||current.run.deadline&&!current.run.done)return
  clearTimeout(autoSave)
  cache()
  await saving
 }
 const q=id?await api('detail',{id}):{file:bid,page:1,type:S.types[11],candidates:[]}
 editing={...q,id}
 const fid=q.file
 rects={crop:q.crop,acrop:q.source?.crop}
 reviewImg={aimage:q.source?.image||null,aimage_data:null,preview:q.source?.image?'/answer-image/'+q.source.image:''}
 const src=q.source||q
 pop(id?'核对原文':'补录原题','<div class="split"><div><div class="row">'+names('srcfile',S.files.filter(x=>x.b==file(fid).b&&x.total&&(x.id==fid||x.subject===(question(id)?.subject||file(fid).subject))),fid,'','loadPage(1)')+button('','loadPage(selectedPage.p-1)','chevron-left')+button('','loadPage(selectedPage.p+1)','chevron-right')+'</div><div id="raw"></div></div><div>'+
 '<div class="row">'+field('原题号',inp('num',q.num))+field('题型',sel('kind',S.types,q.type))+'</div><div class="row">'+field('章节',inp('chap',q.chapter))+field('知识点',inp('topic',q.topic))+'</div>'+
 field('原题 · 第 <span id="qp">'+q.page+'</span> 页','<textarea id="body" rows="5"'+(q.generated?'':' readonly')+'>'+esc(q.body)+'</textarea>')+
 (q.knowledge_source?field('来源知识点原文','<textarea rows="3" readonly>'+esc(q.knowledge_source)+'</textarea>'):'')+
 '<div class="row wrap">'+link('选区作为原题',"chooseText('body')")+link('框选题图',"chooseCrop('crop')")+link('清除题图',"clearCrop('crop')")+'</div><div id="crop"></div>'+
 (q.candidates.length?'<h3>候选答案</h3>'+q.candidates.map((a,i)=>button(esc(file(a.file).name)+' · 第 '+a.page+' 页 · '+esc(a.answer),'candidate('+i+')','','candidate')).join(''):'')+
 field('标准答案 · <span id="ap" data-file="'+src.file+'" data-page="'+src.page+'">'+esc(file(src.file).name)+' 第 '+src.page+' 页</span>','<textarea id="ans" rows="3" placeholder="可直接编辑自定义答案，或从左侧原文选取">'+esc(q.answer)+'</textarea>')+
 '<div class="row wrap">'+link('选区作为答案',"chooseText('ans')")+link('框选答案图',"chooseCrop('acrop')")+'<label class="link" style="margin:0;flex:none;cursor:pointer">上传答案图片<input type="file" id="reviewImgInput" accept="image/*" hidden></label>'+link('清除答案图','clearReviewImg()')+link('暂无答案','noAnswer()')+'</div><div id="acrop"></div><div id="reviewImgPreview"></div>'+
 field('原文解析 / 自定义解析','<textarea id="explain" placeholder="可直接编辑解析，或从左侧原文选取">'+esc(q.analysis)+'</textarea>')+link('选区作为解析',"chooseText('explain')")+'</div></div>'+
 '<div id="aiSuggestion"></div><div class="actions">'+(id?(route==='practice'?'':button('排除非题目','dismissQuestion()','','danger'))+(S.remote?button('AI 辅助核对','suggest(this)','sparkles'):button('连接 AI',"go('ai')",'unplug')):'')+primary(route==='practice'?'保存并返回做题':'确认并保存','saveReview()','check')+'</div>',true)
 await loadPage(q.page)
 if(!$('#original'))return
 const raw=$('#original'),key=(q.knowledge_source||q.body||'').split('\n')[0].trim()
 const at=key?raw.value.indexOf(key):-1
 if(at>=0){
  raw.focus({preventScroll:true})
  raw.setSelectionRange(at,at+key.length)
  // Mirror wrapping at the textarea's width to locate the matching line.
  const mirror=raw.cloneNode(false)
  mirror.removeAttribute('id')
  mirror.style.cssText='position:absolute;visibility:hidden;min-height:0;height:0;width:'+raw.offsetWidth+'px'
  mirror.value=raw.value.slice(0,at)
  raw.after(mirror)
  raw.scrollTop=Math.max(0,mirror.scrollHeight-raw.clientHeight/3)
  mirror.remove()
 }
 showRects()
 showReviewImg()
 $('#reviewImgInput').onchange=async e=>{
  const f=e.target.files?.[0]
  if(!f)return
  reviewImg.aimage_data=await readImageFile(f)
  reviewImg.aimage=null
  reviewImg.preview=reviewImg.aimage_data
  rects.acrop=null
  showRects();showReviewImg()
 }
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
function noAnswer(){$('#ans').value='';$('#explain').value='';clearCrop('acrop');clearReviewImg();setSrc(editing.file,Number($('#qp').textContent))}
function showReviewImg(){const box=$('#reviewImgPreview');if(box)box.innerHTML=reviewImg.preview?'<img class="original" title="点击放大查看" src="'+reviewImg.preview+'">':''}
function clearReviewImg(){reviewImg={aimage:null,aimage_data:null,preview:''};if($('#reviewImgInput'))$('#reviewImgInput').value='';showReviewImg()}
function candidate(i){const a=editing.candidates[i];noAnswer();$('#ans').value=a.answer;$('#explain').value=a.analysis;setSrc(a.file,a.page);$('#srcfile').value=a.file;loadPage(a.page)}
function chooseText(k){
 const el=$('#original'),s=el.value.slice(el.selectionStart,el.selectionEnd),{f,p}=selectedPage
 if(!s.trim())return say('请先选中原文中的文字')
 if(k=='body'){
  if(f!=editing.file)return say('请从当前文件选择原题')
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
  if(f!=editing.file)return say('请从当前文件选择原题')
  $('#qp').textContent=p
 }else {if(f!=$('#ap').dataset.file||p!=$('#ap').dataset.page)noAnswer();setSrc(f,p)}
 rects[k]=rect
 showRects()
}
async function saveReview(){
 const a=$('#ap').dataset
 await api('verify',{id:editing.id,f:editing.file,page:Number($('#qp').textContent),num:$('#num').value,type:$('#kind').value,body:$('#body').value,chapter:$('#chap').value,topic:$('#topic').value,af:Number(a.file),ap:Number(a.page),answer:$('#ans').value,analysis:$('#explain').value,custom:true,aimage:reviewImg.aimage,aimage_data:reviewImg.aimage_data,...rects})
 modal.close();await render(true)
 say('已保存核对结果')
}
async function dismissQuestion(){
 if(!confirm('确认这段不是题目？原文件和排除记录将保留。'))return
 await api('dismiss',{id:editing.id});modal.close();render(true)
}

