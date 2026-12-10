import random, math, html
R = random.Random(7); BG, LAV, INK, WH, HOT = '#2d2a9e', '#b9b5f3', '#1b1773', '#ecebff', '#f7c21b'
FONT = "font-family=\"'JetBrains Mono','Cascadia Mono',Consolas,'Courier New',monospace\""; CW = 9.6
SNIP = ["def rrf(*scores, k=60):", "out[ok] += 1. / (k + r[ok])", "lab = HDBSCAN(min_cluster_size=8).fit_predict(Z)", "E = embed(text, 'passage', cache=cache)", "codes, brands = discover_products(title)",
 "def mmr(E, rel, k, lam=.7):", "pick = cand[int(np.argmax(lam * rn[cand] - (1 - lam) * sim))]", "return {'rows': rows, 'groups': groups, 'selection': sel}", "umap.UMAP(n_components=10, metric='cosine')",
 "P = multilabel(E, weak, seed=seed)", "tok = _model(MODEL).tokenizer", "abstain_topic = not (P[j] >= .5).any()", "for g in sizes: sel += mmr(E[m], prio[m], quota[g])", "# atom -> group -> relation", "class RefBench:  # gold / silver / unvalidated"]
def t(x, y, s, size=16, fill=LAV, op=1, w=None, weight=400, anchor='start'):
    w = w or len(s) * size * .6; return f'<text x="{x}" y="{y}" {FONT} font-size="{size}" font-weight="{weight}" fill="{fill}" opacity="{op}" textLength="{w:.1f}" lengthAdjust="spacingAndGlyphs" text-anchor="{anchor}" xml:space="preserve">{html.escape(s)}</text>'
def tag(x, y, s, size=15, bg=LAV, fg=INK, pad=6):
    w = len(s) * size * .6; return f'<rect x="{x-pad}" y="{y-size}" width="{w+2*pad:.1f}" height="{size+8}" fill="{bg}"/>' + t(x, y, s, size, fg)
def corrupt(s):
    s = list(s)
    for _ in range(R.randint(0, 3)):
        i = R.randrange(len(s)); s[i] = R.choice(' +>){;0') if R.random() < .6 else s[R.randrange(len(s))]
    return ''.join(s)
def texture(W, H, keep=(), size=16, dim=.2, nblocks=22):
    o = []; lh = size * 1.4; cols = int(W / (size * .6))
    for r in range(int(H / lh)):
        y = 18 + r * lh; line = ''
        while len(line) < cols: line += corrupt(R.choice(SNIP)) + R.choice(['  ', ' ', '   '])
        o.append(t(0, y, line[:cols], size, LAV, dim, cols * size * .6))
    for _ in range(nblocks):
        x = R.randrange(0, cols - 12) * size * .6; y = R.randrange(0, int(H / lh)) * lh + 4; n = R.randint(6, 22); s = corrupt(R.choice(SNIP))[:n].ljust(n)
        if any(kx0 - 40 < x < kx1 and ky0 - 20 < y < ky1 for kx0, ky0, kx1, ky1 in keep): continue
        o.append(f'<rect x="{x:.1f}" y="{y-size+3:.1f}" width="{n*size*.6:.1f}" height="{lh-2:.1f}" fill="{LAV}" opacity=".30"/>' + t(x, y + 1, s, size, INK, .55, n * size * .6))
    return ''.join(o)
def atoms(cx, cy, r, n, size=7, op=1, hot=1):
    o = []
    for i in range(n):
        a = R.random() * 6.283; d = r * math.sqrt(R.random()) * .85; c = HOT if i < hot else WH; sz = size + (3 if i < hot else 0)
        o.append(f'<rect x="{cx+d*math.cos(a)-sz/2:.1f}" y="{cy+d*math.sin(a)-sz/2:.1f}" width="{sz}" height="{sz}" fill="{c}" opacity="{op}"/>')
    return ''.join(o)
def halftone(x0, y0, w, h, step=11, rmax=4.6, side='bottom'):
    o = []
    for i in range(int(w / step)):
        for j in range(int(h / step)):
            k = j / (h / step) if side == 'bottom' else 1 - j / (h / step); r = rmax * k ** 1.3
            if r > .6: o.append(f'<circle cx="{x0+i*step+(step/2 if j%2 else 0):.1f}" cy="{y0+j*step:.1f}" r="{r:.2f}" fill="{LAV}" opacity=".85"/>')
    return ''.join(o)
import re as _re
def logo(slug, x, y, size=26, fill=WH):
    d = _re.search(r' d="([^"]+)"', open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', 'logos', slug + '.svg'), encoding='utf-8').read()).group(1)
    return f'<g transform="translate({x} {y}) scale({size/24:.3f})"><path d="{d}" fill="{fill}"/></g>'
def svg(W, H, body): return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img"><rect width="{W}" height="{H}" fill="{BG}"/>{body}</svg>'
# ---------------- BANNER 1280x640
W, H = 1280, 640; b = ['<defs><clipPath id="L"><rect x="0" y="0" width="620" height="640"/></clipPath></defs><g clip-path="url(#L)">' + texture(W, H, keep=[(40, 90, 640, 560)], dim=.16) + '</g>']
def binfield(x0, x1, y0, y1, size=16):
    o = []; lh = size * 1.4; n = int((x1 - x0) / (size * .6))
    for r in range(int((y1 - y0) / lh)):
        line = ''.join(R.choice('01') if R.random() > .12 else ' ' for _ in range(n)); o.append(t(x0, y0 + r * lh, line, size, LAV, .17, n * size * .6))
    return ''.join(o)
b.append(binfield(620, 1280, 24, 560))
# area "cancellata": il rullo cancella i video rumore (-1) -> grana
for k in range(16): b.append(f'<ellipse cx="1000" cy="300" rx="{150+k*9}" ry="{36+k*3.2}" transform="rotate(-24 1000 300)" fill="{BG}" opacity=".16"/>')
b.append(tag(870, 520, '░▒▓ noise = wiped out (-1)', 14, BG, WH, 5))
b.append(f'<rect x="40" y="96" width="560" height="470" fill="{BG}" opacity=".86"/>')
b.append(f'<rect x="56" y="118" width="380" height="104" fill="{LAV}"/>' + t(70, 198, 'VIDEO', 100, INK, w=352, weight=800))
b.append(f'<rect x="56" y="232" width="520" height="104" fill="{LAV}"/>' + t(68, 308, 'ORGANIZER', 90, INK, w=486, weight=800))
for i, s in enumerate(['thousands of videos in,', 'groups you can act on out.']): b.append(t(60, 392 + i * 30, s, 24, WH, w=len(s) * 14.4))
for i, s in enumerate(['atom  -> group  -> relation', 'embed + UMAP + HDBSCAN + RRF + MMR', 'free / local / no paid API']): b.append(t(60, 470 + i * 26, s, 16, LAV, .9))
b.append(tag(60, 548, 'gold | silver | unvalidated', 14))
# atom diagram right
nodes = [(790, 200, 70, 'firmware update', 16), (1090, 170, 62, 'sd card format', 12), (960, 370, 78, 'night test', 20), (1150, 480, 58, 'best 2026', 13)]
links = [(0, 2, 'same product'), (1, 2, 'compare'), (2, 3, 'evidence?'), (0, 1, 'same brand')]
for a, c, lab in links:
    (x1, y1, *_), (x2, y2, *_) = nodes[a], nodes[c]; mx = (x1 + x2) / 2; b.append(f'<path d="M{x1} {y1} H{mx} V{y2} H{x2}" fill="none" stroke="{LAV}" stroke-width="2" stroke-dasharray="2 6" opacity=".9"/>')
    ly = {'compare': 325, 'evidence?': 412}.get(lab, (y1 + y2) / 2 + 5); b.append(tag(mx + 8, ly, lab, 13, BG, LAV, 4))
for x, y, r, lab, n in nodes:
    b.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{BG}" fill-opacity=".92" stroke="{LAV}" stroke-width="3"/>' + atoms(x, y, r, n, hot=2) + tag(x - len(lab) * 4.5, y + r + 28, lab, 15))
b.append(halftone(0, 560, 1280, 80)); b.append(f'<rect x="1004" y="48" width="13" height="13" fill="{HOT}"/>'); b.append(tag(1026, 60, 'picked to dig into', 13, BG, WH, 4)); b.append(tag(700, 58, 'L0 [ ] atom = video', 14, BG, WH, 4)); b.append(tag(700, 80, 'L1 ( ) group / product / type', 14, BG, WH, 4)); b.append(tag(700, 102, 'L2 -+- relation between atoms', 14, BG, WH, 4))
b.append(logo('youtube', 1196, 24, 30, WH)); b.append(t(1148, 46, 'from', 15, LAV, .8)); open('banner.svg', 'w', encoding='utf-8').write(svg(W, H, ''.join(b)))
# ---------------- LIVELLI 1280x600
W, H = 1280, 600; b = [texture(W, H, keep=[(30, 60, 1250, 560)], dim=.12, nblocks=14)]
b.append(f'<rect x="24" y="24" width="1232" height="552" fill="{BG}" opacity=".9"/>')
cols = [(70, 'LEVEL 0', 'ATOMS', ['a video: id, title,', 'description, transcript', 'segment, claim', '', 'raw, unlabeled,', 'thousands']),
        (470, 'LEVEL 1', 'GROUPS', ['atoms of atoms:', 'product  (what)', 'content type  (how)', 'topic  (about)', '', 'discovered, not', 'imposed. noise = -1']),
        (870, 'LEVEL 2', 'RELATIONS', ['links between', 'groups and requests:', 'same product, compare,', 'answers "good rear', 'camera?", is it', 'evidence or opinion?'])]
for x, lv, nm, lines in cols:
    b.append(tag(x, 90, lv, 16, WH, INK, 8)); b.append(t(x, 160, nm, 54, WH, w=len(nm) * 32.4, weight=800))
    for i, s in enumerate(lines): b.append(t(x, 400 + i * 24, s, 17, LAV, w=len(s) * 10.2))
for i in range(88): b.append(f'<rect x="{80+(i%11)*30}" y="{200+(i//11)*22}" width="14" height="14" fill="{WH}" opacity="{R.choice([1,1,.8,.55])}"/>')
for gx, gy, gr, n in [(560, 270, 55, 18), (660, 320, 48, 14), (520, 340, 38, 9), (630, 215, 34, 7)]:
    b.append(f'<circle cx="{gx}" cy="{gy}" r="{gr}" fill="none" stroke="{LAV}" stroke-width="3"/>' + atoms(gx, gy, gr, n))
pts = [(950, 230), (1090, 205), (1150, 320), (1010, 335), (1090, 280)]
for a, c in [(0, 1), (1, 4), (4, 3), (3, 0), (4, 2), (1, 2)]: b.append(f'<path d="M{pts[a][0]} {pts[a][1]} H{(pts[a][0]+pts[c][0])/2} V{pts[c][1]} H{pts[c][0]}" fill="none" stroke="{LAV}" stroke-width="2" stroke-dasharray="2 6"/>')
for (x, y) in pts: b.append(f'<circle cx="{x}" cy="{y}" r="22" fill="{LAV}"/><rect x="{x-6}" y="{y-6}" width="12" height="12" fill="{INK}"/>')
for ax in (400, 800): b.append(t(ax, 300, '>>>', 40, LAV, w=70, weight=800))
b.append(logo('youtube', 190, 66, 30, WH)); b.append(halftone(0, 540, 1280, 60)); open('livelli.svg', 'w', encoding='utf-8').write(svg(W, H, ''.join(b)))
print('ok')

# ---------------- MAPPA 1280x720
W, H = 1280, 720; b = [texture(W, H, keep=[(30, 60, 1250, 700)], dim=.10, nblocks=10), f'<rect x="24" y="24" width="1232" height="672" fill="{BG}" opacity=".92"/>']
b.append(t(60, 80, 'PROJECT MAP', 40, WH, w=11 * 24, weight=800)); b.append(t(60, 108, 'atoms -> groups -> relations  |  amazon_search/', 16, LAV, w=44 * 9.6))
L = [(60, 'ATOMS: collect', ['searcher', 'brightdata', 'imagecache', 'enrich', 'spec_parser', 'youtube_data', 'video_census', 'channel_discovery']),
     (470, 'GROUPS: organize', ['dedup', 'video_organizer', 'group_titles', 'video_triage', 'query_suggest', 'montage']),
     (880, 'RELATIONS: decide', ['scoring', 'evidence_score', 'video_review', 'video_discovery', 'compare_labels', 'comment_triage', 'refbench', 'report'])]
for x, nm, mods in L:
    b.append(f'<rect x="{x-8}" y="146" width="{len(nm)*13.2+16:.0f}" height="30" fill="{LAV}"/>' + t(x, 169, nm, 22, INK, w=len(nm) * 13.2, weight=700))
    for i, m in enumerate(mods):
        yy = 214 + i * 34; b.append(f'<rect x="{x}" y="{yy-14}" width="12" height="12" fill="{HOT if m in ("video_organizer","refbench") else WH}"/>' + t(x + 24, yy - 2, m, 18, WH, w=len(m) * 10.8))
for ax in (410, 820): b.append(t(ax, 300, '>>>', 34, LAV, w=62, weight=800))
b.append(f'<line x1="60" y1="500" x2="1220" y2="500" stroke="{LAV}" stroke-width="2" stroke-dasharray="2 6"/>')
D = [('tests/', 'automatic tests'), ('docs/', 'guides + graphics'), ('benchmarks/', 'Kaggle scripts'), ('webui/', 'local web UI'), ('scripts/', 'night + upkeep'), ('tools/', 'small commands'), ('experiments/', 'closed experiments')]
for i, (f, d) in enumerate(D):
    x = 60 + (i % 4) * 295; y = 548 + (i // 4) * 62; b.append(tag(x, y, f, 17) + t(x, y + 24, d, 14, LAV, .85))
for i, sl in enumerate(('github', 'kaggle', 'googledrive', 'huggingface', 'python', 'scikitlearn')): b.append(logo(sl, 900 + i * 54, 600, 32, LAV))
b.append(t(900, 664, 'built with / runs on', 13, LAV, .8)); b.append(halftone(0, 672, 1280, 48))
open('mappa.svg', 'w', encoding='utf-8').write(svg(W, H, ''.join(b)))
