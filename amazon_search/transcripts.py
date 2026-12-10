"""Un solo modulo per le trascrizioni dei video: cache su disco, catena di fonti GRATUITE e conteggio dei costi.

Ordine delle fonti (si ferma alla prima che risponde):
  1. cache        (cache_dir/<id>.json, anche il "non c'e'" e' ricordato: niente richieste ripetute)
  2. sottotitoli gia' presenti in `subs_dir` (<id>*.vtt / .srt / .json / .txt): costo zero, nessuna rete
  3. yt-dlp       (sottotitoli pubblici/automatici di YouTube) se installato: gratuito
  4. Supadata     SOLO se allow_paid=True e SUPADATA_KEY e' impostata (a pagamento: ogni chiamata e' contata)
  5. nessuna      -> source='none'; chi chiama prosegue con titolo+descrizione
Nessuna chiave e' obbligatoria. `store.costs` dice quante richieste per fonte e quante a pagamento.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_TS = re.compile(r'(?:(\d+):)?(\d+):(\d+)[.,](\d+)')


def _secs(s):
    m = _TS.search(s)
    h, mi, se, ms = m.groups(); return int(h or 0) * 3600 + int(mi) * 60 + int(se) + int(ms.ljust(3, '0')[:3]) / 1000


def parse_subtitles(text):
    """VTT o SRT -> [{'t': secondi, 'text': ...}]. I sottotitoli automatici ripetono le righe a scorrimento: una riga gia' vista di recente non si riemette."""
    segs, recent = [], []
    for block in re.split(r'\n\s*\n', text.replace('\r', '')):
        lines = [l for l in block.split('\n') if l.strip()]
        i = next((k for k, l in enumerate(lines) if '-->' in l), None)
        if i is None: continue
        t = _secs(lines[i].split('-->')[0])
        for l in lines[i + 1:]:
            l = ' '.join(re.sub(r'<[^>]+>', '', l).split())
            if l and l not in recent: segs.append({'t': t, 'text': l}); recent = (recent + [l])[-6:]
    return segs


def _read_local(path):
    p = str(path); raw = open(p, encoding='utf-8', errors='replace').read()
    if p.endswith('.json'):
        d = json.loads(raw); d = d.get('segments', d) if isinstance(d, dict) else d
        return [{'t': float(x.get('t', 0)), 'text': x['text']} for x in d if isinstance(x, dict) and x.get('text')]
    if p.endswith('.txt'): return [{'t': 0.0, 'text': ' '.join(raw.split())}] if raw.strip() else []
    return parse_subtitles(raw)


class TranscriptStore:
    def __init__(self, cache_dir, subs_dir=None, langs=('it', 'en'), use_ytdlp=True, allow_paid=False, supadata_key=None, timeout=60):
        self.cache = Path(cache_dir); self.cache.mkdir(parents=True, exist_ok=True)
        self.subs_dir = subs_dir; self.langs = tuple(langs); self.timeout = timeout; self.allow_paid = allow_paid
        self.supadata_key = supadata_key if supadata_key is not None else os.environ.get('SUPADATA_KEY', '')
        self.ytdlp = self._find_ytdlp() if use_ytdlp else None
        self.costs = {'cache': 0, 'file_locale': 0, 'ytdlp': 0, 'supadata_a_pagamento': 0, 'nessuna': 0}

    @staticmethod
    def _find_ytdlp():
        exe = shutil.which('yt-dlp')
        if exe: return [exe]
        try:
            import yt_dlp  # noqa: F401
            return [sys.executable, '-m', 'yt_dlp']
        except ImportError: return None

    def capabilities(self):
        """Cosa e' disponibile adesso, in chiaro (da stampare all'utente)."""
        return {'cache': True, 'file_locale': bool(self.subs_dir), 'ytdlp': bool(self.ytdlp),
                'supadata': bool(self.supadata_key and self.allow_paid)}

    def get(self, vid):
        """-> {'id','source','lang','segments','text'}; source in cache|file_locale|ytdlp|supadata|none."""
        cp = self.cache / f'{vid}.json'
        if cp.exists():
            try:
                r = json.loads(cp.read_text(encoding='utf-8')); self.costs['cache'] += 1; r['from_cache'] = True; return r
            except ValueError: pass
        r = self._local(vid) or self._ytdlp(vid) or self._supadata(vid)
        if not r: r = {'id': vid, 'source': 'none', 'lang': None, 'segments': []}; self.costs['nessuna'] += 1
        r['text'] = ' '.join(s['text'] for s in r['segments'])
        tmp = cp.with_suffix('.tmp'); tmp.write_text(json.dumps(r, ensure_ascii=False), encoding='utf-8'); tmp.replace(cp)
        return r

    def _pick(self, files):
        for lg in self.langs:
            for f in files:
                if f'.{lg}.' in os.path.basename(f) or f'.{lg}-orig.' in os.path.basename(f): return f, lg
        return (files[0], None) if files else (None, None)

    def _local(self, vid):
        if not self.subs_dir: return None
        files = sorted(glob.glob(os.path.join(self.subs_dir, f'{vid}*.*')))
        files = [f for f in files if f.endswith(('.vtt', '.srt', '.json', '.txt'))]
        f, lg = self._pick(files)
        if not f: return None
        try: segs = _read_local(f)
        except (OSError, ValueError, KeyError): return None
        if not segs: return None
        self.costs['file_locale'] += 1; return {'id': vid, 'source': 'file_locale', 'lang': lg, 'segments': segs}

    def _ytdlp(self, vid):
        if not self.ytdlp: return None
        with tempfile.TemporaryDirectory() as td:  # lingue esatte, niente wildcard: 'it.*' prende le traduzioni automatiche e YouTube risponde 429
            try:
                subprocess.run(self.ytdlp + ['-i', '--skip-download', '--write-auto-subs', '--write-subs', '--sub-langs', ','.join(x for l in self.langs for x in (l + '-orig', l)),
                               '--sub-format', 'vtt', '-o', os.path.join(td, f'{vid}.%(ext)s'), f'https://www.youtube.com/watch?v={vid}', '--no-warnings'],
                               capture_output=True, text=True, timeout=self.timeout)
            except (OSError, subprocess.TimeoutExpired): return None
            f, lg = self._pick(sorted(glob.glob(os.path.join(td, f'{vid}.*.vtt'))))
            segs = parse_subtitles(open(f, encoding='utf-8', errors='replace').read()) if f else []
        if not segs: return None
        self.costs['ytdlp'] += 1; return {'id': vid, 'source': 'ytdlp', 'lang': lg, 'segments': segs}

    def _supadata(self, vid):
        if not (self.allow_paid and self.supadata_key): return None
        import httpx
        self.costs['supadata_a_pagamento'] += 1  # contata anche se fallisce: la richiesta parte
        try:
            r = httpx.get('https://api.supadata.ai/v1/youtube/transcript', params={'videoId': vid}, headers={'x-api-key': self.supadata_key}, timeout=12)
            c = r.json().get('content') if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError): return None
        segs = [{'t': x['offset'] / 1000, 'text': x['text']} for x in c if isinstance(x, dict) and isinstance(x.get('text'), str) and isinstance(x.get('offset'), (int, float))] if isinstance(c, list) else []
        return {'id': vid, 'source': 'supadata', 'lang': None, 'segments': segs} if segs else None

    def cost_report(self):
        c = self.costs; paid = c['supadata_a_pagamento']
        return (f"trascrizioni: {c['cache']} da cache, {c['file_locale']} da file locali, {c['ytdlp']} da yt-dlp, {c['nessuna']} senza trascrizione; "
                f"richieste a pagamento: {paid}" + ('' if paid else ' (costo 0)'))


def demo():
    import tempfile as tf
    with tf.TemporaryDirectory() as d:
        sd = Path(d) / 'subs'; sd.mkdir()
        (sd / 'abc.it.vtt').write_text('WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nciao <c>mondo</c>\n\n00:00:03.000 --> 00:00:05.000\nciao mondo\n\n00:01:02.500 --> 00:01:04.000\nseconda frase\n', encoding='utf-8')
        s = TranscriptStore(Path(d) / 'cache', subs_dir=sd, use_ytdlp=False)
        r = s.get('abc'); assert r['source'] == 'file_locale' and r['lang'] == 'it' and len(r['segments']) == 2 and r['segments'][1]['t'] == 62.5, r
        assert s.get('abc')['from_cache'] and s.costs['cache'] == 1
        assert s.get('zzz')['source'] == 'none' and s.costs['nessuna'] == 1
        assert s.get('zzz')['source'] == 'none'  # il "non c'e'" e' in cache: nessuna seconda ricerca
        assert not s.capabilities()['supadata'] and 'a pagamento: 0' in s.cost_report()
    print('transcripts self-check: PASS')


if __name__ == '__main__': demo()
