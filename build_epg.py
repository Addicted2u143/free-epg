#!/usr/bin/env python3
"""Free Channels combined guide builder (v4).

Reads channels.json (which guide IDs to take from which source), downloads each
source, keeps only those channels, and writes one small guide.xml.gz.
v2: also writes placeholder ("dummy") listings for 24/7 streams that have no
real schedule (channels.json "dummy" section), so TiviMate never says No information.
v3: any channel whose guide came back empty gets a simple placeholder
("fallback" section) with the channel name, instead of No information.
v4: (a) when a channel's real listings run out, the rest of the window is filled
with channel-name blocks, so it never goes blank between builds; (b) if two sources
send the same channel, only the source with the most shows is kept (no overlaps).
Runs every 4 hours on GitHub Actions. Nothing to edit here day to day.
"""
import gzip, json, sys, time, urllib.request, datetime as dt
from xml.sax.saxutils import escape, quoteattr
from lxml import etree

KEEP_PAST_H = 6      # keep shows that ended up to 6 hours ago
KEEP_AHEAD_D = 4     # keep shows starting up to 4 days ahead
DUMMY_BLOCK_H = 1    # length of each news placeholder block, in hours
FALLBACK_BLOCK_H = 2 # length of each no-guide placeholder block, in hours
UA = 'Mozilla/5.0 (FreeChannelsEPG; 1 download per source every 4 hours)'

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

def dummies(dmap, lo, hi):
    """Placeholder channel + hourly blocks for each 24/7 stream with no real schedule."""
    chans, progs = [], []
    start = lo.replace(minute=0, second=0, microsecond=0)
    for cid, name in dmap.items():
        chans.append(f'<channel id={quoteattr(cid)}><display-name>{escape(name)}</display-name></channel>\n')
        title = escape(f'{name} Live News')
        desc = escape('24/7 local news stream: newscasts, live coverage, weather and replays. '
                      'Network shows are not carried on this stream.')
        t = start
        while t < hi:
            e = t + dt.timedelta(hours=DUMMY_BLOCK_H)
            progs.append(f'<programme start="{t:%Y%m%d%H%M%S} +0000" stop="{e:%Y%m%d%H%M%S} +0000" '
                         f'channel={quoteattr(cid)}><title>{title}</title><desc>{desc}</desc>'
                         f'<category>News</category></programme>\n')
            t = e
    return chans, progs

def fallbacks(fmap, have, lo, hi):
    """Placeholder blocks titled with the channel name, only for channels that got no shows."""
    chans, progs = [], []
    start = lo.replace(minute=0, second=0, microsecond=0)
    for cid, name in fmap.items():
        if cid in have:
            continue
        chans.append(f'<channel id={quoteattr(cid)}><display-name>{escape(name)}</display-name></channel>\n')
        title = escape(name)
        desc = escape('No guide listings available for this channel.')
        t = start
        while t < hi:
            e = t + dt.timedelta(hours=FALLBACK_BLOCK_H)
            progs.append(f'<programme start="{t:%Y%m%d%H%M%S} +0000" stop="{e:%Y%m%d%H%M%S} +0000" '
                         f'channel={quoteattr(cid)}><title>{title}</title><desc>{desc}</desc></programme>\n')
            t = e
    return chans, progs

def topups(best, names, lo, hi):
    """Fill holes in real listings (gaps of 30+ min, and after the last show) with name blocks."""
    progs = []
    desc = escape('Listings for this time are not out yet. The guide refreshes every 4 hours.')
    for cid, lst in best.items():
        name = names.get(cid)
        if not name:
            continue
        title = escape(name)
        spans = sorted((a, b) for a, b, x in lst)
        holes, t = [], max(lo, spans[0][0])
        for a, b in spans:
            if a - t >= dt.timedelta(minutes=30):
                holes.append((t, a))
            t = max(t, b)
        if hi - t >= dt.timedelta(minutes=30):
            holes.append((t, hi))
        for a, z in holes:
            while z - a >= dt.timedelta(minutes=30):
                e = min(a + dt.timedelta(hours=FALLBACK_BLOCK_H), z)
                progs.append(f'<programme start="{a:%Y%m%d%H%M%S} +0000" stop="{e:%Y%m%d%H%M%S} +0000" '
                             f'channel={quoteattr(cid)}><title>{title}</title><desc>{desc}</desc></programme>\n')
                a = e
    return progs

def main(cfg='channels.json', out='guide.xml.gz'):
    conf = json.load(open(cfg, encoding='utf-8'))
    sources = conf['sources']
    now = dt.datetime.now(dt.timezone.utc)
    lo, hi = now - dt.timedelta(hours=KEEP_PAST_H), now + dt.timedelta(days=KEEP_AHEAD_D)
    chans, progs, report = [], [], []
    chan_by_id, best = {}, {}
    for url, idmap in sources.items():
        t0 = time.time(); f = stream(url)
        if f is None:
            report.append(f'FAILED  {url}'); continue
        seen, n = set(), 0
        mine = {}
        try:
            for _, el in etree.iterparse(f, events=('end',), tag=('channel', 'programme'), huge_tree=True, recover=True):
                if el.tag == 'channel':
                    cid = el.get('id')
                    if cid in idmap and cid not in seen:
                        seen.add(cid); el.set('id', idmap[cid])
                        el.tail = '\n'
                        if idmap[cid] not in chan_by_id:
                            chan_by_id[idmap[cid]] = etree.tostring(el, encoding='unicode')
                else:
                    cid = el.get('channel')
                    if cid in idmap:
                        a, b = when(el.get('start')), when(el.get('stop'))
                        if a and b and b >= lo and a <= hi:
                            el.set('channel', idmap[cid]); el.tail = '\n'
                            mine.setdefault(idmap[cid], []).append((a, b, etree.tostring(el, encoding='unicode'))); n += 1
                el.clear()
                while el.getprevious() is not None:
                    del el.getparent()[0]
        except Exception as e:
            report.append(f'PARTIAL {url}: {e}')
        for oid, lst in mine.items():
            if len(lst) > len(best.get(oid, [])):
                best[oid] = lst
        report.append(f'{len(seen):4d}/{len(idmap):<4d} channels {n:6d} shows {time.time() - t0:5.0f}s  {url}')
        print(report[-1], flush=True)
    chans = list(chan_by_id.values())
    lastend = {}
    for oid, lst in best.items():
        for a, b, x in lst:
            progs.append(x)
        lastend[oid] = max(b for a, b, x in lst)
    dmap = conf.get('dummy', {})
    if dmap:
        dc, dp = dummies({k: v for k, v in dmap.items() if k not in best}, lo, hi)
        chans += dc; progs += dp
        report.append(f'{len(dc):4d}/{len(dmap):<4d} channels {len(dp):6d} shows     0s  placeholder guide (24/7 news streams)')
        print(report[-1], flush=True)
    fmap = conf.get('fallback', {})
    if fmap:
        have = set()
        for p in progs:
            i = p.find('channel="')
            if i >= 0:
                have.add(p[i + 9:p.index('"', i + 9)])
        fc, fp = fallbacks(fmap, have, lo, hi)
        import re as _r
        names = {}
        for oid, c in chan_by_id.items():
            m = _r.search(r'<display-name[^>]*>([^<]+)', c)
            if m:
                names[oid] = m.group(1).replace('&amp;', '&')
        names.update(fmap)
        tp = topups(best, names, lo, hi)
        fp += tp
        import re as _re
        idof = lambda c: (_re.search(r'id=["\']([^"\']*)', c) or [None, None])[1]
        cids = {idof(c) for c in chans}
        chans += [c for c in fc if idof(c) not in cids]
        progs += fp
        report.append(f'{len(fc):4d}/{len(fmap):<4d} channels {len(fp) - len(tp):6d} shows     0s  placeholder guide (channels with no listings)')
        report.append(f'{len(best):4d}      channels {len(tp):6d} shows     0s  filler for gaps and after real listings run out')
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
