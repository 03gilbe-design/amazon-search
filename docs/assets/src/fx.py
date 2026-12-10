import sys, numpy as np, cairosvg, io
from PIL import Image
rng = np.random.default_rng(3)
def render(svg, out, scale=2, glitch_rows=((0, 80), (585, 635)), sigma=9):
    png = cairosvg.svg2png(url=svg, scale=scale); im = Image.open(io.BytesIO(png)).convert('RGB'); a = np.asarray(im).astype(np.float32); H, W = a.shape[:2]
    for (y0, y1) in glitch_rows:                       # fette orizzontali spostate + scarto canali (solo nei margini)
        y = y0 * scale
        while y < y1 * scale:
            h = int(rng.integers(3, 14)) * scale; dx = int(rng.integers(-60, 60)) * scale if rng.random() < .55 else 0
            if dx: a[y:y + h] = np.roll(a[y:y + h], dx, axis=1); a[y:y + h, :, 0] = np.roll(a[y:y + h, :, 0], 4 * scale, axis=1)
            y += h + int(rng.integers(2, 30)) * scale
    a += rng.normal(0, sigma, a.shape[:2])[..., None]                       # grana (stessa tecnica di registro_noise.grana)
    yy, xx = np.mgrid[0:H, 0:W]; v = 1 - .22 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2); a *= v[..., None]   # vignettatura leggera
    Image.fromarray(np.clip(a, 0, 255).astype('uint8')).save(out, optimize=True)
G = {'banner': ((0, 20), (585, 635)), 'livelli': ((0, 50), (560, 600)), 'mappa': ((0, 40),)}
for n in G: render(n + '.svg', n + '.png', glitch_rows=G[n])
print('ok')
