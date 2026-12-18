// Build-time only: npm install docx@9.5.1. The installed app needs no Node runtime.
const fs=require('node:fs')
const path=require('node:path')
const {Document,Packer,Paragraph,TextRun,Table,TableRow,TableCell,WidthType,
       ShadingType,BorderStyle,HeadingLevel,Footer,AlignmentType,PageNumber,TableLayoutType}=require('docx')
const dir=path.resolve(__dirname,'../static')
const samples=JSON.parse(fs.readFileSync(path.join(dir,'template_examples.txt'),'utf8'))
const ink='142444',blue='2554BD',green='05604F',grey='4C6080'
const run=(text,color=ink,size=21,bold=false)=>new TextRun({text,font:{ascii:'Arial',eastAsia:'微软雅黑'},size,color,bold})
const widths=[1680,8226]
const border={style:BorderStyle.SINGLE,size:4,color:'DCE5F2'}
const rows=(key,value)=>{
 const answer=key==='标准答案',stem=key==='题干',type=key==='题型'
 return new TableRow({cantSplit:true,children:[key,value].map((text,i)=>new TableCell({
  width:{size:widths[i],type:WidthType.DXA},borders:{top:border,bottom:border,left:border,right:border},
  shading:{type:ShadingType.CLEAR,fill:answer?'E5F7EF':stem?'ECF3FF':i?'FFFFFF':'F5F8FC'},
  margins:{top:22,bottom:22,left:145,right:145},
  children:text.split('\n').map(line=>new Paragraph({spacing:{after:0,before:0,line:305},
   children:[run(line,answer?green:stem||type?blue:i?ink:grey,i?21:20,!i||answer||type)]}))
 }))})
}
const children=[]
samples.forEach(([type,chapter,topic,stem,options,answer,analysis],i)=>{
 if(i%2===0){
  children.push(new Paragraph({heading:HeadingLevel.HEADING_1,pageBreakBefore:i>0,spacing:{after:110,before:0},
   children:[run('知序题目模板',ink,34,true),run('      '+type+'  /  '+samples[i+1][0],blue,22,true)]}))
  for(const line of ['复制整张表即可加题，保留左侧字段名。同一文件可填写不同学科。未改动的示例不会导入。','请替换题干、标准答案和解析，章节、知识点及解析可留空。选择题可按需增减选项行，支持 A 至 H。']){
   children.push(new Paragraph({spacing:{after:45},children:[run(line,grey,19)]}))
  }
 }
 children.push(new Paragraph({spacing:{before:100,after:100},keepNext:true,
  children:[run(String(i+1).padStart(2,'0')+'    '+type,blue,23,true)]}))
 const fields=[['题型',type],['学科','计算机基础'],['章节',chapter],['知识点',topic],['题干',stem],
               ...options.map((s,j)=>['选项'+'ABCDEFGH'[j],s]),['标准答案',answer],['解析',analysis]]
 children.push(new Table({width:{size:9906,type:WidthType.DXA},layout:TableLayoutType.FIXED,columnWidths:widths,
  rows:fields.map(([k,v])=>rows(k,v))}))
})
const doc=new Document({creator:'知序刷题',title:'知序题目模板',styles:{
 default:{document:{run:{font:'Arial',size:21}}},
 paragraphStyles:[{id:'Heading1',name:'Heading 1',basedOn:'Normal',next:'Normal',quickFormat:true,
  run:{size:34,bold:true,color:ink},paragraph:{outlineLevel:0}}]
},sections:[{properties:{page:{size:{width:11906,height:16838},margin:{top:840,bottom:900,left:1000,right:1000,footer:470}}},
 footers:{default:new Footer({children:[new Paragraph({alignment:AlignmentType.RIGHT,children:[
  run('知序刷题     /     12 种题型      ·      ',grey,17),new TextRun({children:[PageNumber.CURRENT],size:17,color:grey})]})]})},children}]})
Packer.toBuffer(doc).then(bytes=>fs.writeFileSync(path.join(dir,'template_word.txt'),bytes.toString('base64').match(/.{1,100}/g).join('\n')+'\n'))
