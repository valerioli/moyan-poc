"""Anonymous public literature discovery, explicitly initiated by the reviewer.

Only the fixed vocabulary in this module crosses the network. Never embed an
application, person's name, title, session, account, prompt or client text in a URL.
There is no disk cache. An empty result means no usable response, not negative evidence.
"""
import datetime as dt
import html
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field


# The two stems must both occur in a candidate title. This excludes loosely related
# hits and keeps the same topical filter across both independent metadata indexes.
_TOPICS = {
    'water': ('water desalination membrane', 'desalinat|reverse osmosis|water purification', 'membrane'),
    'nf': ('nanofiltration membrane', 'nanofiltration|nano-filtration', 'membrane'),
    'uf': ('ultrafiltration membrane', 'ultrafiltration|ultra-filtration', 'membrane'),
    'hydrogen': ('proton exchange membrane hydrogen', 'hydrogen|proton exchange|electroly[zs]|fuel cell', 'membrane'),
    'battery': ('lithium battery separator', 'lithium|batter', 'separator|membrane'),
    'electronics': ('flexible conductive film electronics', 'flexible|electronic|conductive', 'film|membrane'),
    'packaging': ('food packaging barrier film', 'packaging|barrier', 'film|membrane'),
    'gas': ('gas separation membrane', 'gas separation|gas permeat|carbon dioxide|co2 separation', 'membrane'),
    'acoustic': ('acoustic membrane', 'acoustic|sound|audio', 'membrane|film'),
    'other': ('polymer membrane', 'polymer|composite|porous|functional', 'membrane'),
}
_STEMS = {domain: tuple(re.compile(x, re.I) for x in terms[1:]) for domain, terms in _TOPICS.items()}
_ENDPOINTS = {
    'Crossref': 'https://api.crossref.org/works',
    'Europe PMC': 'https://www.ebi.ac.uk/europepmc/webservices/rest/search',
}
_LIMIT = 5
_WAIT = 5.2
_TTL = 3600
_BACKOFF = 180
_MAX_BYTES = 350000
_ZONE = dt.timezone(dt.timedelta(hours=8))
_GUARD = threading.Lock()
_CACHE = {}
_ACTIVE = {}
_RETRY = {}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # Do not follow a redirect to a different service, even if a provider returns one.
    def redirect_request(self, *args, **kwargs):
        return None


def _url(domain, source):
    words = _TOPICS[domain][0]
    if source == 'Crossref':
        args = {'query.title': words, 'rows': 12, 'select': 'title,DOI,published',
                'filter': 'type:journal-article,from-pub-date:2020-01-01'}
    else:
        # Use only fixed English terms. The client cannot supply filters or operators.
        terms = [w for w in words.split() if w not in ('electronics', 'water', 'barrier', 'hydrogen')]
        args = {'query': ' AND '.join('TITLE:("' + w + '")' for w in terms),
                'format': 'json', 'pageSize': 12}
    return _ENDPOINTS[source] + '?' + urllib.parse.urlencode(args)


def _read(url):
    req = urllib.request.Request(url, headers={
        'Accept': 'application/json', 'User-Agent': 'MembraneLiterature/1.0 (research metadata lookup)'
    })
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=4.3) as reply:
        if reply.status != 200:
            return {}
        raw = reply.read(_MAX_BYTES + 1)
    return json.loads(raw.decode('utf-8')) if len(raw) <= _MAX_BYTES else {}


def _article(domain, source, record, year_now):
    if source == 'Crossref':
        title = record['title'][0]
        year = record['published']['date-parts'][0][0]
        doi = record['DOI']
    else:
        title = record['title']
        year = record['pubYear']
        doi = record['doi']
    if not (isinstance(title, str) and isinstance(doi, str)):
        return None
    title = ' '.join(re.sub(r'<[^>]{1,200}>', '', html.unescape(title)).split())
    if not 8 <= len(title) <= 540 or not all(r.search(title) for r in _STEMS[domain]):
        return None
    if not re.fullmatch('[0-9]{4}', str(year)) or not 1900 <= int(year) <= year_now:
        return None
    doi = doi.strip()
    if not re.fullmatch(r'10\.[0-9]{4,9}/[-._;()/:+a-zA-Z0-9]{1,190}', doi) or '..' in doi:
        return None
    return {'title': title, 'year': str(year), 'source': source,
            'url': 'https://doi.org/' + urllib.parse.quote(doi, safe='/-._;():+')}


def _fetch(domain, source):
    meta = _read(_url(domain, source))
    records = (meta['message']['items'] if source == 'Crossref'
               else meta['resultList']['result'])
    found, dois, titles = [], set(), set()
    year_now = dt.datetime.now(_ZONE).year
    for record in records[:20]:
        try:
            item = _article(domain, source, record, year_now)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if not item:
            continue
        key = item['url'].casefold()
        display = item['title'].casefold().rstrip('.')
        if key in dois or display in titles:
            continue
        found.append(item)
        dois.add(key)
        titles.add(display)
        if len(found) == _LIMIT:
            break
    return sorted(found, key=lambda item: item['year'], reverse=True)


@dataclass
class _Flight:
    ready: threading.Event = field(default_factory=threading.Event)
    remaining: int = len(_ENDPOINTS)
    success: bool = False
    started: float = field(default_factory=time.monotonic)


def _response(domain, status='cache'):
    entry = _CACHE.get(domain)
    if not entry:
        return {'status': 'unavailable', 'at': '', 'items': []}
    _, stamp, items = entry
    return {'status': status, 'at': stamp, 'items': [dict(x) for x in items]}


def _probe(domain, source, flight):
    try:
        items = _fetch(domain, source)
    except Exception:
        # Missing metadata, rate limits and network failures are not project findings.
        items = []
    with _GUARD:
        if _ACTIVE.get(domain) is not flight:
            return
        flight.remaining -= 1
        if items and not flight.success:
            _CACHE[domain] = (time.monotonic(), dt.datetime.now(_ZONE).date().isoformat(), items)
            _RETRY.pop(domain, None)
            flight.success = True
            flight.ready.set()
        if not flight.remaining:
            if not flight.success:
                _RETRY[domain] = time.monotonic() + _BACKOFF
                flight.ready.set()
            del _ACTIVE[domain]


def search(domain):
    """Return at most five DOI links. Hold no database locks while calling.

    Concurrent callers share one pair of anonymous probes per domain. A wait
    deadline covers DNS, TLS and reads together. Late valid responses can fill
    the cache but cannot block the request or change an already returned result.
    """
    if type(domain) is not str or domain not in _TOPICS:
        raise ValueError('请从现有行业中选择')
    now = time.monotonic()
    with _GUARD:
        cache = _CACHE.get(domain)
        if cache and now - cache[0] < _TTL:
            return _response(domain)
        if now < _RETRY.get(domain, 0):
            return _response(domain)
        flight = _ACTIVE.get(domain)
        # A wedged platform DNS resolver must not block future retries forever.
        initiate = flight is None or now - flight.started > _BACKOFF
        if initiate:
            flight = _ACTIVE[domain] = _Flight()
    if initiate:
        for source in _ENDPOINTS:
            threading.Thread(target=_probe, args=(domain, source, flight), daemon=True).start()
    if not cache:
        flight.ready.wait(max(0, _WAIT - (time.monotonic() - now)))
    with _GUARD:
        if not flight.ready.is_set() and not cache:
            _RETRY[domain] = time.monotonic() + _BACKOFF
        return _response(domain, 'live' if flight.success and initiate else 'cache')
