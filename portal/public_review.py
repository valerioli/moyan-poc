"""Project-local attribution against public originals. No personal search terms leave the server."""
import json
import re
from urllib.parse import urlsplit


def _normal(value):
    return re.sub(r'[\s·]+', '', str(value or '')).casefold()


def _authors(item, folder):
    from research_jobs import safe_file
    if item.get('mime') != 'application/json' or not item.get('file'):
        return []
    path = safe_file(folder, item)
    if path.stat().st_size > 4500000:
        return []
    data = json.loads(path.read_bytes())
    result = []
    for author in data.get('message', {}).get('author', [])[:500]:
        first, last = author.get('given', ''), author.get('family', '')
        names = {_normal(author.get('name')), _normal(first + last)}
        if re.fullmatch(r'[一-鿿]{2,5}', last + first):
            names.add(last + first)
        result.append((names, [_normal(x.get('name')) for x in author.get('affiliation', [])]))
    return result


def check(project, pages, items, folder):
    from research_jobs import approve
    scoped = approve(project, pages)
    roster = []
    for person in (project.get('team') or [])[:30]:
        name = str(person.get('name') or '').strip()
        if not re.fullmatch(r'[一-鿿]{2,5}|[A-Za-z][ A-Za-z.-]{4,60}', name):
            continue
        orgs = [q['org'] for q in scoped['people'] if q['name'] == name]
        for key in ('org', 'affiliation', 'institution', 'bio'):
            line = str(person.get(key) or '')
            orgs += re.findall(r'(?:^|[：:，,、\s；;]|任职于|就职于|现任|毕业于)([一-鿿]{2,16}?(?:大学|研究院|科学院|研究所))', line)
        roster.append(dict(name=name, orgs=list(dict.fromkeys(orgs))[:3], links=[]))
    codes = set(scoped['patents'])
    paper_count = patent_count = matches = 0
    for item in items:
        kind = item.get('kind')
        if kind == 'patent':
            patent_count += 1
            if item.get('patent') in codes:
                matches += 1
                item['citedPatent'] = True
            continue
        if kind == 'paper':
            paper_count += 1
        if kind not in ('paper', 'web') or not roster:
            continue
        try:
            if kind == 'web':
                host = urlsplit(item.get('url', '')).hostname or ''
                if not host.endswith(('.edu.cn', '.ac.cn', '.edu', '.ac.uk')):
                    continue
                line = _normal(item.get('title')) + ' ' + _normal(item.get('excerpt'))
                authors = []
            else:
                authors = _authors(item, folder)
        except (ValueError, KeyError, AttributeError, TypeError, OSError):
            continue
        for person in roster:
            name = _normal(person['name'])
            for org in person['orgs']:
                if kind == 'paper':
                    if not any(name in names and any(_normal(org) in x for x in affiliations)
                               for names, affiliations in authors):
                        continue
                    item['authorOrgMatch'] = True
                else:
                    if _normal(org) not in line or not re.search(re.escape(name)+r'(?:副?教授|研究员|讲师|博士生导师)', line):
                        continue
                person['links'].append(dict(id=item['id'], label=('署名' if kind=='paper' else '院校履历')+' · '+org))
                break
    return dict(papers=paper_count, patents=patent_count, cited=len(codes), matchedPatents=matches,
                people=roster, matchedPeople=sum(bool(q['links']) for q in roster))
