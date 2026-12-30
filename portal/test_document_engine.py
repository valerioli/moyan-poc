"""Standalone extraction checks. Never request external documents."""
import io
import os
import re
import unittest
import zipfile

import document_engine as de


def package(parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for path,content in parts.items():
            z.writestr(path, content)
    return out.getvalue()


class Documents(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(de.extract('a.txt','中试计划'.encode('gb18030'))[0]['text'],'中试计划')
        self.assertEqual(de.extract('a.unknown',b'text'),[])
        for raw in [b'',b'x'*24001]:
            with self.assertRaises(ValueError):de.extract('a.txt',raw)

    def test_word(self):
        cell = lambda s:f'<tc><p><r><t>{s}</t></r></p></tc>'
        r1 = '<tr>'+cell('申报单位')+cell('模拟公司')+'</tr>'
        r2 = '<tr>'+cell('核心专利')+cell('')+'</tr>'
        r3 = '<tr>'+cell('申请轨道')+'<tc><p><sdt><sdtPr><checked val="true"/></sdtPr><sdtContent><r><t>□ II</t></r></sdtContent></sdt></p></tc></tr>'
        table = f'<document><body><tbl>{r1}{r2}{r3}</tbl><p><del><r><t>删去</t></r></del></p></body></document>'
        raw = package({'word/document.xml':table})
        self.assertEqual(de.extract('a.docx',raw)[0]['text'],'申报单位：模拟公司\n核心专利：\n申请轨道：☑ II')

    def test_sheets(self):
        raw = package({'xl/workbook.xml':'<book><sheet name="数据"/></book>',
                       'xl/worksheets/sheet1.xml':'<sheet><row><c t="s" r="A1"><v>0</v></c><c s="0" r="B1"><v>61</v></c><c r="C1" s="1"><f>2*3</f><v>6</v></c></row></sheet>',
                       'xl/sharedStrings.xml':'<root><si><t>日期</t></si></root>',
                       'xl/styles.xml':'<root><cellXfs><xf numFmtId="14"/></cellXfs></root>'})
        self.assertEqual(de.extract('a.xlsx',raw)[0]['text'],'A1 日期 | B1 1900-03-01 | C1 6 [=2*3]')

    def test_slides(self):
        slide='<root><p><r><t>{}</t></r></p></root>'
        raw=package({'ppt/slides/slide2.xml':slide.format('先'),'ppt/slides/slide11.xml':slide.format('后')})
        self.assertEqual([p['text'] for p in de.extract('a.pptx',raw)],['先','后'])
        with self.assertRaises(ValueError):de.extract('a.pptx',raw,max_pages=1)

    def test_corrupt(self):
        for bad in (b'text',package({'word/document.xml':'<!DOCTYPE x><x/>'})):
            with self.assertRaises(ValueError):de.extract('a.docx',bad)
        with self.assertRaises(ValueError):de.extract('a.txt',b'abc',timeout=-1)

    @unittest.skipUnless(de.capabilities()['pdf'],'Optional PyMuPDF')
    def test_pdf(self):
        import pymupdf
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((40,50),'Independent sample 123')
            payload = pdf.tobytes()
        self.assertEqual(de.extract('trial.pdf',payload)[0]['text'],'Independent sample 123')
        with self.assertRaises(ValueError):de.extract('bad.pdf',b'not a document')

    @unittest.skipUnless(de.capabilities()['image'],'Optional native OCR and local traineddata')
    def test_offline_ocr(self):
        import pymupdf
        with pymupdf.open() as pdf:
            page=pdf.new_page(width=420,height=145)
            page.insert_text((40,76),'TRIAL 2026',fontsize=36)
            image=page.get_pixmap(matrix=pymupdf.Matrix(2,2)).tobytes('png')
        with pymupdf.open() as pdf:
            page=pdf.new_page(width=420,height=145)
            page.insert_image(page.rect,stream=image)
            scan=pdf.tobytes()
        for name,content in (('a.png',image),('scan.pdf',scan)):
            p=de.extract(name,content)[0]
            self.assertIn('2026',re.sub(r'\s','',p['text']))
            self.assertIn('OCR',p['status'])
