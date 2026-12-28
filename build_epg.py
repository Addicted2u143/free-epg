#!/usr/bin/env python3
"""Free Channels combined guide builder (v1).

Reads channels.json (which guide IDs to take from which source), downloads each
source, keeps only those channels, and writes one small guide.xml.gz.
Runs every night on GitHub Actions. Nothing to edit here day to day.
"""
import gzip, json, sys, time, urllib.request, datetime as dt
from lxml import etree

KEEP_PAST_H = 6      # keep shows that ended up to 6 hours ago
KEEP_AHEAD_D = 4     # keep shows starting up to 4 days ahead
UA = 'Mozilla/5.0 (FreeChannelsEPG; 1 download per source per day)'

def when(s):
    s = (s or '').strip()
    try:
        t = dt.datetime.strptime(s[:14], '%Y%m%d%H%M%S')
        off = s[14:].strip()
        if off:
            sign = 1 if off[0] == '+' else -1
            t -= sign * dt.timedelta(hours=int(off[1:3]), minutes=int(off[3:5]))
        return t.replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None

def stream(url):
    for attempt in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=300)
            return gzip.GzipFile(fileobj=r) if url.endswith('.gz') else r
        except Exception as e:
            print(f'  retry {attempt + 1}: {e}', flush=True)
            time.sleep(20)
    return None

def main(cfg='channels.json', out='guide.xml.gz'):
    sources = json.load(open(cfg, encoding='utf-8'))['sources']
    now = dt.datetime.now(dt.timezone.utc)
    lo, hi = now - dt.timedelta(hours=KEEP_PAST_H), now + dt.timedelta(days=KEEP_AHEAD_D)
    chans, progs, report = [], [], []
    for url, idmap in sources.items():
        t0 = time.time(); f = stream(url)
        if f is None:
            report.append(f'FAILED  {url}'); continue
        seen, n = set(), 0
        try:
            for _, el in etree.iterparse(f, events=('end',), tag=('channel', 'programme'), huge_tree=True, recover=True):
                if el.tag == 'channel':
                    cid = el.get('id')
                    if cid in idmap and cid not in seen:
                        seen.add(cid); el.set('id', idmap[cid])
                        el.tail = '\n'; chans.append(etree.tostring(el, encoding='unicode'))
                else:
                    cid = el.get('channel')
                    if cid in idmap:
                        a, b = when(el.get('start')), when(el.get('stop'))
                        if a and b and b >= lo and a <= hi:
                            el.set('channel', idmap[cid]); el.tail = '\n'
                            progs.append(etree.tostring(el, encoding='unicode')); n += 1
                el.clear()
                while el.getprevious() is not None:
                    del el.getparent()[0]
        except Exception as e:
            report.append(f'PARTIAL {url}: {e}')
        report.append(f'{len(seen):4d}/{len(idmap):<4d} channels {n:6d} shows {time.time() - t0:5.0f}s  {url}')
        print(report[-1], flush=True)
    with gzip.open(out, 'wt', encoding='utf-8') as o:
        o.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="Free Channels combined guide">\n')
        o.writelines(chans); o.writelines(progs); o.write('</tv>\n')
    with open('build_report.txt', 'w') as r:
        r.write(f'Built {now:%Y-%m-%d %H:%M} UTC: {len(chans)} channels, {len(progs)} shows\n' + '\n'.join(report) + '\n')
    print(f'DONE {len(chans)} channels, {len(progs)} shows -> {out}')
    if len(chans) < 500:
        sys.exit('Too few channels: keeping yesterday\'s guide instead of publishing this one')

if __name__ == '__main__':
    main(*sys.argv[1:])
