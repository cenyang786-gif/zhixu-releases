"""文件级学科识别。先读课程名，再看文档内容，不根据同一批的其他文件强制归类。"""
import re
import unicodedata
from pathlib import Path

UNKNOWN='未分类'
COURSES='''软件体系结构 软件工程 虚拟化 计算机网络 数据结构 操作系统 计算机组成原理 数据库原理 计算机科学导论 离散数学 编译原理 算法设计 网络安全 人工智能 机器学习 深度学习 云计算 高等数学 线性代数 概率论与数理统计 数学分析 大学物理 大学英语 工程数学 计算机基础 数据通信 数字电路 模拟电路 嵌入式系统 管理学 会计学 微观经济学 宏观经济学 经济学 教育学 教育心理学 心理学 中国近现代史纲要 思想道德与法治 马克思主义基本原理 法理学 民法 刑法 语文 数学 英语 物理 化学 生物 历史 政治 地理 信息技术'''.split()
ALIASES={
 '软件体系结构':['软件架构','software architecture'],
 '软件工程':['software engineering'],
 '虚拟化':['虚拟化技术','virtualization','vmware','esxi','docker'],
 '计算机网络':['计网','computer networks'],
 '计算机组成原理':['计组'],
 '数据库原理':['数据库系统概论','数据库系统','数据库'],
 '数据结构':['data structures'],
 '操作系统':['operating systems'],
 '高等数学':['高数','微积分'],
 '线性代数':['线代'],
 '概率论与数理统计':['概率论','概率统计'],
 '马克思主义基本原理':['马原'],
 'Python程序设计':['python'],
 'Java程序设计':['java程序设计','java开发'],
 'C语言程序设计':['c语言'],
 'C++程序设计':['c++'],
}
KEYWORDS={
 '软件体系结构':['架构风格','管道过滤器','体系结构风格','架构模式','架构视图','架构设计','构件与连接件'],
 '软件工程':['软件危机','瀑布模型','可行性研究','软件生命周期','软件测试','需求分析','螺旋模型'],
 '虚拟化':['esxi','vmware','虚拟机','虚拟化','vmdk','docker','容器镜像','hypervisor'],
 '数据结构':['链表','二叉树','哈夫曼树','栈和队列','邻接矩阵','线性表','顺序表'],
 '操作系统':['进程调度','死锁','进程同步','内存管理','缺页中断','信号量','虚拟内存'],
 '计算机网络':['tcp','udp','ip地址','子网掩码','osi模型','路由协议','拥塞控制'],
 '数据库原理':['关系代数','关系模式','事务隔离','范式','主键','外键','sql'],
 '高等数学':['微积分','定积分','不定积分','求导','微分方程','函数极限'],
 '线性代数':['行列式','向量组','矩阵的秩','特征向量','特征值','齐次线性方程组'],
}
def norm(value):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',value)).casefold()

def clean(value):
    if not isinstance(value,str):raise ValueError('请输入学科名')
    name=' '.join(value.split())
    if len(name)>48 or name in ('*','全部学科','自动识别'):raise ValueError('请填写 1 至 48 个字的具体学科名')
    return name

def explicit(text,known=()):
    s=norm(text)
    aliases={norm(alias):subject for subject,aliases in ALIASES.items() for alias in aliases}
    aliases.update((norm(x),x) for x in COURSES)
    aliases.update((norm(x),x) for x in known if x and x!=UNKNOWN)
    # Prefer a specific name like 高等数学 over its suffix 数学.
    matches=[]
    for term in sorted(aliases,key=len,reverse=True):
        if term and term in s and not any(term in x for x in matches):
            matches.append(term)
    labels={aliases[x] for x in matches}
    if len(labels)==1:return labels.pop()
    if len(labels)>1:return UNKNOWN
    return ''

def title_guess(stem):
    stem=unicodedata.normalize('NFKC',stem).strip()
    if not re.search('试题|复习|习题|期末|期中|题库|真题|模拟卷|单选|多选|判断题|简答|练习|试卷|作业|考试|题目|填空|答案',stem):return ''
    prefix=re.split('试题|复习|习题|期末|期中|题库|真题|模拟卷|单选|多选|判断题|简答|练习|试卷|作业|考试|题目|填空|答案',stem)[0]
    prefix=re.sub(r'^(?:\d+[年级版_.、 -]*|第[一二三四五六七八九十\d]+章|【[^】]*】)+','',prefix)
    prefix=re.sub(r'第[一二三四五六七八九十\d]+章.*$','',prefix).strip(' -_《》()（）')
    if not 2<=len(prefix)<=24 or re.fullmatch(r'(?:大学|综合|课程|章节|历年|新版|整理|基础|参考|全部|合集|真|专项|随堂|课堂|考前|精选|模拟|练习|选择|第.{1,4}章|\d|[上下一二三四五六七八九十])+(?:资料)?',prefix):return ''
    if not re.fullmatch(r'[\w +#·&-]+',prefix):return ''
    return prefix

def infer(name,text='',known=(),cloud=False):
    stem=Path(name).stem
    label=explicit(stem,known)
    if label and label!=UNKNOWN:return label,'文件名'
    if label==UNKNOWN:return UNKNOWN,'文件名包含多门学科'
    lines=[s.strip() for s in text[:2500].splitlines() if s.strip()][:4]
    for line in lines:
        if len(line)>55 or re.match(r'^(?:第.{1,5}[章节]|[（(]?\d+[、.．）)]|[A-H][.．、]|【答案】)',line) or re.search('[？?。]',line):continue
        course=re.match(r'^(?:考试科目|科目|学科|课程名称|课程名|课程)\s*[:：]\s*([^，,；;。]{2,32})$',line)
        if course:
            raw=course[1].strip()
            return explicit(raw,known) or raw,'文档标题'
        label=explicit(line,known)
        if label and label!=UNKNOWN:return label,'文档标题'
    if text:
        data=norm(text)
        scores=sorted(((sum(norm(k) in data for k in terms),s) for s,terms in KEYWORDS.items()),reverse=True)
        if scores[0][0]>=3 and scores[0][0]>=scores[1][0]+2:
            return scores[0][1],'正文关键词'
    guess=title_guess(stem)
    if guess:return guess,'文件名推断'
    if cloud and text.strip():
        import engine
        if engine.current:
            try:
                reply=engine.ask(engine.load_prompt('classification/subject'),text[:2400],budget=300)
                value=clean(reply.get('subject',''))
                if value and value!=UNKNOWN and re.fullmatch(r'[\w +#·&-]{2,32}',value):
                    return explicit(value,known) or value,'AI 建议'
            except (ValueError,TypeError):pass
    return UNKNOWN,'待指定'

