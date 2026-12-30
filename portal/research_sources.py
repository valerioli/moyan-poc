"""Reviewer-scoped discovery of public, project-specific evidence.

Raw files are outside the web tree. Only public vocabulary and explicitly
reviewed identifiers leave the service. Neither a search hit nor a document
matching in topic is treated as verification of an application's claims.
"""
from __future__ import annotations

import concurrent.futures
import copy
import datetime
import hashlib
import html
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request


# Each facet is independent. Combinations are built from local matches, not
# from a fixed one-query-per-industry classification or slices of the BP.
_METHOD = (
    ("双极膜电渗析", "bipolar membrane electrodialysis", r"双极膜|\bBMED\b|bipolar membrane"),
    ("渗透汽化", "pervaporation", r"渗透[汽气]化|pervaporation"),
    ("膜蒸馏", "membrane distillation", r"膜蒸馏|membrane distillation"),
    ("电渗析", "electrodialysis membrane", r"电渗析|electrodialysis"),
    ("有机溶剂纳滤膜", "organic solvent nanofiltration", r"耐溶剂|有机溶剂纳滤|\bOSN\b"),
    ("纳滤膜", "nanofiltration membrane", r"纳滤|nanofiltration"),
    ("超滤膜", "ultrafiltration membrane", r"超滤|ultrafiltration"),
    ("反渗透", "reverse osmosis membrane", r"反渗透|reverse osmosis"),
    ("正渗透", "forward osmosis membrane", r"正渗透|forward osmosis"),
    ("微滤膜", "microfiltration membrane", r"微滤|microfiltration"),
    ("质子交换膜", "proton exchange membrane", r"质子交换|\bPEM\b|proton exchange"),
    ("阴离子交换膜", "anion exchange membrane", r"阴离子交换|\bAEM\b|anion exchange"),
    ("离子交换膜", "ion exchange membrane", r"离子交换|ion exchange"),
    ("气体分离膜", "gas separation membrane", r"气体分离|气体渗透|gas separation|二氧化碳分离"),
    ("气体脱水", "gas dehydration membrane", r"气体脱水|天然气脱水"),
    ("隔膜", "battery separator", r"电池隔膜|锂电隔膜|battery separator"),
    ("声学透气膜", "acoustic vent membrane", r"防水透声|声学透气"),
    ("氢气分离膜", "hydrogen separation membrane", r"氢气分离|氢气提纯|hydrogen separation"),
    ("分子筛膜", "zeolite membrane", r"分子筛膜|沸石膜|zeolite membrane"),
    ("光学保护膜", "optical protective film", r"光学膜|光学保护膜|偏光片|optical film"),
    ("阻隔膜", "barrier film", r"阻隔膜|barrier film"),
    ("防水透气膜", "waterproof breathable membrane", r"防水透气"),
    ("血液透析膜", "haemodialysis membrane", r"血液透析|血液净化|hemodialysis"),
)
_MATERIAL = (
    ("分子筛膜", "zeolite membrane", r"分子筛|沸石|zeolite"),
    ("全氟磺酸", "perfluorosulfonic acid", r"全氟磺酸|\bPFSA\b|perfluorosulfonic"),
    ("芳纶", "aramid", r"芳纶|aramid"),
    ("陶瓷", "ceramic", r"陶瓷|ceramic"),
    ("聚酰胺", "polyamide", r"聚酰胺|polyamide"),
    ("聚酰亚胺", "polyimide", r"聚酰亚胺|polyimide"),
    ("聚偏氟乙烯", "PVDF", r"聚偏氟乙烯|\bPVDF\b"),
    ("聚四氟乙烯", "PTFE", r"聚四氟乙烯|\be?PTFE\b"),
    ("氧化石墨烯", "graphene oxide", r"氧化石墨烯|graphene oxide"),
    ("共价有机框架", "covalent organic framework", r"共价有机框架|\bCOF\b"),
    ("金属有机框架", "metal organic framework", r"金属有机框架|\bMOF\b"),
    ("聚乙烯", "polyethylene", r"聚乙烯|polyethylene"),
    ("中空纤维", "hollow fiber", r"中空纤维|hollow fib"),
)
_USE = (
    ("硫酸钠", "sodium sulfate", r"硫酸钠|Na2SO4|sodium sul[fp]h?ate"),
    ("乙醇脱水", "ethanol dehydration", r"乙醇|ethanol"),
    ("异丙醇", "isopropanol", r"异丙醇|isopropanol"),
    ("盐湖提锂", "lithium extraction", r"盐湖提锂|提锂"),
    ("固态电池", "solid state battery", r"固态电池|solid state battery"),
    ("液流电池", "flow battery", r"液流电池|flow battery"),
    ("燃料电池", "fuel cells", r"燃料电池|fuel cell"),
    ("电解水制氢", "water electrolysis", r"电解水|电解制氢|water electrolysis"),
    ("二氧化碳捕集", "carbon dioxide capture", r"二氧化碳|CO2|碳捕集|carbon dioxide"),
    ("天然气", "natural gas", r"天然气|natural gas"),
    ("海水淡化", "seawater desalination", r"海水淡化|seawater"),
    ("印染废水", "textile wastewater", r"印染|textile wastewater"),
    ("工业废水", "industrial wastewater", r"工业废水|industrial wastewater"),
    ("光伏", "photovoltaic", r"光伏|photovoltaic"),
    ("半导体", "semiconductor", r"半导体|semiconductor"),
    ("锂电池", "lithium ion", r"锂电|lithium ion"),
)
_PATENT = re.compile(r"(?:US|CN|JP|EP|KR|WO|DE|GB|FR|CA|AU)\d{5,13}[A-Z]\d?", re.I)
_HOSTS = {
    "api.crossref.org", "api.openalex.org", "api.openaire.eu",
    "www.ebi.ac.uk", "www.cninfo.com.cn", "static.cninfo.com.cn",
    "patents.google.com", "cn.bing.com", "www.sogou.com",
}
_MAX_DOCUMENT = 12 * 1024 * 1024
_MAX_TOTAL = 72 * 1024 * 1024
_AGENT = "Moyan/1.0 (https://membrane.cvunicorn.com)"
_LOCK = threading.Lock()
_NEXT = {}


def _clean(s, n=350):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]{1,1500}>", " ", str(s or "")))).strip()[:n]


def _vetted(raw, limit=65):
    s = str(raw or "").strip()
    if not 2 <= len(s) <= limit or not re.fullmatch(r"[\w一-鿿.\u00b7（()）&-]+(?: [\w一-鿿.\u00b7（()）&-]+){0,7}", s):
        return ""
    if re.search(r"\d{8,}|(?:https?|www\.)|(?:电话|身份证|住址|密钥|配方|密码)", s, re.I):
        return ""
    return s


def _values(d, k):
    v = d.get(k, [])
    return v[:6] if isinstance(v, list) else []


def plan(project, pages, approved=None):
    """Return only terms eligible for outbound searches. Ignore arbitrary URLs."""
    approved = approved if isinstance(approved, dict) else {}
    content = [project.get(k) for k in ("title", "field", "summary", "need", "marketPlan")]
    content.extend(d.get("text", "")[:10000] for d in pages[:160] if isinstance(d, dict))
    text = unicodedata.normalize("NFKC", "\n".join(s for s in content if isinstance(s, str)))[:500000]
    matches = [next((i[:2] for i in entries if re.search(i[2], text, re.I)), None)
               for entries in (_METHOD, _MATERIAL, _USE)]
    method, material, use = matches
    if method and method[0] in ("双极膜电渗析", "电渗析", "质子交换膜", "离子交换膜") and material and material[0] not in ("全氟磺酸", "中空纤维"):
        material = None
    import evidence_checks
    special=evidence_checks.focus(str(project.get('title') or '')) or evidence_checks.focus(text[:1400])
    if special:
        _, phrase, family, topic, _=evidence_checks.ROUTES[special]
        method=(family,phrase)
        material=use=None
    parts = list(dict.fromkeys(i for i in (material, method, use) if i))
    terms = [s for a in _values(approved, "terms") if (s := _vetted(a))]
    if method or material:
        cn = " ".join(i[0] for i in parts)
        en = " ".join(i[1] for i in parts)
        main = (method or material)[0]
        if method and material and method[1].endswith(" membrane") and material[1].endswith(" membrane"):
            en = en.replace(" membrane ", " ", 1)
    else:
        en = cn = main = next(iter(terms), "")
    if special:
        cn=family+' '+topic
        parts.append((topic,''))
    patents = [str(a).upper() for a in _values(approved, "patents") if _PATENT.fullmatch(str(a))]
    companies = [s for a in _values(approved, "companies") if (s := _vetted(a, 60))]
    people = [{"name": n, "org": o} for a in _values(approved, "people") if isinstance(a, dict)
              and (n := _vetted(a.get("name"), 35)) and (o := _vetted(a.get("org"), 60))]
    return dict(zh=cn, en=en, main=main, terms=terms, patents=list(dict.fromkeys(patents)),
                companies=companies, people=people, facets=[i[0] for i in parts])


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _safe(url):
    try:
        u = urllib.parse.urlsplit(url)
        return _public_site(url) or _publication_url(u.path.rsplit("/", 1)[-1].removesuffix(".pdf"), url) or (u.scheme == "https" and u.netloc in _HOSTS and not u.fragment and
                not re.search(r"[\x00-\x20\\]|%0[ad]", url, re.I))
    except (TypeError, ValueError):
        return False


def _get(url, deadline, limit):
    if not _safe(url):
        raise ValueError("不支持的来源")
    host = urllib.parse.urlsplit(url).netloc
    with _LOCK:
        now = time.monotonic()
        delay = max(0, _NEXT.get(host, 0) - now)
        _NEXT[host] = now + delay + (2.1 if host == "patents.google.com" else 0.65)
    if delay > 0:
        time.sleep(min(delay, max(0, deadline - time.monotonic())))
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    req = urllib.request.Request(url, headers={"User-Agent": _AGENT, "Accept-Encoding": "identity"})
    client = urllib.request.build_opener(_NoRedirect())
    with client.open(req, timeout=min(15, max(1, left))) as resp:
        if resp.status != 200:
            raise ValueError("未取得完整正文")
        if int(resp.headers.get("Content-Length", 0) or 0) > limit:
            raise ValueError("超出归档大小")
        chunks, size = [], 0
        while size <= limit:
            if time.monotonic() > deadline:
                raise TimeoutError
            raw = resp.read(min(65536, limit + 1 - size))
            if not raw:
                break
            chunks.append(raw)
            size += len(raw)
        if not size or size > limit:
            raise ValueError("空响应或超出大小")
        return b"".join(chunks)


def _url(base, **params):
    return base + "?" + urllib.parse.urlencode(params)


def _searches(q):
    e, z = q["en"], q["zh"]
    entries = []

    def add(key, source, term, url):
        entries.append(dict(key=key, source=source, query=term, url=url))

    def patents(phrase, field="q"):
        inner = urllib.parse.urlencode({field: phrase})
        add("gp", "Google Patents", phrase, _url("https://patents.google.com/xhr/query", url=inner, exp=""))

    def papers(query, author=None):
        filters = {"query.title": query, "rows": 28, "select": "title,DOI,issued,author,publisher,is-referenced-by-count"}
        if author:
            filters.pop("query.title")
            filters.update({"query.author": author["name"], "query.affiliation": author["org"]})
        add("author" if author else "cr", "Crossref", query, _url("https://api.crossref.org/works", **filters))

    def filings(term):
        add("cninfo", "巨潮资讯", term, _url("https://www.cninfo.com.cn/new/fulltextSearch/full",
                                           searchkey=term, pageNum=1, pageSize=30, isfulltext="true"))

    if e:
        papers(e)
        entries.append(_web_search(q["main"]))
        entries.append(_web_search(z + " 设备 厂商", "sogou"))
        for term in q["facets"][:2]:
            if term != q["main"]:
                entries.append(_web_search(term))
        if q["main"] == "双极膜电渗析":
            entries.append(_web_search("双极膜"))
        add("oa", "OpenAlex", e, _url("https://api.openalex.org/works", search=e, per_page=12))
        add("epmc", "Europe PMC", e, _url("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                                         query=e, format="json", pageSize=20, resultType="core"))
        add("openaire", "OpenAIRE", e, _url("https://api.openaire.eu/graph/v4/research-products", search=e, pageSize=15))
        add("grant", "OpenAIRE Projects", e, _url("https://api.openaire.eu/graph/v4/projects", search=e, pageSize=15))
        patents(e)
        if z and z != e:
            patents(z)
            papers(z)
        if q["main"]:
            filings(q["main"])
    for code in q["patents"][:2]:
        entries.append(_web_search(code))
    for company in q["companies"][:3]:
        filings(company)
        entries.append(_web_search(company, "sogou"))
        patents(company, "assignee")
    for person in q["people"][:2]:
        phrase = person["name"] + " " + person["org"]
        papers(phrase, person)
        add("authorPMC", "Europe PMC", phrase,
            _url("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                 query='AUTH:"' + person["name"] + '" AND AFF:"' + person["org"] + '"',
                 format="json", pageSize=10, resultType="core"))
        add("authorOA", "OpenAlex", phrase, _url("https://api.openalex.org/works", search=phrase, per_page=10))
        patents(person["name"], "inventor")
    for term in q["terms"][:3]:
        if term not in (e, z):
            papers(term)
            entries.append(_web_search(term, "sogou"))
            patents(term)
    return entries


# Only approved public hosts are followed. Search listings, project text and
# arbitrary redirect targets are never used as unrestricted fetch destinations.
_PUBLIC_SITES = frozenset({
    "www.hpmat.com", "www.haipumat.com", "www.esep.co", "www.bipolar-plate.com",
    "www.sdtianwei.com", "en.sdtianwei.com", "www.hgjz.com.cn", "www.ceett.org.cn",
    "www.elecmem.com", "lanran.com.cn", "www.lanran.com.cn", "www.ionmem.com",
    "www.membranes.com.cn", "www.sepway-membrane.com", "www.shinsco.cn",
    "www.astom-corp.jp", "www.m-chemical.co.jp", "www.dupont.com", "pervatech.com",
    "www.pervatech.com", "www.nafion.com", "www.fumatech.com", "www.3m.com",
    "www.toraywater.com", "www.lgwatersolutions.com", "www.veoliawatertechnologies.com",
    "www.lanxess.com", "www.kochseparation.com", "www.fuelcellstore.com", "www.quintech.de",
    "www.mitsuichemicals.com", "www.jiuwu.com", "hgjz.cip.com.cn", "www.jim.org.cn",
    "www.toray.com", "www.sepro.com", "www.asahikasei.com", "www.nitto.com",
    "www.suntien.cn", "www.vontron.com", "www.synta.com.cn", "www.lenntech.com",
})
_PDF_LOCK = threading.Lock()


_PUBLICATION_HOST = "patentimages.storage.googleapis.com"


def _publication_url(code, url):
    if not _PATENT.fullmatch(code):
        return False
    return isinstance(url, str) and bool(re.fullmatch(
        r"https://patentimages\.storage\.googleapis\.com/(?:[0-9a-f]{2}/){3}[0-9a-f]{10,26}/"
        + re.escape(code) + r"\.pdf", url or ""))


def _pdf_patent(code, url, parent=""):
    if not _publication_url(code, url):
        return None
    return dict(kind="patent", code=code, source="专利公告 PDF", query=code,
                url=url, direct=not bool(parent), parent=parent, publicationPDF=True, rank=101)


def _known_publications(q):
    # Optional source locator index. Only specific approved publication numbers
    # may be resolved. Each PDF must be fetched and the front page checked anew.
    path = os.environ.get("MOYAN_PATENT_PDF_INDEX")
    if not path:
        return []
    source = Path(path)
    if not source.is_file() or source.stat().st_size > 250000:
        return []
    try:
        entries = json.loads(source.read_bytes())
    except (ValueError, OSError):
        return []
    if not isinstance(entries, dict):
        return []
    return [row for code in q["patents"] if (row := _pdf_patent(code, entries.get(code, "")))]


def _publication(entry, raw, q):
    if not raw.startswith(b"%PDF") or not _publication_url(entry["code"], entry["url"]):
        return None
    import pymupdf
    with _PDF_LOCK, pymupdf.open(stream=raw, filetype="pdf") as doc:
        cover = doc[0].get_text()[:24000]
        if entry["code"] not in re.sub(r"\s+", "", cover):
            return None
        claims_text = "\n".join(doc[i].get_text()[:15000] for i in range(1, min(len(doc), 8)))
    def piece(expr):
        found = re.search(expr, cover, flags=re.S)
        return re.sub(r"\s+", "", found[1]) if found else ""
    name = piece(r"\(54\)[^\n]{0,18}\n(.*?)\s*\(57\)") or entry["code"]
    holder = piece(r"\((?:73|71)\)\s*(?:专利权人|申请人)\s*([^\n]+)")
    abstract = piece(r"\(57\)\s*摘要\s*(.*?)\s*权利要求书")[:420]
    pubdate = piece(r"CN\s*\d+\s*[AB]\s*(\d{4}.\d\d.\d\d)")
    candidates = re.split(r"(?:^|\n)\s*\d{1,3}[.．](?!\d)", claims_text)
    claims = [re.sub(r"\s+", "", s.split('。', 1)[0]) + '。' for s in candidates[1:]
              if "。" in s and not re.search(r"权利要求[一二三四五\d]", s[:60])]
    refs = [re.sub(r"\s+", "", x) for x in re.findall(r"\b(?:CN|US|EP)\s+\d{6,13}\s+[ABU]\d?", cover)]
    institution = bool(re.search("大学|研究院|研究所", holder))
    relation = "未比对主体"
    if holder and q["companies"]:
        relation = "公告时名称相符" if q["companies"][0] == holder else "公告时名称有别，需核对许可或转让"
    return dict(title=name, patent=entry["code"], owner=holder, applicant="", publication=pubdate,
                status="授权公告，当前有效性待核" if "(73)" in cover else "公开文献，状态待核",
                claim=next(iter(claims), ""), independentCount=len(claims), page=2 if claims else 1,
                holderCheck=relation, institution=institution, caution="核对学校或研究机构许可链" if institution else "",
                coverageTerms=[v for v in q["facets"] if v in "".join(claims)],
                related=[dict(code=x, relation="公告引证", title=x, rank=3) for x in dict.fromkeys(refs) if x != entry["code"] and _PATENT.fullmatch(x)],
                excerpt=abstract or name, note="公告反映历史权属，现时法律状态须另查。独立权项为文本筛选候选。")


def _public_site(url):
    try:
        u = urllib.parse.urlsplit(url)
        return bool(u.scheme == "https" and not u.fragment and len(url) < 720 and
                    re.fullmatch(r"[a-z0-9][a-z0-9.-]{2,128}", u.netloc) and
                    (u.netloc in _PUBLIC_SITES or u.netloc.endswith((".gov.cn", ".gov", ".ac.cn", ".edu.cn", ".go.jp"))) and
                    not re.search(r"[\x00-\x20\\]|%0[ad]|\.{2}|%(?:2e|2f|5c)|(?:callback|next|redirect|url)=", url, re.I))
    except (TypeError, ValueError):
        return False


def _web_search(phrase, provider="rss"):
    base = ("https://cn.bing.com/search" if provider == "rss" else "https://www.sogou.com/web")
    fields = {"format": "rss", "q": phrase} if provider == "rss" else {"query": phrase}
    return dict(key=provider, source="Bing RSS" if provider == "rss" else "搜狗网页",
                query=phrase, url=_url(base, **fields))


def _web_hits(entry, raw):
    # Keep result URLs only from organic links returned in the search markup.
    text = raw.decode("utf-8", errors="replace")
    regex = r'<link>(https?://[^<]+)</link>' if entry["key"] == "rss" else r'(?:data-url|data-ourl|data-landurl|href)="(https?://[^"]{1,750})"'
    if "安全验证码" in text or "访问验证" in text or ("<rss" not in text and "搜狗搜索" not in text):
        raise ValueError("搜索未返回可用内容")
    links = {}
    for link in re.findall(regex, text, re.I):
        target = re.sub("^http://", "https://", html.unescape(link)).split("#")[0]
        if _publication_url(entry["query"], target):
            links[target] = _pdf_patent(entry["query"], target)
            continue
        if not _public_site(target) or target in links or urllib.parse.urlsplit(target).path in ("/", ""):
            continue
        target = urllib.parse.quote(target, safe=":/?&%=+~.()_-")
        if _public_site(target):
            links[target] = dict(kind="web", source=urllib.parse.urlsplit(target).hostname, url=target, query=entry["query"],
                                 discoveredBy=entry["source"], rank=2 if "product" in target.lower() else 1)
    return list(links.values())[:10]



# Documented contracts:
# https://openapi.qcc.com/dataApi/735
# https://docs.tavily.com/documentation/api-reference/endpoint/search
# The URLs persisted below are documentation links, never authenticated URLs.
def _corporate(name):
    return isinstance(name, str) and bool(re.fullmatch(
        r"[\u4e00-\u9fffA-Za-z（）() ]{2,48}(?:有限公司|股份公司|有限责任公司)", name))


def _optional_calls(q, approved):
    if not isinstance(approved, dict):
        return [], []
    search, registry = [], []
    technical = any(row[0] in q["facets"] for row in _METHOD + _MATERIAL)
    if os.getenv("MOYAN_ENABLE_TAVILY") == "1" and technical:
        # Only a normalized English phrase built from the public vocabulary,
        # never a custom term, an abstract, an organization or a person's name.
        search.append(dict(key="tavily", source="Tavily", query=q["en"],
                           url="https://docs.tavily.com/documentation/api-reference/endpoint/search"))
    if os.getenv("MOYAN_ENABLE_QCC_735") == "1":
        name = next((n for n in q["companies"] if _corporate(n)), "")
        if name:
            registry.append(dict(key="qcc735", kind="registry", source="企查查 735", query=name,
                                 url="https://openapi.qcc.com/dataApi/735"))
    return search, registry


def _optional_transport(host, path, headers, body, end):
    # Direct TLS only. Never forward credentials on redirects or retry a charge.
    left = end - time.monotonic()
    if left <= 0:
        raise TimeoutError
    conn = http.client.HTTPSConnection(host, timeout=min(12, left))
    conn.set_debuglevel(0)
    try:
        conn.request("GET" if body is None else "POST", path, body=body, headers=headers)
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError("未获服务响应")
            buf = bytearray()
            while len(buf) <= 2_000_000:
                if time.monotonic() >= end:
                    raise TimeoutError
                chunk = response.read(32768)
                if not chunk:
                    return json.loads(buf)
                buf.extend(chunk)
            raise ValueError("响应过长")
    finally:
        conn.close()


def _registry_extract(data, name):
    # Explicitly minimized. No natural-person, address, tax or contact fields.
    record = data.get("Result")
    if str(data.get("Status")) != "200" or not isinstance(record, dict):
        raise ValueError("未取得工商结果")
    if not _corporate(name) or name != record.get("Name"):
        raise ValueError("主体未精确匹配")
    fields = {k: _clean(record[k], 60) for k in ("Name", "Status", "StartDate", "RegistCapi", "Province",
                                                  "UpdatedDate", "CreditCode") if isinstance(record.get(k), str)}
    if not fields.get("Status"):
        raise ValueError("未取得登记状态")
    owners = []
    for partner in (record.get("Partners") or [])[:100]:
        if not isinstance(partner, dict) or not _corporate(partner.get("StockName")):
            continue
        percent = str(partner.get("StockPercent") or "")
        owners.append(dict(name=partner["StockName"],
                           percent=percent if re.fullmatch(r"\d{1,3}(?:\.\d{1,8})?%?", percent) else ""))
    return dict(registration=fields, corporateShareholders=owners,
                title=name + " · 企业工商登记摘录", excerpt="登记状态 " + fields["Status"],
                note="仅存获准主体的登记摘要与公司股东。登记股东不等于实际控制人。")


def _tavily_extract(data, phrase):
    rows = data.get("results")
    if not isinstance(rows, list):
        raise ValueError("未取得检索结果")
    links = {}
    for result in rows[:8]:
        url = result.get("url") if isinstance(result, dict) else None
        if not isinstance(url, str) or not _public_site(url):
            continue
        parsed = urllib.parse.urlsplit(url)
        if parsed.query or parsed.path in ("", "/"):
            continue
        target = urllib.parse.quote(url, safe=":/%=+~.()_-")
        if _public_site(target):
            links[target] = dict(kind="web", source=parsed.hostname, url=target, query=phrase,
                                 discoveredBy="Tavily", rank=3)
    return list(links.values())


def _optional_fetch(entry, end, *, credentials=None):
    # All exceptions are converted to constant messages at the call site.
    # Never put headers, provider payloads or request URLs in logs or archives.
    def credential(key):
        val = os.getenv(key, "") if credentials is None else credentials.get(key, "")
        if not re.fullmatch(r"[\x21-\x7e]{8,256}", val):
            raise LookupError
        return val

    phrase = entry["query"]
    headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
    if entry["key"] == "qcc735":
        app = credential("QCC_APP_KEY")
        secret = credential("QCC_SECRET_KEY")
        stamp = str(int(time.time()))
        token = hashlib.md5((app + stamp + secret).encode("utf8")).hexdigest().upper()
        headers.update(Timespan=stamp, Token=token)
        response = _optional_transport("api.qichacha.com", _url("/ECIInfoVerify/GetInfo", key=app, searchKey=phrase),
                                       headers, None, end)
        details = _registry_extract(response, phrase)
        links = []
        sensitive = [app, secret, token]
    elif entry["key"] == "tavily":
        key = credential("TAVILY_API_KEY")
        headers.update({"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        body = json.dumps(dict(query=phrase, search_depth="basic", max_results=8, auto_parameters=False,
                               include_answer=False, include_raw_content=False)).encode("utf8")
        response = _optional_transport("api.tavily.com", "/search", headers, body, end)
        links = _tavily_extract(response, phrase)
        details = dict(kind="index", title="公开网页候选链接", urls=[x["url"] for x in links],
                       excerpt="可复核链接 " + str(len(links)) + " 项")
        sensitive = [key]
    else:
        raise ValueError("来源未启用")
    projected = dict(details, projection=True, query=phrase, source=entry["source"])
    text = json.dumps(projected, ensure_ascii=False, sort_keys=True)
    if any(s in urllib.parse.unquote(text) or s in text for s in sensitive):
        raise ValueError("响应包含受限字段")
    return text.encode("utf8"), details, links


def _distinct_terms(queries, body):
    return [s for s in queries if s and s.lower() in body.lower()]


def _web_content(entry, raw, q):
    if raw.startswith(b"%PDF"):
        result = _filing(dict(entry, title=entry["source"] + " 公开资料"), raw, q)
        if result:
            result["note"] = "公开机构或企业 PDF，页码按原件。需核对版本和适用工况。"
        return result
    head = raw[:3000].decode("ascii", "ignore")
    codec = "gb18030" if re.search(r"charset=.?gb", head, re.I) else "utf-8"
    text = raw.decode(codec, errors="replace")
    title_tag = re.search(r"<title\b[^>]*>(.*?)</title\s*>", text, re.I | re.S)
    if not title_tag or len(raw) < 450:
        return None
    title = _clean(title_tag[1], 165)
    text = re.sub(r'<(script|style|svg|noscript)\b.*?</\1\s*>', ' ', text, flags=re.I | re.S)
    body = _clean(text, 110000)
    if len(body) < 170 or re.search(r"captcha|验证中心|安全验证|Access Denied|error 404", title, re.I):
        return None
    terms = list(q["facets"]) + q["terms"] + q["companies"]
    if q["main"] == "双极膜电渗析":
        terms.append("双极膜")
    hits = _distinct_terms(terms, body)
    if not hits and _overlap(q, body) < 2:
        return None
    terms = hits or sorted(_tokens(q["en"]), key=lambda term: (-len(term), term))
    at = next((body.lower().index(s.lower()) for s in terms if s.lower() in body.lower()), 0)
    measurements = re.findall(r"[^。！？；]{0,45}\d+(?:\.\d+)?\s*(?:mA/cm|kg/m|mol/L|MPa|kPa|℃|元/|V\b|m²)[^。！？；]{0,72}", body, re.I)
    return dict(title=title, excerpt=body[max(0, at - 58):at + 495],
                measurements=[_clean(s, 135) for s in measurements[:4]],
                coverageTerms=hits, note="公开网页原件，产品与工程信息需按版本和工况核实。")


def _related(text, q):
    refs = {}
    for m in re.finditer(r'<tr itemprop="(similarDocuments|backwardReferences(?:Orig)?|forwardReferences(?:Orig)?)"[^>]*>(.*?)</tr>', text, re.S):
        code = _attr(m[2], "publicationNumber")
        title = _attr(m[2], "title")
        score = _overlap(q, title)
        if _PATENT.fullmatch(code) and title and score >= 2:
            refs[code] = dict(code=code, title=title, relation=m[1], rank=score)
    return sorted(refs.values(), key=lambda v: -v["rank"])[:5]


def _expand(items, q):
    """A second scan starts from named entities and prior art in round one."""
    known = {item.get("patent") for item in items}
    patents, names, targets = {}, {}, {}
    for item in items:
        if item["kind"] == "patent":
            for r in item.get("related", []):
                if r["code"] not in known:
                    hit = _patent_entry(r["code"], r["title"], rank=r["rank"])
                    patents[r["code"]] = dict(hit, parent=item["id"], relation=r["relation"])
            name = _vetted(item.get("owner"))
            if name and re.search(r"corp|industr|company|limited|ltd|ag\b|企业|公司", name, re.I):
                names[name] = item["id"]
        if item["kind"] == "filing":
            stock = item.get("code", "")
            if re.fullmatch(r"\d{6}", stock):
                targets[stock] = item["id"]
    tasks = []
    for name, origin in list(names.items())[:2]:
        tasks.append(dict(_web_search(name + " " + q["main"], "sogou"), parent=origin))
    for stock, origin in list(targets.items())[:2]:
        tasks.append(dict(key="cninfo", source="巨潮资讯", query=q["main"], stock=stock, parent=origin,
                          url=_url("https://www.cninfo.com.cn/new/fulltextSearch/full", searchkey=stock + " 年度报告",
                                   pageNum=1, pageSize=20, isfulltext="true")))
    return tasks, sorted(patents.values(), key=lambda p: -p["rank"])[:4]


def _tokens(s):
    return set(re.findall("[a-z0-9]{3,}", s.lower())) - {"membrane", "membranes", "the", "and", "for", "from", "with"}


def _overlap(q, text):
    raw = text.lower()
    keywords = _tokens(q["en"])
    matches = sum(word in raw for word in keywords)
    cn = [a for a in q["facets"] if a and a in text]
    if cn:
        matches += 2 * len(cn)
    for key in q["terms"] + q["companies"]:
        if key.lower() in raw:
            matches += 4
    if q["main"] == "双极膜电渗析" and "双极膜" in text:
        matches += 2
    return matches


def _doi(d):
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", d or "", flags=re.I).strip().lower()
    return s if re.fullmatch(r"10\.\d{4,9}/[-._;()/:a-z0-9]{2,160}", s) and ".." not in s else ""


def _patent_entry(code, query, direct=False, rank=0):
    lang = "zh" if code.startswith("CN") else "en"
    return dict(kind="patent", code=code, query=query, direct=direct, source="Google Patents", rank=rank,
                url=f"https://patents.google.com/patent/{code}/{lang}")


def _author_matches(people, authors):
    def canon(x):
        return re.sub(r"\s+", "", str(x or "")).casefold()
    return any(canon(person["name"]) == canon(author) and canon(person["org"]) in canon(affiliation)
               for person in people for author, affiliation in authors)


def _extract_links(entry, data, q):
    key, query = entry["key"], entry["query"]
    found = []

    def paper(d, t, pmcid="", open_access=False):
        doi = _doi(d)
        title = _clean(t, 400)
        rank = _overlap(q, title)
        if not doi or not title or (rank < 2 and key not in ("author", "authorPMC", "authorOA")):
            return
        if open_access and re.fullmatch(r"PMC\d{3,12}", pmcid or ""):
            url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
            found.append(dict(kind="open", source="Europe PMC", pmcid=pmcid, doi=doi, title=title, rank=rank, query=query, url=url))
        found.append(dict(kind="paper", source="Crossref", doi=doi, title=title, rank=rank, query=query,
                          authorLookup=key == "author",
                          matchedIndex=entry["url"] if key in ("authorPMC", "authorOA") else "",
                          url="https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="/")))

    if key in ("cr", "author"):
        for row in data["message"]["items"]:
            paper(row.get("DOI"), (row.get("title") or [""])[0])
    elif key in ("oa", "authorOA"):
        for row in data["results"]:
            if key == "authorOA":
                authors = [((a.get("author") or {}).get("display_name", ""),
                            " ".join(i.get("display_name") or "" for i in a.get("institutions") or []))
                           for a in row.get("authorships") or []]
                if not _author_matches(q["people"], authors):
                    continue
            paper(row.get("doi"), row.get("display_name"))
    elif key in ("epmc", "authorPMC"):
        for row in data["resultList"]["result"]:
            if key == "authorPMC":
                authors = [(a.get("fullName", ""), " ".join(i.get("affiliation") or "" for i in
                            (a.get("authorAffiliationDetailsList") or {}).get("authorAffiliation") or []))
                           for a in (row.get("authorList") or {}).get("author") or []]
                if not _author_matches(q["people"], authors):
                    continue
            paper(row.get("doi"), row.get("title"), row.get("pmcid"), row.get("isOpenAccess") == "Y")
    elif key == "openaire":
        for row in data["results"]:
            identifier = next((d.get("value") for d in (row.get("pids") or []) if d["scheme"] == "doi"), "")
            paper(identifier, row.get("mainTitle"))
    elif key == "gp":
        for cluster in data["results"].get("cluster") or []:
            for hit in cluster.get("result", []):
                code = (hit.get("id", "") + "//").split("/")[1]
                row = hit.get("patent") or {}
                title, snippet = _clean(row.get("title")), _clean(row.get("snippet"), 900)
                rank = _overlap(q, title) * 3 + _overlap(q, snippet)
                if query in q["companies"] and query in _clean(row.get("assignee")):
                    rank += 10
                if any(query == x["name"] and query in _clean(row.get("inventor")) and
                       x["org"] in _clean(row.get("assignee")) for x in q["people"]):
                    rank += 10
                if _PATENT.fullmatch(code) and rank >= 2:
                    found.append(_patent_entry(code, query, rank=rank))
    elif key == "cninfo":
        for row in data.get("announcements") or []:
            path = row.get("adjunctUrl", "")
            title = _clean(row.get("announcementTitle"))
            if not re.fullmatch(r"finalpage/\d{4}-\d{2}-\d{2}/\d{4,18}\.[pP][dD][fF]", path or ""):
                continue
            rank = 3 * bool(re.search(r"年度报告|招股说明书|重大资产|交易报告书|发行股份|问询函", title))
            rank += 5 * (query in title) + (1 if "膜" in title else 0)
            if rank > 0:
                found.append(dict(kind="filing", source="巨潮资讯", code=_clean(row.get("secCode")), title=title,
                                  query=query, rank=rank, url="https://static.cninfo.com.cn/" + path))
    elif key == "grant":
        for row in data.get("results", []):
            id_ = row.get("id", "")
            if re.fullmatch(r"[\w]{1,32}::[a-f0-9]{32}", id_):
                found.append(dict(kind="grant", source="OpenAIRE Projects", code=row.get("code"), query=query,
                                  title=_clean(row.get("title")), rank=_overlap(q, str(row.get("title"))),
                                  projectId=id_, url=_url("https://api.openaire.eu/graph/v4/projects", search=row.get("code") or row.get("title") or id_, pageSize=5)))
    return found


def _attr(raw, key):
    m = re.search(r'<([a-z]+)\b[^>]*\bitemprop="' + key + r'"[^>]*>(.*?)</\1\s*>', raw, re.I | re.S)
    return _clean(m[2], 650) if m else ""


def _patent(entry, raw, q):
    if entry.get("publicationPDF"):
        return _publication(entry, raw, q)
    text = raw.decode("utf8", errors="replace")
    title, status, owner = [_attr(text, key) for key in ("title", "status", "assigneeCurrent")]
    actual = re.sub(r"\s+", "", _attr(text, "publicationNumber"))
    if not title or actual != entry["code"] or not re.search(r'itemprop="(?:claims|abstract)"', text):
        return None
    part = re.search(r'<section\s+itemprop="claims"[^>]*>(.+?)</section>', text, re.S | re.I)
    independent = []
    if part:
        blocks = re.split(r'<(?:div class="claim"|claim\s)[^>]*(?:num|id)="[^"]+"[^>]*>', part[1], flags=re.I)
        for block in blocks[1:]:
            t = _clean(re.sub(r'<span class="google-src-text">.*?</span>', "", block, flags=re.S), 32000)
            if t and not re.search(r"权利要求\s*[0-9一二三四五]|任一项权利要求|\bclaims?\s+(?:\d|one\b)|(?:previous|preceding|foregoing) claims?", t, re.I):
                independent.append(t)
    title = _clean(title)
    summary = _attr(text, "abstract") or (independent[0] if independent else "")
    if not entry.get("direct") and _overlap(q, " ".join([title, summary, owner])) < 2:
        return None
    uni = bool(re.search(r"大学|研究院|研究所|高校|universit|institute of|academy of", owner, re.I))
    target = q["companies"][0] if q["companies"] else ""
    ref = "指定公开文献" if entry.get("direct") else "检索先例"
    relation = ("名称相符" if owner == target else "名称有别，需核对转让或许可") if owner and target else "未比对主体"
    caution = "高校或科研机构持有，仅在项目主张持权时核验许可链" if uni else ""
    link = next((url for url in re.findall(r'https://patentimages[^"<> ]{1,170}\.pdf', text)
                 if _publication_url(entry["code"], url)), "")
    return dict(title=title, related=_related(text, q), originalPDF=link, owner=owner, status=status or "待查", applicant=_attr(text, "assigneeOriginal"),
                publication=_attr(text, "datePublished"), patent=entry["code"], claim=(independent or [""])[0],
                independentCount=len(independent), holderCheck=relation, institution=uni, caution=caution,
                coverageTerms=[t for t in q["facets"] if t in " ".join(independent)],
                excerpt=_clean(summary, 540), note=ref + "，状态由公开索引列示，须核登记簿。独立权项为文本筛选候选。")


def _paper(entry, raw, q):
    d = json.loads(raw)["message"]
    doi, t = _doi(d.get("DOI")), _clean((d.get("title") or [""])[0], 450)
    if not doi or doi != entry["doi"] or not t:
        return None
    authors = d.get("author") or []
    people = []
    for a in authors:
        full = " ".join(str(a.get(k) or "") for k in ("given", "family", "name")).strip()
        aff = [_clean(i.get("name")) for i in a.get("affiliation") or ()]
        people.append((full, " ".join(aff)))
    match = bool(entry.get("matchedIndex")) or _author_matches(q["people"], people)
    if entry.get("authorLookup") and not match:
        return None
    publisher = _clean(d.get("publisher"), 100)
    date = "-".join(str(a) for a in (d.get("issued", {}).get("date-parts") or [[]])[0])
    first = "、".join(name for name, org in people[:3] if name)
    excerpt = _clean(d.get("abstract"), 500)
    journal = _clean((d.get("container-title") or [""])[0], 150)
    if not excerpt:
        excerpt = " · ".join(v for v in [first, journal, date, publisher, doi] if v)
    notice = [a for a in d.get("update-to", []) if "retract" in str(a.get("type", "")).lower()]
    return dict(title=t, publication=date, authors=first, journal=journal, publisher=publisher,
                citedBy=d.get("is-referenced-by-count"), authorOrgMatch=match, retractionNotice=bool(notice or re.search(r"\bretract(?:ion|ed)\b", t, re.I)),
                landing="https://doi.org/" + doi, excerpt=excerpt, note="出版方元数据，仅作检索线索。撤稿信息须核原刊。")


def _grant(entry, raw, q):
    d = json.loads(raw)
    d = next((row for row in d.get("results", []) if row.get("id") == entry["projectId"]), {})
    if not d:
        return None
    title = _clean(d.get("title") or entry["title"])
    desc = _clean(d.get("summary") or d.get("description") or d.get("abstract"), 550)
    if not title or _overlap(q, title + " " + desc) < 2:
        return None
    return dict(title=title, excerpt=desc or title, fundingCode=d.get("code"), publication=d.get("startDate"),
                note="相关公开立项线索，不能证明本项目已获资助或排除市级重复资助。")


def _filing(entry, raw, q):
    if not raw.startswith(b"%PDF"):
        return None
    try:
        import pymupdf
    except ImportError:
        return None
    with _PDF_LOCK, pymupdf.open(stream=raw, filetype="pdf") as doc:
        for idx in range(min(len(doc), 280)):
            body = re.sub(r"\s+", "", doc[idx].get_text()[:50000])
            terms = [entry["query"]] + list(q["facets"])
            if q["main"] == "双极膜电渗析":
                terms += ["双极膜"]
            body_lower = body.lower()
            terms = [re.sub(r"\s+", "", t.lower()) for t in terms if t]
            m = next((body_lower.find(t) for t in terms if t and t in body_lower), -1)
            if m < 0 and entry.get("kind") == "web" and _overlap(q, body_lower) >= 2:
                tokens = sorted(_tokens(q["en"]), key=lambda t: (-len(t), t))
                m = next((body_lower.find(t) for t in tokens if t in body_lower), -1)
            if m >= 0:
                return dict(title=entry["title"], page=idx + 1, excerpt=body[max(0, m - 92):m + 185],
                            note="上市公司披露，页码按 PDF 原件。与申报主张分开核对。")
    return None


def _open(entry, raw, q):
    xml = raw.decode("utf8", errors="replace")
    x = re.search(r"<abstract\b[^>]*>(.+?)</abstract>", xml, re.S)
    if not x or "<article" not in xml or entry["doi"] not in xml.lower():
        return None
    abstract = _clean(x[1], 650)
    return dict(title=entry["title"], excerpt=abstract, landing="https://doi.org/" + entry["doi"],
                note="开放获取原文。仅当材料、工况和测试方法一致时才可数值比较。")


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _save(path, blob):
    name = path.with_name("." + secrets.token_hex(12) + ".part")
    name.write_bytes(blob)
    os.replace(name, path)


def _json(file, obj):
    _save(file, json.dumps(obj, ensure_ascii=False, indent=2).encode())


def _candidates(found, q):
    all_rows = [_patent_entry(code, code, True, 100) for code in q["patents"]] + _known_publications(q)
    seen = set(x["url"] for x in all_rows)
    # Preserve one archive per study even where several indexes point to it.
    studies = set()
    for category, cap in [("web", 7), ("grant", 4), ("filing", 6), ("open", 4), ("patent", 7), ("paper", 23)]:
        rows = sorted([r for r in found if r["kind"] == category],
                      key=lambda x: (not (x.get("matchedIndex") or x.get("authorLookup")), -x["rank"], x["url"]))
        count = 0
        for r in rows:
            if r["url"] in seen or r.get("doi") in studies:
                continue
            all_rows.append(r)
            seen.add(r["url"])
            if r.get("doi"):
                studies.add(r["doi"])
            count += 1
            if count >= cap:
                break
    return all_rows


_SCAN_PHASES = {(1, True): (0, 15), (1, False): (15, 52),
                (2, True): (52, 65), (2, False): (65, 85)}
_RECENT_FIELDS = ("at", "kind", "source", "title", "sha256")


def _scan_group(row, q):
    """Assign an operation to one workstream, independent of the outcome."""
    kind, key, term = row.get("kind"), row.get("key"), row.get("query", "")
    if kind == "patent" or key == "gp" or (key in ("rss", "sogou") and _PATENT.fullmatch(term)):
        return "patent"
    if kind == "filing" or key == "cninfo":
        return "market"
    if (kind == "registry" or key in ("qcc735", "author", "authorPMC", "authorOA")
            or row.get("authorLookup") or row.get("matchedIndex") or term in q["companies"]):
        return "company"
    return "tech"


def collect(project, pages, folder, progress=None, *, online=True, deadline=None, approved=None, public_plan=None):
    """Run in a private job directory. Deadlines are absolute monotonic values."""
    start = time.monotonic()
    end = min(start + 950, deadline if deadline is not None else start + 900)
    root = Path(folder)
    original_dir = root / "originals"
    original_dir.mkdir(parents=True, exist_ok=True)
    if original_dir.is_symlink() or original_dir.resolve().parent != root.resolve():
        raise ValueError("Invalid archive folder")
    q = plan(project, pages, approved) if public_plan is None else public_plan
    result = dict(started=_now(), plan=q, queries=[], searches=[], items=[], errors=[], events=[], status="准备")
    errors, items, searches = result["errors"], result["items"], result["searches"]
    total_bytes = 0
    lock = threading.Lock()
    seen = set()
    cancelled = threading.Event()
    limited = set()
    round_no = 1
    pct = 0
    # Search attempts and resulting archives are separate metrics. The former
    # grow when discovery schedules new work. Only distinct sources count as hits.
    bygroup = {k: dict(done=0, total=0) for k in ("tech", "market", "patent", "company")}
    counts = dict.fromkeys(("paper", "open", "grant", "web", "filing", "patent", "registry"), 0)

    def emit(msg, done=0, total=0):
        event = dict(message=msg, round=round_no, count=done, total=total, captured=len(items), at=_now(),
                     elapsed=round(time.monotonic() - start, 2), pct=pct, counts=counts.copy(),
                     patentChecks=sum(bool(x.get('patent')) for x in items if x.get('kind')=='patent'),
                     patentGaps=sum(not x.get('owner') or not x.get('claim') for x in items if x.get('kind')=='patent'),
                     recent=[{k: row.get(k, "") for k in _RECENT_FIELDS} for row in reversed(items[-6:])],
                     bygroup={k: row.copy() for k, row in bygroup.items()})
        result["events"].append(event)
        _json(root / "research.json", result)
        if progress:
            try:
                progress(copy.deepcopy(event))
            except Exception:
                cancelled.set()
                raise

    stored = set()

    def snapshot(entry, blob, mime, details):
        digest = hashlib.sha256(blob).hexdigest()
        ext = {"application/json": "json", "application/pdf": "pdf", "text/html": "html", "application/xml": "xml"}[mime]
        name = digest + "." + ext
        target = original_dir / name
        if target.is_symlink():
            raise ValueError("Invalid archive target")
        info = {k: v for k, v in entry.items() if k not in ("rank", "authorLookup")}
        info.update(details)
        info.update(id="src-" + digest[:16], at=_now(), sha256=digest, file="originals/" + name,
                    mime=mime, size=len(blob), round=round_no, verified=False)
        # Distinct URLs can return identical content in the same wave. Keep one
        # complete archive pair and avoid racing replacements on Windows.
        with lock:
            if name not in stored:
                _save(target, blob)
                _json(original_dir / (digest + ".meta.json"), info)
                stored.add(name)
        return info

    def fetch(entry, search):
        nonlocal total_bytes
        began = time.monotonic()
        mime = "application/json"
        kind = "index" if search else entry["kind"]
        if kind == "web" or entry.get("key") == "sogou":
            mime = "text/html"
        elif entry.get("key") == "rss":
            mime = "application/xml"
        elif kind == "patent":
            mime = "text/html"
        elif kind == "filing":
            mime = "application/pdf"
        elif kind == "open":
            mime = "application/xml"
        max_bytes = {"index": 4300000, "patent": 4200000, "filing": _MAX_DOCUMENT,
                     "open": 5500000}.get(kind, 2800000)
        if entry.get("publicationPDF"):
            max_bytes = _MAX_DOCUMENT
        detail = None
        host = urllib.parse.urlsplit(entry["url"]).netloc
        for attempt in range(2):
            if cancelled.is_set() or time.monotonic() >= end:
                return None, [], "已取消或到达时限"
            try:
                with lock:
                    if host in limited:
                        return None, [], "本轮已限流，未继续访问"
                    if total_bytes >= _MAX_TOTAL:
                        raise ValueError("已达归档上限")
                if entry.get("key") in ("qcc735", "tavily"):
                    try:
                        raw, details, links = _optional_fetch(entry, end)
                    except LookupError:
                        return None, [], "未配置服务凭据或返回格式不完整"
                    except Exception:
                        return None, [], "未获匹配结果或服务暂不可用，未重试"
                    with lock:
                        total_bytes += len(raw)
                        if total_bytes > _MAX_TOTAL:
                            return None, [], "已达归档大小上限"
                    if cancelled.is_set():
                        return None, [], "已取消"
                    detail = snapshot(dict(entry, projection=True), raw, "application/json", details)
                    detail["seconds"] = round(time.monotonic() - began, 2)
                    return detail, links, None
                raw = _get(entry["url"], end, max_bytes)
                with lock:
                    total_bytes += len(raw)
                    if total_bytes > _MAX_TOTAL:
                        return None, [], "已达归档大小上限"
                if cancelled.is_set():
                    return None, [], "已取消"
                if search:
                    links = (_web_hits(entry, raw) if entry["key"] in ("sogou", "rss") else
                             _extract_links(entry, json.loads(raw), q))
                    detail = snapshot(entry, raw, mime, dict(kind="index", title=entry["source"] + " 检索记录",
                                                           excerpt="返回候选 " + str(len(links)) + " 项"))
                else:
                    links = []
                    if raw.startswith(b"%PDF"):
                        mime = "application/pdf"
                    details = {"web": _web_content, "grant": _grant, "patent": _patent, "paper": _paper,
                               "filing": _filing, "open": _open}[kind](entry, raw, q)
                    if not details:
                        return None, [], "正文或关联性不足，不列为证据"
                    detail = snapshot(entry, raw, mime, details)
                detail["seconds"] = round(time.monotonic() - began, 2)
                return detail, links, None
            except urllib.error.HTTPError as err:
                cause = "HTTP " + str(err.code)
                if err.code == 429 or (err.headers or {}).get("Retry-After") or (host == "patents.google.com" and err.code == 503):
                    with lock:
                        limited.add(host)
                    break
                if err.code not in (502, 503, 504):
                    break
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                cause = "连接失败或超时"
            except Exception as err:
                cause = "未能解析或保存 " + type(err).__name__
                break
            if attempt == 0 and time.monotonic() < end - 2:
                cancelled.wait(1.0)
            else:
                break
        return None, [], cause

    def phase(entries, search):
        nonlocal pct
        found = []
        total = len(entries)
        if not total or time.monotonic() >= end or cancelled.is_set():
            return []
        phase_name = ("首轮" if round_no == 1 else "延伸") + ("检索" if search else "核对")
        result["status"] = phase_name
        low, high = _SCAN_PHASES[round_no, search]
        pct = low
        done = 0
        for row in entries:
            bygroup[_scan_group(row, q)]["total"] += 1
        emit(phase_name, 0, total)
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            tasks = {pool.submit(fetch, e, search): e for e in entries}
            for future in concurrent.futures.as_completed(tasks):
                row = tasks[future]
                entry, links, error = future.result()
                if error:
                    errors.append(dict(source=row["source"], url=row["url"], reason=error, at=_now()))
                if entry:
                    if search:
                        searches.append(entry)
                    elif entry["sha256"] not in seen:
                        seen.add(entry["sha256"])
                        items.append(entry)
                        counts[entry["kind"]] = counts.get(entry["kind"], 0) + 1
                found.extend(links)
                if error not in ("已取消或到达时限", "已取消"):
                    done += 1
                    bygroup[_scan_group(row, q)]["done"] += 1
                    pct = low + (high - low) * done // total
                emit(phase_name + " · " + row["source"], done, total)
        return found

    if not online:
        result["status"] = "离线，未检索"
    elif not any((q["en"], q["companies"], q["people"], q["patents"])):
        result["status"] = "未识别可公开的检索词"
    else:
        optional, registry = ([], []) if isinstance(approved,dict) and approved.get('free_only') else _optional_calls(q, approved)
        requests = _searches(q) + optional
        result["queries"] = requests + registry
        found = phase(requests, True)
        initial = registry + _candidates(found, q)
        phase(initial, False)
        round_no = 2
        next_queries, refs = _expand(items, q)
        result["queries"].extend(next_queries)
        more = phase(next_queries, True)
        prior_urls = {x["url"] for x in initial}
        more = [dict(x, parent=x.get("parent") or next((t["parent"] for t in next_queries if t["query"] == x["query"]), "")) for x in more if x["url"] not in prior_urls]
        next_docs = [x for x in refs if x["url"] not in prior_urls]
        next_docs.extend(_candidates(more, dict(q, patents=[]))[:5])
        phase(next_docs, False)
        result["status"] = ("已到时限" if time.monotonic() >= end else
                            ("部分来源未取得" if errors else "已完成") if items else "未取得有效证据")
        # A discovery round may legitimately yield no follow-up tasks. Mark its
        # budget consumed only at the handoff to analysis, never on timeout.
        if result["status"] != "已到时限" and any(row["total"] for row in bygroup.values()):
            pct = 85
    sources = sorted({x["source"] for x in searches + items + errors})
    result["channels"] = [dict(source=name,
                               searches=sum(x["source"] == name for x in searches),
                               documents=sum(x["source"] == name for x in items),
                               rejected=sum(x["source"] == name for x in errors)) for name in sources]
    result.update(finished=_now(), elapsed=round(time.monotonic() - start, 2), downloadedBytes=total_bytes)
    emit(result["status"], len(items), len(items))
    return result
