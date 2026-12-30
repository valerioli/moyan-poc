"""Bounded server-side extraction of uploaded material. No remote calls.

The published JS parser remains an explicit fallback for unsupported formats.
OOXML is read as data only. Macros, external references and formulas never run.
Images are handled by Pillow. PDF and OCR use PyMuPDF and local traineddata.
"""
from __future__ import annotations

from contextlib import contextmanager
import datetime
import gzip
import importlib.util
import io
import os
from pathlib import Path
import posixpath
import re
import tempfile
import threading
import time
import zipfile
from xml.etree import ElementTree as XML

_SIZE = 25 * 1024 ** 2
_XML_LIMIT = 12 * 1024 ** 2
_TOTAL_LIMIT = 48 * 1024 ** 2
_PDF_LOCK = threading.Lock()
_OFFICE = {'docx', 'pptx', 'xlsx'}
_IMAGES = {'png', 'jpg', 'jpeg', 'bmp', 'webp'}
_TEXT = {'txt', 'csv', 'tsv', 'json', 'md', 'log'}
_WEB = Path(__file__).resolve().parents[1] / 'web'
_LANGS = ('chi_sim', 'eng')


def capabilities():
    """Report the actual optional local readers, without exposing disk paths."""
    pdf = importlib.util.find_spec('pymupdf') is not None
    image = importlib.util.find_spec('PIL') is not None
    ocr = pdf and bool(_trained())
    return dict(pdf=pdf, image=ocr and image, ocr=ocr, office=True, text=True,
                formats=sorted(_TEXT | _OFFICE | ({'pdf'} if pdf else set()) |
                               (_IMAGES if image and ocr else set())))


def _trained():
    folder = os.environ.get('TESSDATA_PREFIX')
    if folder and all((Path(folder) / (lang + '.traineddata')).is_file() for lang in _LANGS):
        return Path(folder)
    if all((_WEB / (lang + '.traineddata.gz')).is_file() for lang in _LANGS):
        return _WEB
    return None


@contextmanager
def _tessdata():
    folder = _trained()
    if folder is None:
        yield None
    elif folder != _WEB:
        yield str(folder)
    else:
        # Bundled, fixed application resources only. No user path or remote download.
        with tempfile.TemporaryDirectory(prefix='moyan-ocr-') as tmp:
            for lang in _LANGS:
                dst = Path(tmp) / (lang + '.traineddata')
                with gzip.open(_WEB / (dst.name + '.gz'), 'rb') as f:
                    data = f.read(24 * 1024 ** 2)
                dst.write_bytes(data)
            yield tmp


class _Pages:
    def __init__(self, limit, end):
        self.limit, self.end, self.chars, self.pages = limit, end, 0, []

    def check_time(self):
        if time.monotonic() > self.end:
            raise ValueError('本机解析超时，请按章节拆分材料后重试。')

    def add(self, text, status):
        self.check_time()
        text = text.replace('\x00', '').replace('\r\n', '\n').strip()
        if len(self.pages) >= self.limit:
            raise ValueError('页数过多，请拆分材料。')
        self.chars += len(text)
        if self.chars > 240000 or len(text) > 24000:
            raise ValueError('文本过长，请按页拆分后上传。')
        self.pages.append(dict(page=len(self.pages) + 1, text=text, status=status[:100]))

    def flow(self, lines, status):
        part = []
        size = 0
        for s in lines:
            if not s.strip():
                continue
            if size and size + len(s) >= 20000:
                self.add('\n'.join(part), status)
                part, size = [], 0
            part.append(s)
            size += len(s) + 1
        if part:
            self.add('\n'.join(part), status)


def _decode(raw):
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16')
    try:
        return raw.decode('utf-8-sig')
    except UnicodeError:
        return raw.decode('gb18030')


def _key(tag):
    return tag.rsplit('}', 1)[-1]


def _attr(n, key):
    return next((v for k, v in n.attrib.items() if _key(k) == key), '')


def _all(node, tag):
    return node.iterfind('.//{*}' + tag)


def _value(node, tag='t'):
    return ''.join(e.text or '' for e in _all(node, tag))


def _word(n):
    tag = _key(n.tag)
    if tag == 't':
        return n.text or ''
    if tag == 'tab':
        return '\t'
    if tag in ('br', 'cr'):
        return '\n'
    if tag in ('del', 'moveFrom', 'instrText', 'pPr', 'rPr', 'sdtPr'):
        return ''
    if tag == 'sym' and _attr(n, 'font').lower() == 'wingdings':
        return {'F0FC':'☑', 'F0FE':'☑', 'F0A8':'□'}.get(_attr(n, 'char').upper(), '')
    if tag == 'sdt':
        check = next(_all(n, 'checked'), None)
        body = next(_all(n, 'sdtContent'), None)
        if check is not None and body is not None:
            flag = _attr(check, 'val').lower()
            if flag in {'0','false','off','1','true','on'}:
                mark = '☑' if flag in {'1','true','on'} else '□'
                return mark + re.sub(r'^\s*[☑☒☐□✓✔√]', '', _word(body))
    return ''.join(_word(child) for child in n)


def _word_body(n):
    tag = _key(n.tag)
    if tag == 'p':
        yield _word(n).strip()
    elif tag == 'tbl':
        rows = []
        for row in n.findall('{*}tr'):
            cells = [' '.join(t for t in _word_body(cell) if t).strip()
                     for cell in row.findall('{*}tc')]
            if cells:
                rows.append(cells)
        # Preserve every cell boundary and explicit empty value in intake forms.
        key = re.compile(r'项目|名称|日期|编号|公司|申请|入港|申报|单位|来源|领域|支出|团队|人员|经费|资金|电话|手机|联系|邮箱|姓名|地址|代码|负责人|成立|法人|资本|专利|参保|成熟度|当前|基础|目标|支持|场景|方向|摘要|简介|计划|补助|验证|知识产权|时间|需求|渠道|分工|人数|轨道|权属|职务|阶段|学历|法定|任职|股东|TRL', re.I)
        def heading(s):
            return len(s) <= 30 and bool(key.search(s))
        if len(rows) == 2 and len(rows[0]) == len(rows[1]) and all(map(heading, rows[0])):
            for a,b in zip(*rows):
                yield a.rstrip('：:') + '：' + b
            return
        for cells in rows:
            if not len(cells)%2 and all(map(heading, cells[::2])) and (len(cells) == 2 or not all(map(heading, cells))):
                for a,b in zip(cells[::2],cells[1::2]):
                    yield a.rstrip('：:') + '：' + b
            else:
                yield ' | '.join(cells)
    elif tag not in ('del', 'moveFrom', 'pPr', 'rPr'):
        for child in n:
            yield from _word_body(child)


def _date_reader(book, styles):
    types = {}
    if styles is not None:
        fmts = {e.get('numFmtId'):e.get('formatCode','') for e in _all(styles,'numFmt')}
        xfs = next(_all(styles,'cellXfs'), ())
        for i,xf in enumerate(xfs):
            k = xf.get('numFmtId','0')
            pattern = re.sub(r'"[^"]*"|\[[^\]]+\]', '', fmts.get(k,''))
            if k.isdigit() and (14 <= int(k) <= 22 or 27 <= int(k) <= 36 or
                                45 <= int(k) <= 47 or 50 <= int(k) <= 58 or
                                re.search(r'yy|mm[/.:年-]|dd|年|日|hh', pattern,re.I)):
                types[str(i)] = True
    modern = any(x.get('date1904','').lower() in ('1','true') for x in _all(book,'workbookPr'))
    def decode(cell, v):
        if cell.get('t','n') != 'n' or not types.get(cell.get('s','0')):
            return v
        try:
            day = float(v)
            if not 0 <= day < 2958466 or (not modern and int(day) == 60):
                return v
            origin = datetime.datetime(1904,1,1) if modern else datetime.datetime(1899,12,31)
            day -= int(not modern and day > 60)
            result = origin + datetime.timedelta(seconds=round(day*86400))
            return result.isoformat(' ').removesuffix(' 00:00:00')
        except (OverflowError,ValueError):
            return v
    return decode


def _office(kind, raw, out):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = set(z.namelist())
        if len(names)>2500 or len(names)!=len(z.infolist()) or sum(e.file_size for e in z.infolist())>_TOTAL_LIMIT:
            raise ValueError('Office 部件过多、重复或展开后超过上限，请另存再试。')
        budget = _TOTAL_LIMIT
        def read(path):
            nonlocal budget
            out.check_time()
            if path not in names or z.getinfo(path).file_size > _XML_LIMIT:
                raise ValueError('Office 部件缺失或过大。')
            with z.open(path) as f:
                buf = f.read(min(budget,_XML_LIMIT)+1)
            budget -= len(buf)
            if budget < 0 or len(buf)>_XML_LIMIT or re.search(br'<!DOCTYPE|<!ENTITY', buf.replace(b'\0',b''), re.I):
                raise ValueError('Office XML 超限或包含不支持的外部实体。')
            return XML.fromstring(buf)
        def paths(directory, main, nodes, pattern):
            relation = directory+'/_rels/'+main+'.rels'
            rels = {} if relation not in names else {
                e.get('Id'): e.get('Target','') for e in _all(read(relation),'Relationship')
                if e.get('TargetMode') != 'External'}
            for i,el in enumerate(nodes,1):
                rid = next((v for k,v in el.attrib.items() if k.endswith('}id')),None)
                filename = rels.get(rid, pattern.format(i))
                route = posixpath.normpath(filename.lstrip('/') if filename.startswith('/') else directory+'/'+filename)
                if not route.startswith(directory+'/') or not route.endswith('.xml'):
                    raise ValueError('文档部件引用异常。')
                yield route
        image = ' · 含内嵌图，请核对原件' if any('/media/' in x for x in names) else ''
        if kind=='docx':
            doc = read('word/document.xml')
            out.flow(_word_body(doc), '服务端 · Word 段落与表格'+image)
        elif kind=='pptx':
            if 'ppt/presentation.xml' in names:
                ids = _all(read('ppt/presentation.xml'),'sldId')
                files = paths('ppt','presentation.xml',ids,'slides/slide{}.xml')
            else:
                files = sorted((k for k in names if re.fullmatch(r'ppt/slides/slide\d+\.xml',k)),
                               key=lambda k:int(re.search(r'\d+',k)[0]))
            for f in files:
                doc = read(f)
                out.add('\n'.join(_value(e) for e in _all(doc,'p')) or _value(doc),'服务端 · 幻灯片'+image)
        else:
            book = read('xl/workbook.xml')
            strings = [_value(e) for e in _all(read('xl/sharedStrings.xml'),'si')] if 'xl/sharedStrings.xml' in names else []
            decode = _date_reader(book,read('xl/styles.xml') if 'xl/styles.xml' in names else None)
            sheets = list(_all(book,'sheet'))
            for sheet,filename in zip(sheets,paths('xl','workbook.xml',sheets,'worksheets/sheet{}.xml')):
                def lines():
                    for row in _all(read(filename),'row'):
                        parts = []
                        for cell in _all(row,'c'):
                            v = _value(cell,'v') or _value(cell)
                            formula = _value(cell,'f')
                            if cell.get('t')=='s' and v.isdigit() and int(v)<len(strings):
                                v = strings[int(v)]
                            else:
                                v = decode(cell,v)
                            if v or formula:
                                parts.append(cell.get('r','')+' '+v+(' [='+formula+']' if formula else ''))
                        if parts:
                            yield ' | '.join(parts)
                out.flow(lines(),'服务端 · 工作表 '+sheet.get('name','')+image)


def _recognize(pix, lang):
    if not lang:
        raise ValueError('本机没有 OCR 语言包。请安装中英语言包或上传带文字层的 PDF。')
    import pymupdf as pdf
    data = pix.pdfocr_tobytes(language='chi_sim+eng', tessdata=lang)
    with pdf.open(stream=data,filetype='pdf') as d:
        text = d[0].get_text()
    return re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',text).strip()


def _scan_pdf(raw,out):
    from contextlib import ExitStack
    import pymupdf as pdf
    with pdf.open(filetype='pdf',stream=raw) as doc, ExitStack() as stack:
        if not doc.is_pdf or doc.needs_pass:
            raise ValueError('请提供可读取的未加密 PDF。')
        if not 0<len(doc)<=out.limit:
            raise ValueError('PDF 页数不符合要求，请拆分。')
        tess = None
        for page in doc:
            out.check_time()
            text = page.get_text('text').strip()
            bad = '\ufffd' in text or '\x00' in text
            graphic = False
            area = page.rect.get_area()
            if area<=0:
                raise ValueError('PDF 页面尺寸无效。')
            for item in page.get_images():
                if item[2]*item[3] > 60000000:
                    raise ValueError('PDF 内嵌图片过大，请先降低分辨率。')
                if item[2]*item[3]>=100000:
                    graphic=True
            status='服务端 · PDF 文字层'
            # OCR only unsearchable pages, damaged text, or substantial image panels.
            if bad or not text or (graphic and (len(text)<90 or re.search('工艺流程图|显微图|性能曲线|对照曲线',text))):
                tess = tess or stack.enter_context(_tessdata())
                scale = min(2.5,2150/max(page.rect.width,page.rect.height))
                pix = page.get_pixmap(matrix=pdf.Matrix(scale,scale),colorspace=pdf.csRGB,alpha=False,annots=False)
                ocr = _recognize(pix,tess)
                if bad or not text:
                    text = ocr
                elif ocr:
                    old = re.sub(r'\s','',text)
                    extra = [s for s in ocr.splitlines() if re.sub(r'\s','',s) not in old]
                    text += '\n' + '\n'.join(extra)
                status='服务端 · OCR 提取，图表数值待核' if text else '服务端 · 未识别到文字，请核对原件'
            elif graphic:
                status+=' · 图表待核'
            out.add(text,status)


def _scan_image(raw,out):
    from PIL import Image, ImageOps
    import pymupdf as pdf
    with Image.open(io.BytesIO(raw),formats=['JPEG','WEBP','PNG','BMP']) as image:
        if image.width * image.height > 60000000:
            raise ValueError('图片过大，请降低分辨率。')
        image.thumbnail((2150,2150))
        image = ImageOps.exif_transpose(image)
        img = Image.new('RGB',image.size,'white')
        if image.mode in ('RGBA','LA') or 'transparency' in image.info:
            rgba = image.convert('RGBA')
            img.paste(rgba,mask=rgba.getchannel('A'))
        else:
            img.paste(image.convert('RGB'))
        pix = pdf.Pixmap(pdf.csRGB,img.width,img.height,img.tobytes(),False)
    with _tessdata() as lang:
        s = _recognize(pix,lang)
    out.add(s,'服务端 · OCR 提取，数字待核' if s else '服务端 · 未识别到文字，请核对原件')


def extract(name, content, *, max_pages=160, timeout=25):
    """Return page dictionaries. [] means unsupported, never a negative finding."""
    kind = Path(str(name)).suffix.lower().lstrip('.')
    if kind not in capabilities()['formats']:
        return []
    if not isinstance(content,(bytes,bytearray)) or not 0<len(content)<=_SIZE:
        raise ValueError('单件应为非空文件且不超过 25 MB。')
    out = _Pages(min(160,max(1,int(max_pages))),time.monotonic()+float(timeout))
    try:
        if kind in _OFFICE:
            _office(kind,content,out)
        elif kind in _TEXT:
            out.flow(_decode(content).splitlines(),'服务端 · 文本')
        else:
            # PyMuPDF does not support concurrent page access by multiple threads.
            if not _PDF_LOCK.acquire(timeout=max(0,out.end-time.monotonic())):
                raise ValueError('本机识别正在处理其他资料，请稍后重试。')
            try:
                (_scan_pdf if kind=='pdf' else _scan_image)(content,out)
            finally:
                _PDF_LOCK.release()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('文件无法解析，请检查格式或另存后重试。') from exc
    if not out.pages:
        raise ValueError('未找到可读取的正文，请核对原件。')
    return out.pages
