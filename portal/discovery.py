"""Rank local public evidence. OpenAIRE receives only a fixed English category."""
import html
import json
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

# Each route has a display label, a local discriminator and a literal remote query.
# The last entry in every family is a fallback, never a free-form search.
_ROUTES = {
    'water': [
        ('海水淡化反渗透', r'海水|seawater|swro', 'seawater reverse osmosis membrane'),
        ('苦咸水反渗透', r'苦咸水|brackish|bwro', 'brackish reverse osmosis membrane'),
        ('污水再生与回用', r'回用|再生水|污水|wastewater', 'wastewater membrane reuse'),
        ('反渗透净水', r'反渗透|reverse osmosis', 'reverse osmosis membrane'),
        ('水处理膜', '', 'water treatment membrane')],
    'nf': [
        ('有机溶剂纳滤', r'有机溶剂|耐溶剂|organic solvent|\bosn\b', 'organic solvent nanofiltration'),
        ('工业纳滤与资源回收', r'工业|资源回收|提锂|lithium recovery', 'nanofiltration resource recovery'),
        ('饮用水纳滤', r'饮用水|自来水|饮水|drinking water', 'drinking water nanofiltration'),
        ('纳滤分离', '', 'nanofiltration membrane')],
    'uf': [
        ('中空纤维超滤', r'中空纤维|hollow fib', 'hollow fiber ultrafiltration membrane'),
        ('浸没式超滤', r'浸没|submerged', 'submerged ultrafiltration membrane'),
        ('抗污染超滤', r'抗污染|antifouling', 'antifouling ultrafiltration membrane'),
        ('超滤组件', '', 'ultrafiltration membrane')],
    'hydrogen': [
        ('阴离子交换膜电解水', r'阴离子交换|\baem\b|anion exchange', 'anion exchange membrane electrolysis'),
        ('燃料电池质子交换膜', r'燃料电池|fuel cell', 'fuel cell proton exchange membrane'),
        ('质子交换膜电解水', r'质子交换|pem|proton exchange', 'proton exchange membrane electrolysis'),
        ('制氢与电解膜', '', 'hydrogen electrolysis membrane')],
    'battery': [
        ('液流电池离子交换膜', r'液流电池|flow batter', 'redox flow battery membrane'),
        ('多层锂电隔膜', r'三层|多层|pp/pe/pp|trilayer', 'multilayer lithium battery separator'),
        ('涂覆锂电隔膜', r'涂覆|陶瓷|coated|ceramic', 'coated lithium battery separator'),
        ('锂电池隔膜', '', 'lithium battery separator')],
    'electronics': [
        ('显示贴合与光学胶', r'光学胶|显示贴合|optically clear|光学膜|\boca\b', 'optically clear adhesive display'),
        ('电子绝缘聚酰亚胺膜', r'聚酰亚胺|pcb|polyimide', 'polyimide film electronics'),
        ('柔性透明导电膜', r'导电|银纳米线|conductive', 'transparent conductive film'),
        ('光伏封装膜', r'光伏|photovoltaic', 'photovoltaic encapsulation film'),
        ('电子功能膜', '', 'electronic functional film')],
    'packaging': [
        ('食品保鲜阻隔膜', r'食品|保鲜|food', 'food packaging barrier film'),
        ('包装阻隔膜', '', 'packaging barrier film')],
    'gas': [
        ('二氧化碳分离与捕集', r'二氧化碳|碳捕集|co2|carbon dioxide', 'carbon dioxide gas separation membrane'),
        ('沼气净化膜', r'沼气|biogas', 'biogas upgrading membrane'),
        ('气体分离膜', '', 'gas separation membrane')],
    'acoustic': [
        ('防水透声膜', r'防水|透声|waterproof|ip6', 'waterproof acoustic membrane'),
        ('声学功能膜', '', 'acoustic membrane')],
}
_TAGS = {
    '界面聚合':'界面聚合|interfacial polymer', '聚酰胺':'聚酰胺|polyamide',
    '膜通量':'通量|flux', '盐截留':'脱盐率|截盐|盐截留|salt rejection',
    '硫酸镁':'硫酸镁|mgso4', '氯化钠':'氯化钠|nacl', '反洗':'反洗|backwash',
    'PVDF':'pvdf|聚偏氟乙烯', '反渗透':'反渗透|reverse osmosis', '中空纤维':'中空纤维|hollow fib',
    '透气':'透气|gurley', '穿刺强度':'穿刺|puncture', '单层':'单层|monolayer',
    '孔隙率':'孔隙率|porosity', '氧气阻隔':'阻氧|透氧|氧气透过|oxygen barrier|otr',
    '金属有机框架':r'\bmof\b|金属有机框架', '组件':'组件|module',
    '声损':'声损|插入损耗|insertion loss', '试制':'样机|中试|prototype|pilot',
}
_ACTIONS = [
    (r'专利|发明人|patent', 'cnipa.gov.cn'),
    (r'专利|pct|patent', 'wipo.int'),
    (r'国自然|自然科学基金|nsfc', 'nsfc.gov.cn'),
    (r'\bnsf\b', 'nsf.gov'),
    (r'天津工业大学', 'membrane.tiangong.edu.cn'),
    (r'南京工业大学', 'mce.njtech.edu.cn'),
    (r'中科院|中国科学院', 'cas.cn'),
    (r'linkedin|领英', 'linkedin.com'),
    (r'orcid', 'support.orcid.org'),
    (r'openalex|同名|共同作者|coauthor', 'help.openalex.org'),
    (r'doi|论文|发表|publication', 'search.crossref.org'),
    (r'知网|万方|论文|期刊', 'wanfangdata.com.cn'),
]
_KIND = {'team':'团队核对入口', 'technology':'技术先例', 'market':'行业背景', 'standard':'标准与政策'}
_OA = 'https://api.openaire.eu/graph/v4/research-products'
_TIMEOUT = 4.35
_CACHE = {}
_ACTIVE = {}
_LOCK = threading.Lock()


def _norm(text):
    return unicodedata.normalize('NFKC', text).casefold()


def _host(url):
    try:
        u = urllib.parse.urlsplit(url)
        if u.scheme == 'https' and not u.username and not u.password and u.hostname:
            return u.hostname.removeprefix('www.')
    except (TypeError, ValueError):
        pass
    return ''


def _route(domain, text):
    # Resolve a specific application before using the broad screening bucket.
    for family, match in (
            ('battery', '液流电池|flow batter'), ('nf', '纳滤|nanofiltration'),
            ('uf', '超滤|ultrafiltration'), ('acoustic', '防水透声|透声膜'),
            ('electronics', '光伏封装|光学胶|柔性导电膜')):
        if domain in ('other', 'water') and re.search(match, text):
            domain = family
            break
    if domain not in _ROUTES:
        return None
    modes = _ROUTES[domain]
    hits = [len(re.findall(p, text)) if p else 0 for _, p, _ in modes]
    return domain, hits.index(max(hits)) if any(hits) else len(modes)-1


def _local(key, text, facts):
    family, idx = key or ('other', 0)
    route = _ROUTES[family][idx][1] if key else ''
    tags = [k for k, p in _TAGS.items() if re.search(p, text)]
    wanted = [h for p,h in _ACTIONS if re.search(p, text)]
    wanted += ['support.orcid.org', 'wanfangdata.com.cn']
    groups = {'国内':[], '国际':[], '入口':[]}
    for row in facts:
        host = _host(row['url'])
        if not host or row['kind'] not in _KIND:
            continue
        kind = _KIND[row['kind']]
        source = row.get('collection', '')
        cn = source == 'china' or host.endswith('.cn') or '/patent/CN' in row['url']
        bucket = '国内' if cn else '国际'
        # Match factual descriptions only. A caution mentioning a term is not support.
        fields = _norm(' '.join(row.get(k, '') for k in ('title','fact','en')))
        if row['domain'] == 'other':
            if host == 'support.orcid.org' and 'green-check' in row['url']:
                continue
            rank = next((i for i, h in enumerate(wanted) if host == h or host.endswith('.'+h)), None)
            if rank is None:
                continue
            bucket = '入口'
            score = 100-rank
            kind = '专利核对入口' if host in ('cnipa.gov.cn','wipo.int') else '团队核对入口'
            reason = '只作查证路径，尚未核实个人归属。'
        else:
            if family != row['domain']:
                continue
            matched = [k for k in tags if re.search(_TAGS[k], fields)]
            specific = route and re.search(route, fields)
            if family == 'battery' and bool(re.search('液流电池|flow batter', fields)) != (idx == 0):
                continue
            if family == 'nf' and idx == 0 and not specific and not matched:
                continue
            if family in ('hydrogen','electronics','water') and route and not specific:
                if any(pattern and re.search(pattern,fields) for _,pattern,_ in _ROUTES[family]):
                    continue
            if source == 'products':
                kind = '厂商参数'
            elif host == 'patents.google.com':
                kind = '专利原文'
            elif host == 'cordis.europa.eu':
                kind = '欧盟项目报告'
            elif row['kind'] == 'team':
                kind = '机构公开成果'
            score = (14 if specific else 0) + min(8, 3*len(matched))
            score += {'technology':5,'team':3,'standard':3,'market':0}[row['kind']]
            if source == 'products':
                score += 2
            if not specific and not matched and route and source == 'products' and family in ('nf','electronics'):
                continue
            label = '、'.join(([_ROUTES[family][idx][0]] if specific else []) + matched[:2])
            reason = ('可对照'+label+'。' if label else '同类背景，不能直接佐证项目表现。')
            if row['kind'] == 'team':
                reason = '同领域机构成果，尚未核实申报人是否参与。'
        why = reason + row.get('fact','') + ' ' + row.get('use','')
        item = dict(title=row['title'],url=row['url'],source=host,why=why.strip(),kind=kind)
        # Official search pages are intentionally empty of applicant-specific terms.
        if host == 'support.orcid.org':
            item.update(title='ORCID · 研究者公开记录', url='https://orcid.org/orcid-search/search',
                        source='orcid.org', why='请手动核对公开研究者标识、机构与论文 DOI。逐项查看来源，本人导入的关联仍需核实。')
        elif host == 'help.openalex.org':
            item.update(title='OpenAlex · 作者与成果检索', url='https://openalex.org/authors',
                        source='openalex.org', why='按机构、年份和共同作者核对同名成果。自动归并的记录不能直接认定归属。')
        groups[bucket].append((score, row.get('year') or 0, item))
    # Interleave geographies and reserve room for manual identity checks.
    result = []
    for group in groups.values():
        group.sort(key=lambda v:(-v[0],-v[1]))
        # Lead with distinct sources, without burying a particularly close match.
        seen = set()
        for i, (score, year, item) in enumerate(group):
            if item['source'] in seen:
                group[i] = score-3, year, item
            seen.add(item['source'])
        group.sort(key=lambda v:(-v[0],-v[1]))
    for position in range(3):
        for group in ('国内','国际','入口'):
            entries = groups[group]
            if len(entries) > position:
                result.append(entries[position])
    # Put one domestic and one international match in the first two slots.
    head = [groups[g][0] for g in ('国内', '国际') if groups[g]]
    tail = [entry for entry in result if entry not in head]
    return [x[2] for x in (sorted(head, key=lambda x:-x[0]) +
                           sorted(tail, key=lambda x:(x[0]>=80,-x[0])))]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _fetch(key):
    # A private BP cannot alter endpoint, query vocabulary or returned fields.
    family, idx = key
    topic, _, query = _ROUTES[family][idx]
    args = {'filter':'type:publication,fromPublicationYear:2020',
            'search':query, 'select':'id,mainTitle,publicationDate,pids', 'page_size':12}
    req = urllib.request.Request(_OA+'?'+urllib.parse.urlencode(args),
                                 headers={'Accept':'application/json','User-Agent':'MembraneResearch/1.0'})
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=3.8) as response:
        if response.status != 200:
            return []
        data = response.read(100001)
    if len(data) > 100000:
        return []
    items = []
    for record in json.loads(data)['results'][:12]:
        if not isinstance(record,dict) or not isinstance(record.get('mainTitle'),str):
            continue
        title = ' '.join(re.sub('<[^>]*>',' ',html.unescape(record['mainTitle'])).split())
        if not 8 <= len(title) <= 350 or '<' in title or '>' in title:
            continue
        norm = _norm(title)
        words = query.split()
        if not all(w[:6] in norm for w in (words[0], words[-1])) or (
                len(words) > 2 and not any(w[:6] in norm for w in words[1:-1])):
            continue
        if re.search(r'\bretract(?:ion|ed)\b|\bcorrigendum\b',norm):
            continue
        for pid in record.get('pids') or []:
            if not isinstance(pid,dict) or pid.get('scheme')!='doi':
                continue
            doi = pid.get('value')
            if not isinstance(doi,str) or not re.fullmatch(r'10\.\d{4,9}/[-._;()/:+a-zA-Z0-9]{1,190}',doi) or '..' in doi:
                continue
            items.append(dict(title=title,url='https://doi.org/'+urllib.parse.quote(doi,safe='/-._;():+'),
                              source='OpenAIRE Graph', kind='国际文献题录',
                              why='题名与'+topic+'检索词相符。需阅读原文核对测试条件，不能证明申报团队参与或已实现同等性能。'))
            break
    return _unique(items)[:3]


def _unique(items):
    result, urls, titles = [], set(), set()
    for item in items:
        url = item['url'].casefold()
        title = _norm(item['title']).rstrip('. ')
        if url not in urls and title not in titles:
            result.append(dict(item))
            urls.add(url)
            titles.add(title)
    return result


def _refresh(key, ready):
    try:
        items = _fetch(key)
    except Exception:
        items = []
    with _LOCK:
        if _ACTIVE.get(key, (None,))[0] is ready:
            if items:
                _CACHE[key] = (time.monotonic()+3600, items)
            else:
                # Keep the previous successful list visible, with an explicit cache status.
                _CACHE[key] = (time.monotonic()+180, _CACHE.get(key, (0,[]))[1])
            del _ACTIVE[key]
            ready.success = bool(items)
        ready.set()


def _online(key, deadline):
    now = time.monotonic()
    with _LOCK:
        expires, previous = _CACHE.get(key, (0,[]))
        if expires > now:
            return ('cache' if previous else 'unavailable'), previous
        ready, started = _ACTIVE.get(key, (None,0))
        owner = ready is None or now-started > 180
        if owner:
            ready = threading.Event()
            ready.success = False
            _ACTIVE[key] = (ready, now)
    if owner:
        threading.Thread(target=_refresh, args=(key,ready), daemon=True).start()
    if not previous:
        ready.wait(max(0, deadline-time.monotonic()))
    with _LOCK:
        current = _CACHE.get(key, (0,[]))[1]
        if not current:
            return 'unavailable', []
        return ('live' if owner and ready.success else 'cache'), current


def collect(domain, pages, facts, online=True):
    """Status refers only to live discovery. Curated references are always local."""
    deadline = time.monotonic()+_TIMEOUT
    chunks, left = [], 140000
    for page in pages:
        chunk = (page.get('text') or '')[:min(left,12000)]
        chunks.append(chunk)
        left -= len(chunk)
        if left <= 0 or len(chunks) >= 200:
            break
    text = _norm('\n'.join(chunks))
    key = _route(domain, text) if text.strip() else None
    topic = _ROUTES[key[0]][key[1]][0] if key else '细分方向待确认'
    status, extra = ('unavailable' if online else 'offline'), []
    local = _local(key, text, facts)
    if online and key:
        status, extra = _online(key, deadline)
    return {'topic':topic, 'status':status, 'items':_unique(local[:2]+extra+local[2:])}
