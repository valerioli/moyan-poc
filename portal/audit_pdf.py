"""Vector, Unicode, source-linked A4 due diligence report for the center.

generate() takes the same versioned inputs as the dashboard. No network
requests or browser rendering occur during export. Fetched references and
verification of an applicant's claims remain different data sets.
"""
from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from html import unescape
import math
import os
from pathlib import Path
import re
import threading
from urllib.parse import urlsplit

_LOCK = threading.Lock()
W,H = 595.28,841.89
L,R = 40,555
WIDTH = R-L
END = 783
INK = '#111D31'
NAVY = '#19447F'
BLUE = '#1658CE'
AQUA = '#47B8D4'
QUIET = '#49617A'
RULE = '#CDDCE8'
PALE = '#F3F7FB'
BAD = '#9E3230'
WAIT = '#8C5314'
OK = '#146853'
FONT,BOLD = 'Moyan-Body','Moyan-Strong'
SANS = 'Moyan-Extra'
_FONTS = ()


def _font_files():
    root = Path(os.environ.get('WINDIR','C:/Windows')) / 'Fonts'
    return [os.environ.get(key) or str(root / file) for key,file in (
        ('MOYAN_PDF_FONT','msyh.ttc'),('MOYAN_PDF_BOLD','msyhbd.ttc'),
        ('MOYAN_PDF_EXTRA','cambria.ttc'))]


def available():
    import importlib.util
    return bool(importlib.util.find_spec('reportlab') and Path(_font_files()[0]).is_file())


def _setup():
    global _FONTS
    if _FONTS:
        return
    if not available():
        raise RuntimeError('请安装 ReportLab 并配置支持中文的 MOYAN_PDF_FONT 字体。')
    from reportlab.pdfbase import pdfmetrics as metrics
    from reportlab.pdfbase.ttfonts import TTFont
    regular,bold,extra = _font_files()
    found = []
    for key,filename in [(FONT,regular),(BOLD,bold if Path(bold).is_file() else regular),(SANS,extra)]:
        if Path(filename).is_file():
            metrics.registerFont(TTFont(key,filename))
            found.append(key)
    _FONTS = tuple(found)


@lru_cache(maxsize=8192)
def _glyph(c,bold):
    from reportlab.pdfbase.pdfmetrics import getFont
    for key in ((BOLD,) if bold else ()) + _FONTS:
        face = getFont(key).face
        if ord(c) in face.charWidths:
            return key,face.charWidths[ord(c)]/1000
    return None,0


def _plain(value):
    if isinstance(value,list):
        return '、'.join(_plain(v) for v in value if v is not None)
    if isinstance(value,dict):
        return '  '.join(str(k)+' '+_plain(v) for k,v in value.items() if v is not None)
    s = '' if value is None else str(value)
    return re.sub(r'\s+',' ',re.sub('[\x00-\x08\x0b-\x1f\u200b-\u200f\ufeff]','',s)).strip()


_PATENT = re.compile(r'(?<![a-z0-9])(?:CN|US|EP|WO|JP)\s?(?:\d\s?){5,13}[A-Z](?:\s?\d)?(?![a-z0-9])')
_ORIGINS = {'archive':'已归档公开检索','receipt':'本机登记回执','catalog':'已验行业基准库','live':'本轮公开检索','application':'项目申报材料','missing':'依据待补'}


def _source_basis(item):
    if item.get('provenance')=='public_archive':return 'archive'
    if item.get('provenance')=='local_registry':return 'receipt'
    return 'catalog' if item.get('provenance') == 'verified_catalog' else 'live'


def _excerpt(raw):
    # Scraped snippets may end inside a form or a tag. Strip those tails
    # before pagination, while retaining comparisons such as pH < 7.
    text = unescape(_plain(raw))
    text = re.sub(r'(?is)<!--.*?(?:-->|\Z)|<(script|style|noscript|svg|form)\b.*?(?:</\1\s*>|\Z)',' ',text)
    text = re.sub(r'''(?ix)<(?:!?[a-z][\w:-]*|/[a-z][\w:-]*)(?=[\s/>]|\Z)(?:[^>"']|"[^"]*"|'[^']*')*(?:>|\Z)''',' ',text)
    text = re.sub(r'(?i)<(?:input|meta|script|style|div|span|form|a|img|html|body)\b.*$','',text)
    return _plain(text)


def _clean(value):
    s = _plain(value)
    return ''.join(c if _glyph(c,False)[0] else '[U+%04X]'%ord(c) for c in s)


def _n(v):
    if v is None:
        return '待核'
    if isinstance(v,(int,float)) and math.isfinite(v):
        return f'{v:,.4f}'.rstrip('0').rstrip('.')
    return _plain(v) or '待核'


def _url(value):
    try:
        p = urlsplit(str(value))
        if (p.scheme=='https' and p.hostname and not p.username and not p.password
                and re.match(r'^[A-Za-z0-9.-]+$',p.hostname) and not re.search(r'[\s\x00-\x1f]',value)):
            return value
    except (TypeError,ValueError):
        pass
    return ''


def _width(s,size,bold=False):
    return sum(_glyph(c,bold)[1] for c in s)*size


def _fit(s,w,size,bold=False):
    s = _clean(s)
    if _width(s,size,bold)<=w:
        return s
    left = w-_width('…',size,bold)
    for i,c in enumerate(s):
        left -= _glyph(c,bold)[1]*size
        if left <= 0:
            return s[:i].rstrip()+'…'
    return s


def _wrap(value,w,size,bold=False):
    s = _clean(value)
    if not s:return []
    closing = '，。；：！？)]）】」》，％%,.!?'
    opening = '《（【「[('
    lines=[]
    protected=[m.span() for m in _PATENT.finditer(s)]
    protected.extend(m.span() for m in re.finditer(r'[<>≤≥±+−-]?\d+(?:\.\d+)?(?:%|％| ?(?:k?Pa|小时|元/㎡))',s))
    start=0
    while start<len(s):
        stop = start
        width=0
        preferred=None
        while stop<len(s):
            c=s[stop]
            width+=_glyph(c,bold)[1]*size
            if width>w and stop>start:break
            stop+=1
            if not (c.isascii() and c.isalnum()) and c not in opening:
                preferred=stop
        if stop<len(s):
            if preferred and preferred-start>(stop-start)*.55:
                stop=preferred
            if s[stop] in closing and stop-start>1:
                stop-=1
            if s[stop-1] in opening and stop-start>1:
                stop-=1
        for begin,end in protected:
            if start<begin<stop<end:
                stop=begin
                break
        if stop==start:stop+=1
        if s[start:stop].strip():lines.append(s[start:stop].strip())
        start=stop
    return lines


def _clip(lines,cap,w,size,bold=False):
    if len(lines)<=cap:return lines
    return lines[:cap-1]+[_fit(''.join(lines[cap-1:]),w,size,bold)]


def _rows(v):
    return [x for x in (v or []) if isinstance(x,dict)]


def _uniq(values):
    return list(dict.fromkeys(t for t in map(_plain,values) if t))


class _Writer:
    def __init__(self,project,paper,deep,pages):
        from reportlab.pdfgen.canvas import Canvas
        self.data=BytesIO()
        self.c=Canvas(self.data,pagesize=(W,H),pageCompression=1,invariant=True)
        self.project=project
        self.title=_plain(project.get('title')) or '项目复核'
        self.paper=paper
        self.deep=deep
        self.analysis=deep.get('analysis') or {}
        self.rubric=paper.get('rubric') or {}
        self.v=deep.get('verification') or {}
        self.bp=_rows(pages)
        self.n=0
        self.section=''
        self.y=0
        self.items=[]
        self.refs={}
        self.bases={}
        hashes={}
        for item in _rows(deep.get('items')) + _rows(self.analysis.get('evidence')):
            sid=str(item.get('id') or '')
            sha=item.get('sha256')
            k=sha or item.get('url') or sid
            if not k:continue
            if k not in hashes:
                hashes[k]=f'E{len(self.items)+1:02}'
                self.items.append((hashes[k],item))
            if sid:
                self.refs[sid]=hashes[k]
                self.bases[sid]=_source_basis(item)
            if item.get('url'):self.refs[item['url']]=hashes[k]
        self.c.setCreator('Moyan • Evidence desk')
        self.c.setTitle(self.title+' | 概念验证初筛与深度尽调审计底稿')
        self.c.setAuthor('膜研')
        self.c.setSubject('V3.1 / 仅供项目内部审阅')

    def text(self,x,y,value,size=10,color=INK,bold=False,align='left',width=None):
        """Top-down layout coordinates, with real embedded glyph advances."""
        from reportlab.lib.colors import HexColor
        s=_fit(value,width,size,bold) if width else _clean(value)
        if not s:return
        if align!='left':x-=_width(s,size,bold)*(1 if align=='right' else .5)
        self.c.setFillColor(HexColor(color))
        run=''
        face=None
        for c in s:
            key=_glyph(c,bold)[0]
            if key!=face and run:
                self.c.setFont(face,size)
                self.c.drawString(x,H-y,run)
                x+=_width(run,size,bold)
                run=''
            run+=c
            face=key
        if run:
            self.c.setFont(face,size)
            self.c.drawString(x,H-y,run)

    def rect(self,x,y,w,h,color):
        from reportlab.lib.colors import HexColor
        self.c.setFillColor(HexColor(color));self.c.rect(x,H-y-h,w,h,stroke=0,fill=1)

    def stroke(self,x,y,x2,y2,color=RULE,width=.6):
        from reportlab.lib.colors import HexColor
        self.c.setStrokeColor(HexColor(color));self.c.setLineWidth(width)
        self.c.line(x,H-y,x2,H-y2)

    def line(self,y,color=RULE,width=.6):
        self.stroke(L,y,R,y,color,width)

    def page(self,name=None,title=None,subtitle='',continued=False):
        from reportlab.lib.colors import HexColor
        if self.n:self.c.showPage()
        self.n+=1
        if self.n>180:raise ValueError('底稿内容过长，请拆分任务后导出。')
        if name and name!=self.section:
            self.section=name
            key='s'+str(self.n)
            self.c.bookmarkPage(key)
            self.c.addOutlineEntry(_plain(name),key,0)
        for i,color in enumerate(('#164aa1','#2c79ce','#55c5de')):
            path=self.c.beginPath()
            at=H-39+3.8*i
            path.moveTo(L,at);path.lineTo(L+9,at+4.5);path.lineTo(L+18,at)
            path.lineTo(L+9,at-4.5);path.close()
            self.c.setFillColor(HexColor(color));self.c.drawPath(path,stroke=0,fill=1)
        self.text(L+25,39,'膜研',12,INK,True)
        self.text(L+57,38,'MOYAN',8.4,NAVY,True)
        self.text(R,38,self.title,8.7,QUIET,False,'right',WIDTH-120)
        self.line(54)
        self.line(797)
        self.text(L,816,'概念验证初筛与深度尽调审计底稿   /   仅供内部审阅',8.3,QUIET)
        self.text(R,816,f'{self.n:02}',10,NAVY,True,'right')
        self.text(L,79,self.section+('   /   续' if continued else ''),10,BLUE,True)
        self.y=90
        if title:
            self.paragraph(title,18.5,25,INK,True,after=5)
        if subtitle:
            self.paragraph(subtitle,9.4,15.2,QUIET,after=7)

    def section_title(self,name,title):
        if self.y>320:
            self.page(name,title)
            return
        self.section=name
        self.line(self.y+5)
        self.y+=15
        self.paragraph(name,10,16,BLUE,True,after=6)
        self.paragraph(title,16.5,23,INK,True,after=8)

    def room(self,amount):
        if self.y+amount>END:
            self.page(continued=True)
            return True
        return False

    def heading(self,s,need=100):
        self.room(need+28)
        self.text(L,self.y+16,s,12.3,NAVY,True,width=WIDTH)
        self.y+=28

    def paragraph(self,text,size=10.2,lh=16,color=INK,bold=False,after=9,href=None):
        rows=_wrap(text,WIDTH,size,bold)
        if not rows:return
        if len(rows)*lh<=180:self.room(len(rows)*lh)
        for i,line in enumerate(rows):
            self.room(lh*min(2,len(rows)-i))
            self.text(L,self.y+size,line,size,color,bold)
            if _url(href):
                self.c.linkURL(href,(L,H-self.y-lh,L+_width(line,size,bold),H-self.y),relative=0,thickness=0)
            self.y+=lh
        self.y+=after

    def basis(self,item):
        key=item.get('basis') or self.bases.get(_plain(item.get('source')))
        return _ORIGINS.get(key,'来源待核')

    def ref(self,item,pg=None):
        if isinstance(item,dict):
            k=item.get('source') or item.get('id')
            if isinstance(k,str) and k not in self.refs and item.get('url') in self.refs:k=item['url']
            pg=item.get('page',pg)
        else:k=item
        if isinstance(k,(list,tuple)):return ' / '.join(self.ref(r) for r in k)
        name=self.refs.get(str(k))
        if not name:
            value=_plain(k)
            if value.startswith('form:'):return '申报表'
            if value.startswith('bp') or value=='BP' or (pg and not value) or any(value==p.get('id') for p in self.bp):name='BP'
            else:name='来源待核' if not value or value.startswith('src-') else value
        return name+(' · p.'+str(pg) if pg else '')

    def cell_link(self,x,y,w,h,s):
        code=re.search(r'\b(E\d{2,})\b',s)
        if not code or not 1<=int(code[1][1:])<=len(self.items):return
        self.c.linkRect('Evidence '+code[1],code[1],(x,H-y-h,x+w,H-y),relative=0,thickness=0)

    def table(self,labels,widths,rows,*,right=(),size=9.2,shade=(),note=None):
        """Repeat headers and split individual long rows, never drop table cells."""
        if not rows:return
        widths=[w*WIDTH/sum(widths) for w in widths]
        lead=size*1.54
        header_size=min(size,9.1)
        n_h=max(len(_wrap(t,w-11,header_size,True)) for t,w in zip(labels,widths))
        hh=12+n_h*13.4
        def columns():
            self.rect(L,self.y,WIDTH,hh,'#E8F0FA')
            x=L
            for j,(label,w) in enumerate(zip(labels,widths)):
                for k,line in enumerate(_wrap(label,w-11,header_size,True)):
                    self.text(x+(w-5 if j in right else 5.5),self.y+header_size+5+k*13.4,line,
                              header_size,NAVY,True,'right' if j in right else 'left')
                x+=w
            self.y+=hh
        first=True
        for i,row in enumerate(rows):
            if len(row)!=len(labels):raise ValueError('Report column mismatch')
            parts=[]
            for j,(cell,w) in enumerate(zip(row,widths)):
                if j==0 and isinstance(cell,tuple):
                    values=_wrap(cell[0],w-11,size,True)+_wrap(cell[1],w-11,size)
                else:
                    values=_wrap(cell,w-11,size,j==0)
                parts.append(values or [''])
            lines=max(map(len,parts))
            start=0
            while start<lines:
                remaining=lines-start
                prefer=remaining if remaining*lead+hh+12<END-95 else min(remaining,4)
                if self.room((hh if first else 0)+12+prefer*lead):first=True
                if first:columns();first=False
                count=min(remaining,max(1,int((END-self.y-12)//lead)))
                h=12+count*lead
                if i%2:self.rect(L,self.y,WIDTH,h,'#f6f9fc')
                x=L
                for j,(values,w) in enumerate(zip(parts,widths)):
                    label=_plain(row[j])
                    col=INK if j==0 else '#29435D'
                    if re.match(r'^E[0-9]{2,}',label):col=BLUE
                    if j in shade:
                        if any(s in label for s in ['反证','不符合','不一致','冲突']):col=BAD
                        elif any(s in label for s in ['待','未','缺','不可比']):col=WAIT
                        elif any(s in label for s in ['有依据','有外证','相符']):col=OK
                    for k,line in enumerate(values[start:start+count]):
                        self.text(x+(w-5.5 if j in right else 5.5),self.y+size+5+k*lead,
                                  line,size,QUIET if line in _ORIGINS.values() else col,
                                  j==0 and line not in _ORIGINS.values(),'right' if j in right else 'left')
                    if col==BLUE:
                        codes=re.findall(r'\bE\d{2,}\b',label)
                        for b,code in enumerate(codes):
                            self.cell_link(x,self.y+h*b/len(codes),w,h/len(codes),code)
                    x+=w
                self.y+=h
                self.line(self.y)
                start+=count
                if start<lines:self.page(continued=True);first=True
        self.y+=10
        if note:self.paragraph(note,8.9,14,QUIET)

    def executive(self):
        r=self.rubric
        ready=r.get('score') is not None and (r.get('panel') or {}).get('count')==3
        label='正式合评 '+_n(r['score'])+' 分 · '+_plain(r.get('grade'))+' 档' if ready else '待三方合评'
        if r.get('eligibility') in ('不适用','不通过'):label='请先复核准入条件'
        if not ready and not r.get('track'):label='待确认轨道'
        score=r.get('displayScore')
        if score:
            label=score['value']
        track={'I':'I 轨 · 概念验证','II':'II 轨 · 熟化转化'}.get(r.get('track'),'待定轨')
        if r.get('trackInferred'):track+='（建议）'
        gates=_rows(r.get('gates'))
        counts=[sum(a.get('value') is v for a in gates) for v in (True,False,None)]
        rate=self.v.get('rate')
        test=self.analysis.get('publicCase')
        summary=(('公开案例相符',f"{test['matched']} / {test['total']} 项",
                  f"申报自述另核  {self.v.get('verified',0)} / {self.v.get('total',0)} 项相符")
                 if test else ('外部核验率',(_n(rate)+'%') if rate is not None else '未核验',
                  f"相符 {self.v.get('verified',0)}   待验 {self.v.get('pending',0)}   反证 {self.v.get('contradicted',0)}"))
        self.page('01   /   投决摘要     ·     V3.1')
        self.text(L,117,self.title,18.5,INK,True,width=WIDTH)
        self.text(L,146,_plain(self.paper.get('action')) or r.get('next') or '请核对申报材料',12.5,BLUE,True,width=WIDTH)
        self.line(165)
        for x,w,h,v,sub in [
            (L,182,'申请轨道',track,'项目版本  '+_n(self.project.get('revision'))),
            (L+190,163,score['label'] if score else '评议状态',label,
             ('已计 '+_n(score['low'])+' 分    待补最多 '+_n(score['gap'])+' 分') if score and score['gap'] else '独立评议  '+str((r.get('panel') or {}).get('count',0))+' / 3'),
            (L+365,150,*summary)]:
            self.text(x,186,h,9.1,QUIET)
            self.text(x,212,v,13.5,NAVY,True,width=w-3)
            self.text(x,232,sub,8.6,QUIET,width=w-3)
        self.line(249)
        self.text(L,274,f'准入条件 · {len(gates)} 项' if gates else '准入条件待核',13,INK,True)
        self.text(R,273,f'有依据 {counts[0]}     待补证 {counts[2]}     不符合 {counts[1]}',9.2,QUIET,False,'right')
        for i,a in enumerate(gates[:8]):
            x=L+(i%2)*264
            top=285+(i//2)*36
            value=a.get('value')
            color=OK if value is True else BAD if value is False else WAIT
            self.rect(x,top+11,3,13,color)
            self.text(x+11,top+21,a.get('label'),10.6,INK,True,width=161)
            self.text(x+246,top+21,'有依据' if value is True else '不符合' if value is False else '待补证',9.4,color,True,'right')
            self.stroke(x,top+33,x+248,top+33)
        self.text(L,460,'值得复核的进展',12.8,INK,True)
        self.text(L+264,460,'优先排查',12.8,INK,True)
        self.rect(L,472,32,2,AQUA);self.rect(L+264,472,32,2,'#B67B3B')
        highlights=sorted((q for q in _rows(r.get('items')) if q.get('raw') is not None and q['raw']>0),
                          key=lambda x:x.get('raw'),reverse=True)
        lights=[]
        for q in highlights[:3]:
            src=next(iter(q.get('evidence') or []),{})
            lights.append(q.get('label','')+' · '+_plain(src.get('quote') or q.get('reason')))
        if not lights:lights=['尚无可展示的观察项，请先补充带来源的项目资料。']
        flags=_uniq([c.get('detail') or c.get('claim') for c in _rows(self.v.get('rows')) if c.get('state')=='发现反证']+
                    [g.get('reason') for g in gates if g.get('value') is False]+
                    (self.analysis.get('flags') or [])+(self.paper.get('risks') or []))
        if not flags:flags=['尚无明确反证，待核项目仍需对照原件。']
        for x,entries,limit,cap in [(L,lights,3,4),(L+264,flags,5,2)]:
            y=495
            for i,entry in enumerate(entries[:limit]):
                self.text(x,y,f'{i+1:02}',9,BLUE if x==L else WAIT,True)
                lines=_clip(_wrap(entry,218,9.6),cap,218,9.6)
                for row in lines:
                    self.text(x+23,y,row,9.6)
                    y+=15.2
                y+=11
        synth=self.deep.get('synthesis') or {}
        if len(synth.get('sections') or [])==7:
            self.text(L,710,'七项交叉质询已生成   /   依据详见正文，需人工复核，未改变评审分数。',10.1,BLUE,True,width=WIDTH)
        else:
            status=_plain(synth.get('status'))
            failed=bool(status and '未运行' not in status)
            note='部分完成 · 长文模型未通过' if failed else '长文模型未运行'
            if self.items or self.analysis:
                note+=' / 仅本机检索和公式核算，需人工补审'
            else:
                note+=' / 仅见申报材料，需人工补审'
            self.text(L,710,note,10.1,WAIT,True,width=WIDTH)
        self.line(728)
        self.text(L,749,'证据边界',9,BLUE,True)
        self.text(L+58,749,'项目自述须用独立资料核实。同行参数和同类论文仅用于对标。',9.2,QUIET)
        catalog=sum(_source_basis(item)=='catalog' for _,item in self.items)
        saved=sum(s.get('provenance')=='local_registry' for _,s in self.items)
        reused=sum(s.get('provenance')=='public_archive' for _,s in self.items)
        self.text(L,768,f'归档资料 {len(self.items)} 份    /    本轮公网归档 {len(self.items)-catalog-saved-reused} 份    /    已验行业基准库 {catalog} 份'+(f'    /    归档复用 {reused} 份' if reused else '')+(f'    /    本机回执 {saved} 份' if saved else ''),9.4,NAVY,True)
        self.text(L,784,f'归档总量不等于实时查询产出。申请资料另计 {len(self.bp)} 页或片段。点击蓝色编号查看原件索引。',8.8,QUIET)

    def radar(self,rows):
        from reportlab.lib.colors import HexColor
        n=len(rows)
        if not 3<=n<=8:return
        x=L+100;y=self.y+99
        def pos(i,r):
            t=math.tau*i/n
            return x+r*math.sin(t),y-r*math.cos(t)
        def polygon(vals,col,width,fill=None):
            points=[pos(i,v) if v is not None else None for i,v in enumerate(vals)]
            if fill and all(points):
                path=self.c.beginPath()
                for i,(a,b) in enumerate(points):
                    (path.moveTo if not i else path.lineTo)(a,H-b)
                path.close();self.c.setFillColor(HexColor(fill));self.c.drawPath(path,stroke=0,fill=1)
            for a,b in zip(points,points[1:]+points[:1]):
                if a and b:self.stroke(*a,*b,col,width)
        for k in range(5,0,-1):
            polygon([k*13]*n,RULE,.6,PALE if k==5 else None)
        for i,row in enumerate(rows):
            self.stroke(x,y,*pos(i,65))
            a,b=pos(i,85)
            short={'技术指标与成熟度':'成熟度','工程化与产能方案':'工程化','市场与客户验证':'客户',
                   '团队与组织':'组织','经济性与资金':'经济性','知识产权与合规':'合规','验证必要性':'必要性'}
            self.text(a,b+3,short.get(row['label'],row['label']),8.9,NAVY,True,'center',52)
        vals=[q.get('raw') for q in rows]
        radii=[max(1,v or 0)*6.5 for v in vals]
        polygon(radii,'#6C8BA5',.8,'#D1E5F9')
        for i,v in enumerate(vals):
            j=(i+1)%n
            if v is not None and vals[j] is not None:
                self.stroke(*pos(i,radii[i]),*pos(j,radii[j]),BLUE,1.5)
        for i,v in enumerate(vals):
            a,b=pos(i,radii[i])
            self.c.setFillColor(HexColor(BLUE if v is not None else '#FFFFFF'))
            self.c.setStrokeColor(HexColor('#6986A8' if v is None else '#FFFFFF'))
            self.c.setLineWidth(.8);self.c.circle(a,H-b,2.8,stroke=1,fill=1)
        top=self.y
        for j,(name,dx) in enumerate([('评估维度',0),('单项 / 10',193),('加权 / 满分',280)]):
            self.text(L+235+dx,top+13,name,9.1,QUIET,True,'right' if j else 'left')
        for i,q in enumerate(rows):
            yy=top+22+i*26
            self.stroke(L+235,yy,R,yy)
            self.text(L+235,yy+17,q['label'],9.8,INK,True,width=142)
            self.text(L+428,yy+17,_n(q.get('raw')),9.8,BLUE,True,'right')
            self.text(R,yy+17,_n(q.get('points'))+' / '+_n(q.get('weight')),9.8,QUIET,False,'right')
        self.y=top+max(202,31+len(rows)*26)
        legend='三方独立评议的均值。' if self.rubric.get('score') is not None and (self.rubric.get('panel') or {}).get('count')==3 else '申报材料试算，单项自述上限 7 分。'
        self.paragraph(legend+'图形最小半径 10%，空心点为待补项。计分以表中原值为准。',9,14,QUIET)

    def review(self):
        r=self.rubric
        self.page('01   /   分轨审阅','单项依据与准入缺口',r.get('reason',''))
        rows=_rows(r.get('items'))
        score=r.get('displayScore')
        if score:
            self.paragraph(score['label']+'    '+score['value']+'      '+score['note'],11,17,NAVY,True)
            if score['gap']:
                self.paragraph('已有项保持不变，待补项均获满分时达到上限。当前为材料试算，待三方合评。',9,13,QUIET)
        self.radar(rows)
        self.table(['评估维度','评分依据','材料定位'],[116,303,96],[
            (q['label'],q.get('reason'),_uniq(self.ref(a) for a in _rows(q.get('evidence'))) or '待核') for q in rows])
        calc=_rows(self.analysis.get('calculations'))
        if calc:
            self.heading('原页复算 · 申报与交付材料')
            self.table(['复算项','结果','计算与边界','原件'],[113,94,236,72],[
                (q['label'],q['value'],q['detail'],self.ref(q)) for q in calc])
            if self.analysis.get('nextCheck'):self.paragraph(self.analysis['nextCheck'])
        self.heading('逐项核验')
        self.table(['准入条件','当前判断','依据或缺口'],[106,65,344],[
            (q.get('label'),q.get('status'),q.get('reason')) for q in _rows(r.get('gates'))],shade=(1,))
        test=self.analysis.get('publicCase')
        if test:
            self.heading(f"星源材质 · 公开案例复盘    {test['matched']} / {test['total']} 项相符",need=196)
            self.paragraph('2025 年公开披露与模拟项目分列，不能用同行材料证明申报团队的能力。')
            self.table(['复盘主张','结论','公开披露与原件'],[151,83,281],[
                (q['claim'],q['state'],' / '.join(v['number']+' '+self.ref(v) for v in q['proof'])+'。'+q['detail'])
                for q in test['rows']],shade=(1,))
        claims=_rows(self.v.get('rows'))
        if claims:
            self.heading('主张与独立证据')
            self.table(['项目主张','状态','核对发现','依据'],[176,66,195,78],[
                (c.get('claim') or c.get('label'),c.get('state'),c.get('detail') if c.get('detail')!=c.get('claim') else c.get('label'),self.ref(c)) for c in claims],shade=(1,))
        synthesis=self.deep.get('synthesis') or {}
        notes=_rows(synthesis.get('sections'))
        if notes:
            self.heading('同版归档质询 · 待人工复核' if synthesis.get('archivedAt') else '交叉质询 · 待人工复核',need=545)
            self.paragraph('模型建议不替代三方合评与正式分级。BP 为申报页码，E 编号对应本版附录。',9.6,15,NAVY,True)
            for i,q in enumerate(notes,1):
                if q.get('checks'):
                    self.paragraph('核对提示 '+str(i).zfill(2)+'   '+''.join(q['checks']),9.3,14,WAIT,after=5)
            self.table(['问题','核对意见','依据'],[116,332,67],[
                (q.get('title'),q.get('text'),_uniq(self.ref(x) for x in (q.get('sources') or []))) for q in notes])
        elif synthesis.get('status'):
            self.paragraph('补充研判  /  '+str(synthesis['status']),9,14,QUIET)

    def benchmarks(self):
        a=self.analysis
        comps=_rows(a.get('competitors'))
        self.page('02   /   技术与竞对','先统一工况，再比较性能',
                  _plain(a.get('sector') or self.project.get('field'))+'  /  项目参数来自申报材料。不同工况的结果保留原值，不据此排名。')
        candidates=[q for q in self.bp if re.search('实测|测得|对照试验|实际运行|小试结果',_plain(q.get('text')))]
        for pg in candidates[:2]:
            self.heading('申报测试条件   /   '+self.ref(pg))
            t=_plain(pg.get('text'))
            m=re.search('实测|测得|对照试验|实际运行|小试结果',t)
            self.paragraph(t[max(0,m.start()-130):m.end()+175])
        if comps:
            self.heading('同口径比较矩阵')
            def price(q):
                ref = q.get('priceRef') or {}
                prices = self.ref(ref) if ref else ''
                metric = self.ref(q)
                return _uniq([metric,prices])
            self.table(['厂商或项目','型号与方法','试验条件','指标与公开报价','可比性','证据'],
                [82,92,104,94,84,59],[
                ((q.get('name'),self.basis(q)),_uniq([q.get('model'),q.get('method')]),q.get('conditions') or '未披露',
                 _uniq([q.get('metric'),q.get('price') or '价格待核']),q.get('verdict'),price(q)) for q in comps],
                 size=8.6,shade=(4,),note='同一行有两组编号时，前者对应性能，后者对应价格。单点数据须核对材料形态、试验条件及批次。')
        else:
            self.paragraph('本轮未获得可入表的同类产品或工程基准。请补充标杆型号、原厂规格书与测试工况。')
        filings=[(k,t) for k,t in self.items if t.get('kind') in ('filing','tender','contract','procurement')]
        if filings:
            self.heading('公开披露与项目指标的边界')
            facts=[]
            seen=set()
            for k,t in filings:
                sample=_excerpt(t.get('excerpt'))
                if not sample or sample[:100] in seen:continue
                seen.add(sample[:100])
                facts.append((k+(' · p.'+str(t['page']) if t.get('page') else ''),_uniq([_excerpt(t.get('title')),_ORIGINS[_source_basis(t)]]),sample[:225]+('…' if len(sample)>225 else '')))
            self.table(['证据','公告或采购记录','原文摘录'],[66,141,308],facts[:8],size=8.9)
        if a.get('flags'):
            self.heading('需澄清的差异')
            for k,f in enumerate(a['flags'][:8]):
                self.paragraph(f'{k+1:02}   '+_plain(f))

    def markets(self):
        a=self.analysis
        rows=[q for q in _rows(a.get('markets')) if any(q.get(k) is not None for k in ('tam','sam','som'))]
        self.page('03   /   市场与经济性','从验证投入到市场规模',
                  '总需求 TAM、可服务市场 SAM、可获得市场 SOM 分列。未披露参数保持待核，不以零替代。')
        for key,title in [('projectResources','验证周期与资金 · 申报原件复算'), ('comparables','市场与经济性参照 · 不计入本项目得分')]:
            entries=_rows(a.get(key))
            if entries:
                self.heading(title)
                self.table(['核对项','参考值','计算与口径','原件'],[91,109,233,82],[
                    (z['label'],z['value'],z['detail'],' / '.join(self.ref(q) for q in [z]+z.get('also',[]))) for z in entries],size=9.2)
        gaps=[q for q in _rows(a.get('markets')) if all(q.get(k) is None for k in ('tam','sam','som'))]
        if gaps:
            self.paragraph('尚不能量化的路径  ·  '+'   /   '.join(_plain(q.get('label'))+'（'+self.basis(q)+'）' for q in gaps))
        context=_rows(a.get('marketEvidence'))
        if context:
            self.heading('同行公开披露 · 不等同于市场总量')
            self.table(['原始资料','披露口径','定位'],[155,292,68],[(q['value'],q['detail'],self.ref(q)) for q in context])
        if rows:
            keys=['tam','sam','som']
            units={q.get('unit') for q in rows}
            self.table(['估算口径','单位','TAM','SAM','SOM','定位'],[143,60,89,85,75,63],[
                ((_plain(q.get('key'))+'   '+_plain(q.get('label')),self.basis(q)),q.get('unit'),
                 *[_n(q.get(k)) for k in keys],self.ref(q)) for q in rows],right=(2,3,4),size=8.9)
            if len(units)==1 and 2<=len(rows)<=4:
                bars=[]
                for k in keys:
                    vals=[q.get(k) for q in rows]
                    known=[v for v in vals if isinstance(v,(float,int)) and math.isfinite(v) and v>=0]
                    if len(known)<2 or max(known)==0:continue
                    bars.append((k,vals,max(known)))
                if bars:
                    self.heading('各口径相对规模',need=130)
                    for i,(k,vals,peak) in enumerate(bars):
                        dx=WIDTH/len(bars)
                        x=L+dx*i
                        self.text(x,self.y+11,k.upper(),10.2,NAVY,True)
                        for j,v in enumerate(vals):
                            top=self.y+31+20*j
                            self.text(x,top,rows[j]['key'],8.6,QUIET)
                            self.rect(x+16,top-7,dx-42,6,PALE)
                            if isinstance(v,(int,float)) and 0<=v<=peak:
                                self.rect(x+16,top-7,(dx-42)*v/peak,6,[BLUE,AQUA,NAVY,QUIET][j])
                            else:self.text(x+20,top,'待核',8.2,QUIET)
                    self.y+=32+20*len(rows)
                    self.paragraph('每列按该列最大值归一化，只比较同一列中不同口径的差距。',8.9,14,QUIET)
            for q in rows:
                self.heading(_plain(q.get('key'))+'    /    '+_plain(q.get('label'))+'    ·    '+self.basis(q),need=202)
                self.paragraph(q.get('formula'),10.4,16,NAVY,True)
                self.paragraph(q.get('assumptions'),9.5,15,QUIET)
                self.table(['输入项','原始值或折算','依据'],[175,244,96],[
                    (s.get('label'),_n(s.get('value')),self.ref(s)) for s in _rows(q.get('steps'))])
        else:
            self.paragraph(a.get('marketGap') or '本次未产生可复核的市场估计。所需输入包括统计年份、产品范围、终端用量和可核对的价格。')
            self.paragraph(self.project.get('marketPlan'))
        for heading,name in [('单位经济性与成本边界','economics'),('敏感性压力测试','sensitivity')]:
            items=[z for z in _rows(a.get(name)) if z.get('value') not in (None,'待核')]
            if not items:continue
            self.heading(heading)
            if name=='economics':
                self.table(['项目','估计值','口径或依据','证据'],[99,106,239,71],[
                    (q.get('label'),_n(q.get('value')),q.get('detail'),self.ref(q)) for q in items],right=(1,))
            else:
                self.table(['场景','估计值','假设变化'],[145,121,249],[
                    (q.get('label'),_n(q.get('value')),q.get('detail')) for q in items],right=(1,))

    def identity(self):
        company=self.deep.get('company') or {}
        reg=self.project.get('registration') or {}
        missing=self.project.get('noCompany') or reg.get('noCompany')
        org=_plain(self.project.get('org')) or ('尚未设立公司' if missing else '申报主体待确认')
        self.section_title('04   /   主体与资本',org)
        actual=_rows(company.get('rows'))
        owners=_rows(company.get('owners'))
        if missing:
            self.paragraph('当前申报未提供独立法人。立项前应确认由谁承接受让、签署试验协议和承担后续投资。')
        self.paragraph('企业核查进度    '+_plain(company.get('status') or '未运行，待核对授权渠道。'),10,16,WAIT)
        joined=[('法定代表人',reg.get('legal')),('注册资本',reg.get('registered')),('实缴资本',reg.get('paid')),
                ('参保人数',reg.get('insured')),('成立日期',reg.get('founded')),('建设资金',reg.get('funding'))]
        if any(v for _,v in joined):
            self.table(['申报事项','项目方表述'],[96,419],[(a,b) for a,b in joined if b])
        if actual:
            self.heading('登记、融资和风险记录')
            self.table(['核对事项','结果','背景或时间范围','依据'],[100,136,214,65],[
                (q.get('label'),_n(q.get('value')),q.get('detail'),self.ref(q)) for q in actual])
        if owners:
            self.heading('股权路径')
            self.table(['上层主体','股东','比例','依据'],[160,180,76,99],[
                (q.get('parent') or org,q.get('name'),_n(q.get('share')),self.ref(q)) for q in owners],right=(2,))
        peer=company.get('peer')
        if peer:
            self.heading('同行参照 · 与申报主体分列')
            self.paragraph(peer['name']+'    /    '+peer['code']+'    /    公开年报 '+self.ref(peer))
            if peer.get('verified'):
                self.table(['同行登记事项','登记回执','依据'],[120,292,103],[
                    (q['label'],q['value'],self.ref(q)) for q in peer['rows']])
            else:
                self.paragraph('目前仅核对公开年报，未取得该同行的企查查接口回执。',9.5,15,QUIET)
        if not (actual or owners) and company.get('state') not in ('absent','team','simulated'):
            self.paragraph('暂无独立登记或股权材料。实缴、参保、融资、处罚及涉诉信息均保留待核状态。',9.5,15,QUIET)
        self.paragraph('学历等本人核验与公开信息分开处理。个人授权记录和模拟结果不计入本报告评分。',9,15,QUIET)

    def patents(self):
        patents=[(k,s) for k,s in self.items if s.get('kind')=='patent']
        self.section_title('05   /   专利与权属','逐件核对权利人和适用范围')
        self.paragraph('检索命中不等于项目已持有权利。公开平台状态须向登记机关核对。实施自由判断还需结合目标法域、现行权利要求及必要技术特征。',9.3,14.5,QUIET)
        claimed=_uniq(re.sub(r'\s+','',v) for v in _PATENT.findall(
            ' '.join(_plain(pg.get('text')) for pg in self.bp)))
        if claimed:self.paragraph('材料提及    '+'、'.join(claimed),9.6,15,NAVY,True)
        if not patents:
            self.paragraph('未取得可追溯专利记录。需回收专利公开号、年费状态、许可范围和转让凭证。')
            return
        status={'Active':'有效','Pending':'在审','Ceased':'已终止','Expired':'已届满','Abandoned':'已放弃',
                'Withdrawn':'已撤回','Expired - Lifetime':'保护期届满','Expired - Fee Related':'费用原因失效'}
        def pid(s):
            number=_excerpt(s.get('code') or s.get('patent') or s.get('title'))
            return _PATENT.sub(lambda m:re.sub(r'\s+','',m[0]),number)
        self.table(['公开标识','公开状态','原申请人','现权利人线索','比对','索引'],[92,66,116,115,84,42],[
            (pid(s),status.get(s.get('status'),s.get('status') or '待核'),s.get('applicant') or '待核',
             s.get('owner') or '待核',s.get('holderCheck') or '未认定',k) for k,s in patents],size=8.7,shade=(4,))
        self.heading('独立权利要求与交集')
        for k,s in patents:
            quote=_excerpt(s.get('claim'))
            title=pid(s)+'   /   '+_excerpt(s.get('title'))
            self.room(112)
            self.paragraph(title,10.2,16,INK,True,after=4)
            terms=_plain(s.get('coverageTerms'))
            check=_plain(s.get('caution'))
            if s.get('institution') and s.get('direct'):
                check+='  核对材料引用目的。如主张自有或受让，须另查高校职务成果处置及许可文件。'
            self.paragraph(k+'    '+('原文检索词交集  '+terms if terms else '未定位直接交集')+
                           ('    '+check if check else ''),9.2,14.6,QUIET,after=5)
            if quote:
                self.paragraph('权利要求摘录    '+quote,9.15,14.5)
            else:
                self.paragraph('未取得独立权利要求正文，请从附件索引回看原件。',9,14,WAIT)

    def academic(self):
        self.section_title('06   /   团队与科研','区分本人履历与同领域研究')
        teams=_rows(self.project.get('team'))
        division=(self.project.get('registration') or {}).get('division')
        if '模拟成员' in _plain([teams,division]) or '模拟' in self.title:
            self.paragraph('模拟案例。团队分工来自模拟申报材料，未核验真实人员身份或任职关系。',9.7,15,WAIT,True)
        if teams:
            self.table(['成员','分工','申报经历'],[93,138,284],[
                (t.get('name'),t.get('role'),t.get('bio') or t.get('education') or '待补充') for t in teams])
        if division:self.paragraph(division)
        if not teams and not division:self.paragraph('申报材料未形成可核对的核心成员与分工清单。')
        matches=[(k,q) for k,q in self.items if q.get('kind') in ('paper','open','publication','grant','funding','project')]
        aligned=sum(t.get('authorOrgMatch') is True for _,t in matches)
        notices=[k for k,t in matches if t.get('retractionNotice') is True]
        self.paragraph(f'公开研究资料 {len(matches)} 项，作者与机构双匹配 {aligned} 项。'+
                       ('待核对的撤稿提示  '+'、'.join(notices) if notices else '未据此认定成员成果或学术信誉。'),10,16,NAVY,True)
        subsidy=next((g for g in _rows(self.rubric.get('gates')) if g.get('key')=='subsidy'),{})
        self.heading('财政资助重叠核查')
        self.paragraph(_plain(subsidy.get('reason')) or '需对照立项编号与任务书。')
        grants=[(k,q) for k,q in matches if q.get('kind') in ('grant','funding','project')]
        if grants:
            self.table(['公开项目','记录与范围','依据'],[175,274,66],[(t.get('title'),t.get('excerpt'),k) for k,t in grants])
        else:
            self.paragraph('暂无可逐项比对的资助任务书。对照资助主体、研究对象、研究期间、考核指标及预算科目后，再判断是否有重复申报风险。',9.5,15,QUIET)
        papers=[(k,q) for k,q in matches if q.get('kind') not in ('grant','funding','project')]
        if papers:
            self.heading('学术线索与原文定位')
            self.table(['标题','发表时间与来源','引用','作者及机构','索引'],[228,119,48,73,47],[
                (t.get('title'),_uniq([t.get('publication'),t.get('journal') or t.get('publisher') or t.get('source')]),
                 _n(t.get('citedBy')),'双匹配' if t.get('authorOrgMatch') is True else '待核对',k)
                for k,t in papers],size=8.6,right=(2,))
            self.paragraph('引用为检索时点的单库字段，可能缺失。题录相近仅提示可能的复测设计或技术路线。',9,14,QUIET)

    def follow(self):
        a=self.analysis
        protocol=_rows(a.get('protocol'))
        qs=a.get('questions') or []
        self.section_title('07   /   复测与访谈','送样前锁定测试条件与判断依据')
        goal=(self.project.get('registration') or {}).get('goal') or self.project.get('need')
        if goal:self.paragraph('拟验证事项    '+_plain(goal))
        if protocol:
            self.table(['环节','拟执行条件','记录或判断依据','来源'],[95,136,218,66],[
                (q.get('label'),_n(q.get('value')),q.get('detail'),self.ref(q)) for q in protocol],size=9)
        self.heading('创始人访谈提纲')
        if not qs:
            qs=['请出示与“'+_plain(q.get('label'))+'”相关的原件、日期和责任人。'
                for q in _rows(self.rubric.get('gates')) if q.get('value') is not True]
        if qs:
            self.table(['序号','待确认问题'],[45,470],[(f'{i:02}',_plain(s)) for i,s in enumerate(qs[:10],1)])
        else:self.paragraph('请按项目最新目标、试验批次和客户证据安排访谈。')
        if self.bp:
            self.heading('申报材料回看',need=230)
            self.table(['文件与页码','项目自述摘录'],[108,407],[
                ((_plain(pg.get('name')) or 'BP')+'  /  '+str(pg.get('page','')),
                _plain(pg.get('text'))[:250]+('…' if len(_plain(pg.get('text')))>250 else ''))
                for pg in self.bp[:12] if pg.get('text')],size=9)

    def index(self):
        errors=_rows(self.deep.get('errors'))
        if not self.items and not errors:return
        self.page('附录   /   原件索引','核对原始来源与抓取时点',
            '资料按内容指纹去重。点击蓝色标题或网页地址打开公开来源，中心可按编号在工作台查看留档版本。')
        if errors:
            self.heading('渠道查询未返回可用结果',need=min(290,65+len(errors)*25))
            unique={}
            for q in errors:
                key=(_plain(q.get('source') or q.get('kind') or '公开检索'),_plain(q.get('reason') or '待重试'))
                unique[key]=unique.get(key,0)+1
            self.table(['渠道','原因','次数'],[131,327,57],[(k[0],k[1],str(n)) for k,n in unique.items()],right=(2,))

        seen={}
        for i,(key,t) in enumerate(self.items):
            if len(self.items)-i==3:self.room(352)
            title=_excerpt(t.get('title') or t.get('query')) or '公开资料'
            link=_url(t.get('url'))
            sha=_plain(t.get('sha256'))
            time_at=_plain(t.get('at'))
            source=_excerpt(t.get('source') or t.get('kind'))
            txt=_excerpt(t.get('excerpt'))
            if txt.lower().startswith('page 1 '):txt=txt[7:]
            if txt:
                fingerprint=txt[:86]
                if fingerprint in seen:
                    txt='该版本与 '+seen[fingerprint]+' 存在相同检索片段，不重复计算为独立佐证。'
                else:seen[fingerprint]=key
            top=_clip(_wrap(title,WIDTH-47,9.5,True),3,WIDTH-47,9.5,True)
            blurb=_clip(_wrap(txt,WIDTH-47,8.9),2,WIDTH-47,8.9) if txt and txt!=title else []
            meta=_uniq([_ORIGINS[_source_basis(t)],source,time_at,'p.'+str(t['page']) if t.get('page') else None])
            full=_wrap(link,WIDTH-47,8.2) if link else []
            size=16+14*len(top)+13.5*len(blurb)+14+13*len(full)+(14 if sha else 0)
            self.room(size)
            self.c.bookmarkHorizontalAbsolute(key,H-self.y+3)
            self.line(self.y)
            self.text(L,self.y+17,key,9.8,BLUE,True)
            self.y+=7
            for arr,fs,hl,color,strong,url in [
              (top,9.5,14,BLUE if link else INK,True,link),(['    /    '.join(meta)],8.5,14,QUIET,False,''),
              (blurb,8.9,13.5,INK,False,''),(full,8.2,13,BLUE,False,link),
              (['SHA-256    '+sha] if sha else [],8.2,14,QUIET,False,'')]:
                for row in arr:
                    self.text(L+47,self.y+fs,row,fs,color,strong,width=WIDTH-47)
                    if url:
                        self.c.linkURL(url,(L+47,H-self.y-hl,R,H-self.y),relative=0,thickness=0)
                    self.y+=hl
            self.y+=9
    def build(self):
        self.executive()
        self.review()
        self.benchmarks()
        self.markets()
        self.identity()
        self.patents()
        self.academic()
        self.follow()
        self.index()
        self.c.save()
        return self.data.getvalue()


def generate(project, paper, deep=None, pages=None):
    """Return an A4 PDF for a single pre-authorized project revision."""
    with _LOCK:
        _setup()
        return _Writer(project,paper,deep or {},pages or []).build()


render = generate
