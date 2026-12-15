import re, json, os, sys
from bs4 import BeautifulSoup, NavigableString, Comment, Doctype
sys.path.insert(0, os.path.dirname(__file__))
from tr import T, S

SITE = "https://drustvo-gbs-in-cidp-slovenije.si"
strings = json.load(open('/tmp/claude-0/strings.json'))
D = {s: T[i] for i, (k, s, f) in enumerate(strings)}
D.update(S)

PAGES = {  # file: (sl path, en path)
    'index': ('/', '/en/'),
    'gbs': ('/guillain-barrejev-sindrom/', '/en/guillain-barre-syndrome/'),
    'cidp': ('/cidp/', '/en/cidp/'),
    'zdravljenje': ('/zdravljenje-in-rehabilitacija/', '/en/treatment-and-rehabilitation/'),
    'o-drustvu': ('/o-drustvu/', '/en/about/'),
    'podpri-nas': ('/podpri-nas/', '/en/support-us/'),
    'zasebnost': ('/varstvo-osebnih-podatkov/', '/en/privacy/'),
}
LINKMAP = {sl: en for sl, en in PAGES.values()}
LINKMAP['/clanstvo/'] = '/en/about/#kontakt'   # joining: contact instead of SL form

def map_href(h):
    if not h or not h.startswith('/') or h.startswith('/en/'):
        return h
    path, _, frag = h.partition('#')
    if path in LINKMAP:
        new = LINKMAP[path]
        if frag and '#' not in new:
            new += '#' + frag
        return new
    return h

LANG_CSS = """
.lang-switch{display:inline-flex;align-items:center;gap:2px;font-size:.8rem;font-weight:600;letter-spacing:.03em;border:1px solid currentColor;border-radius:999px;padding:.2rem .55rem;margin-right:.5rem;opacity:.85;text-decoration:none;color:inherit;white-space:nowrap}
.lang-switch:hover{opacity:1}
.lang-switch .on{opacity:1}.lang-switch .off{opacity:.5}
.mobile-nav .lang-switch-m{font-weight:600}
"""

def lang_switch(cur, sl_href, en_href):
    if cur == 'en':
        return f'<a class="lang-switch" href="{sl_href}" hreflang="sl" lang="sl" aria-label="Slovenska različica strani"><span class="off">SL</span>&nbsp;|&nbsp;<span class="on">EN</span></a>'
    return f'<a class="lang-switch" href="{en_href}" hreflang="en" lang="en" aria-label="English version of this page"><span class="on">SL</span>&nbsp;|&nbsp;<span class="off">EN</span></a>'

def tr_text(s):
    core = re.sub(r'\s+', ' ', s).strip()
    if core in D:
        lead = s[:len(s) - len(s.lstrip())]
        trail = s[len(s.rstrip()):]
        return lead + D[core] + trail
    return None

def build(f, noindex=True):
    sl, en = PAGES[f]
    soup = BeautifulSoup(open(f'/home/claude/en/{f}.html', encoding='utf-8').read(), 'html.parser')
    soup.html['lang'] = 'en'
    # text nodes
    for node in list(soup.find_all(string=True)):
        if isinstance(node, (Comment, Doctype)):
            continue
        if node.find_parent(['script', 'style', 'svg', 'noscript']):
            continue
        n = tr_text(str(node))
        if n is not None:
            node.replace_with(NavigableString(n))
    # attributes
    for el in soup.find_all(True):
        for a in ('alt', 'aria-label', 'title', 'placeholder', 'content'):
            v = el.get(a)
            if isinstance(v, str) and v in D:
                el[a] = D[v]
        if el.name == 'a' and el.get('href'):
            el['href'] = map_href(el['href'])
    # scripts (inline JS + JSON-LD)
    for sc in soup.find_all('script'):
        if sc.get('src') or not sc.string:
            continue
        js = sc.string
        if sc.get('type') == 'application/ld+json':
            try:
                data = json.loads(js)
            except Exception:
                data = None
            if data is not None:
                def walk(o):
                    if isinstance(o, dict):
                        if o.get('@type') == 'PostalAddress':
                            for k in ('streetAddress', 'postalCode', 'addressLocality'):
                                o.pop(k, None)
                        for k, v in list(o.items()):
                            if isinstance(v, str):
                                if k == 'legalName': pass
                                elif v in D: o[k] = D[v]
                                elif k in ('url', '@id') and v.startswith(SITE + '/'):
                                    o[k] = SITE + map_href(v[len(SITE):])
                            else:
                                walk(v)
                        if 'inLanguage' in o: o['inLanguage'] = 'en'
                    elif isinstance(o, list):
                        for i, v in enumerate(o):
                            if isinstance(v, str) and v in D: o[i] = D[v]
                            else: walk(v)
                walk(data)
                sc.string = json.dumps(data, ensure_ascii=False)
            continue
        for slv, env in sorted(D.items(), key=lambda kv: -len(kv[0])):
            if len(slv) < 4: continue
            for q in ('"', "'"):
                js = js.replace(q + slv + q, q + env.replace(q, '\\' + q) + q)
        sc.string = js
    # remove home address (contact block + payment list)
    for lab in soup.find_all(class_='contact-detail-label'):
        if lab.get_text(strip=True) in ('Address', 'Naslov'):
            lab.parent.decompose()
    for dt in soup.find_all('dt'):
        if dt.get_text(strip=True) in ('Address', 'Naslov'):
            dt.parent.decompose()
    # payment details must keep the account holder's legal name and the Slovene purpose text
    for dt in soup.find_all('dt'):
        lab = dt.get_text(strip=True)
        dd = dt.find_next_sibling('dd')
        if not dd: continue
        if lab == 'Recipient':
            dd.string = 'Društvo GBS in CIDP Slovenije' if dt.find_parent('dl', class_='donate-list') else 'Društvo GBS in CIDP'
        if lab in ('Payment purpose', 'Purpose'):
            dd.string = 'Donacija (donation)'
    # add BIC after IBAN in payment list on support page
    for dt in soup.find_all('dt'):
        if dt.get_text(strip=True) == 'IBAN' and dt.find_parent('dl', class_='donate-list'):
            row = BeautifulSoup('<div><dt>BIC/SWIFT</dt><dd class="mono">LJBASI2X</dd></div>', 'html.parser')
            dt.parent.insert_after(row)
            break
    # head: canonical, hreflang, og, robots, css
    head = soup.head
    can = head.find('link', rel='canonical')
    if can: can['href'] = SITE + en
    for l in head.find_all('link', rel='alternate'):
        if l.get('hreflang'): l.decompose()
    for hl, href in (('sl', SITE + sl), ('en', SITE + en), ('x-default', SITE + sl)):
        tag = soup.new_tag('link', rel='alternate', hreflang=hl, href=href)
        (can or head.find('title')).insert_after(tag)
    for m in head.find_all('meta'):
        if m.get('property') == 'og:url': m['content'] = SITE + en
        if m.get('property') == 'og:locale': m['content'] = 'en_GB'
    if noindex:
        head.append(BeautifulSoup('<meta name="robots" content="noindex">', 'html.parser'))
    st = soup.new_tag('style'); st.string = LANG_CSS; head.append(st)
    # language switch in desktop nav (before theme toggle) and mobile nav
    tt = soup.find(id='themeToggle')
    if tt: tt.insert_before(BeautifulSoup(lang_switch('en', sl, en), 'html.parser'))
    mn = soup.find(id='mobileNav')
    if mn: mn.append(BeautifulSoup(f'<a class="lang-switch-m" href="{sl}" hreflang="sl" lang="sl">Slovenščina</a>', 'html.parser'))
    html = str(soup)
    html = re.sub(r'\s*Studenec 70, 8293 Studenec<br/>', '', html)
    out = f'/home/claude/en/out{en}index.html'
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'w', encoding='utf-8').write(html)
    soup = BeautifulSoup(html, 'html.parser')
    # leftover Slovene check
    for t in soup(['script', 'style', 'svg']): t.decompose()
    txt = soup.get_text('\n')
    left = sorted({l.strip() for l in txt.split('\n') if re.search(r'[čšžČŠŽ]', l) and l.strip()})
    return out, left

if __name__ == '__main__':
    for f in PAGES:
        out, left = build(f)
        print(f, '->', out.replace('/home/claude/en/out', ''), '| leftover:', left[:15])
