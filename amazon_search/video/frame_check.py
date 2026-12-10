"""Verifica sui FOTOGRAMMI se un video mostra quello che la richiesta chiede (es. "camera posteriore"). Tre livelli, dal piu' semplice:
  1. 'manuale'  sempre disponibile: estrae i fotogrammi ai secondi indicati e fa un foglio-contatti da guardare a occhio;
  2. 'ocr'      se Tesseract e' installato (gratuito, locale): cerca le parole della richiesta nel testo letto dal fotogramma;
  3. 'vision'   se c'e' OPENROUTER_KEY e si passa vision=True: un modello vision gratuito risponde si'/no. NON obbligatorio.
Se un livello manca lo dice (campo 'note') e scende al successivo: non si ferma mai. I video si scaricano a bassa qualita' in una cartella
temporanea (tetto di dimensione) e si cancellano subito. Generico: nessun percorso o prodotto cablato.
"""
import base64
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

from amazon_search.video.relevance import _plain


def find_tesseract():
    exe = shutil.which('tesseract')
    if exe: return exe
    for p in (r'C:\Program Files\Tesseract-OCR\tesseract.exe', r'C:\Program Files (x86)\Tesseract-OCR\tesseract.exe', '/usr/bin/tesseract'):
        if os.path.exists(p): return p
    return None


def download_lowres(vid, tmpdir, max_mb=40, timeout=300):
    """Scarica il video alla qualita' piu' bassa. Ritorna il percorso o None (yt-dlp assente, video non disponibile, troppo grande)."""
    exe = shutil.which('yt-dlp')
    cmd = [exe] if exe else [sys.executable, '-m', 'yt_dlp']
    try:
        subprocess.run(cmd + ['-f', 'wv*[vcodec^=avc1]/wv*[ext=mp4]/wv*/worst', '--max-filesize', f'{max_mb}M', '-o', os.path.join(tmpdir, f'{vid}.%(ext)s'),
                              '--no-warnings', f'https://www.youtube.com/watch?v={vid}'], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired): return None
    f = [p for p in glob.glob(os.path.join(tmpdir, f'{vid}.*')) if not p.endswith(('.part', '.ytdl'))]
    return f[0] if f else None


def grab_frames(video_path, times, out_dir):
    """-> [(t, percorso_jpg)] per i secondi richiesti (quelli oltre la durata sono saltati)."""
    import cv2
    os.makedirs(out_dir, exist_ok=True); cap = cv2.VideoCapture(str(video_path)); out = []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000); ok, img = cap.read()
        if ok:
            p = os.path.join(out_dir, f'f{int(t):06d}.jpg'); cv2.imwrite(p, img); out.append((float(t), p))
    cap.release(); return out


def contact_sheet(frames, path, thumb=(320, 180), cols=4):
    from PIL import Image, ImageDraw
    if not frames: return None
    rows = (len(frames) + cols - 1) // cols; sheet = Image.new('RGB', (cols * thumb[0], rows * thumb[1]), 'white')
    for k, (t, p) in enumerate(frames):
        im = Image.open(p).convert('RGB'); im.thumbnail(thumb); x, y = (k % cols) * thumb[0], (k // cols) * thumb[1]
        sheet.paste(im, (x, y)); ImageDraw.Draw(sheet).text((x + 4, y + 4), f't={int(t)}s', fill='yellow')
    sheet.save(path, quality=85); return path


def _terms(request, synonyms=()):
    return sorted({w for w in _plain(' '.join([request, *synonyms])).replace('-', ' ').split() if len(w) >= 4})


def ocr_hit(image_path, terms, tesseract):
    import pytesseract
    from PIL import Image
    pytesseract.pytesseract.tesseract_cmd = tesseract
    try: txt = _plain(pytesseract.image_to_string(Image.open(image_path)))
    except Exception: return None
    return any(t[:max(4, len(t) - 2)] in txt for t in terms)  # tollera la desinenza (posteriore/posteriori)


def vision_hit(image_path, request, models=None):
    """Si'/no da un modello vision gratuito (OpenRouter). None se manca la chiave o nessun modello risponde."""
    key = next((os.environ[k] for k in ('OPENROUTER_KEY', 'OPENROUTER_KEY2', 'OPENROUTER_KEY3', 'OPENROUTER_API_KEY') if os.environ.get(k)), '')
    if not key: return None
    import httpx
    b64 = base64.b64encode(open(image_path, 'rb').read()).decode()
    for m in (models or os.environ.get('FRAME_VISION_MODELS', 'meta-llama/llama-3.2-11b-vision-instruct:free,qwen/qwen2.5-vl-7b-instruct:free').split(',')):
        try:
            r = httpx.post('https://openrouter.ai/api/v1/chat/completions', headers={'Authorization': f'Bearer {key}'}, timeout=60,
                           json={'model': m, 'max_tokens': 20, 'messages': [{'role': 'user', 'content': [
                               {'type': 'text', 'text': f'Does this video frame clearly show: "{request}"? Answer only YES or NO.'},
                               {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}}]}]})
            if r.status_code == 200: return 'yes' in (r.json()['choices'][0]['message'].get('content') or '').lower()
        except (httpx.HTTPError, ValueError, KeyError): continue
    return None


def check_video(video_path, times, request, out_dir, synonyms=(), vision=False):
    """-> {'mode','note','frames':[{'t','path','ocr','vision'}],'sheet'}. Il livello piu' alto disponibile vince; i mancanti sono spiegati in 'note'."""
    frames = grab_frames(video_path, times, out_dir); notes = []; tess = find_tesseract(); terms = _terms(request, synonyms)
    if not tess: notes.append('Tesseract non installato: niente OCR (solo foglio-contatti da guardare a mano)')
    if vision and not any(os.environ.get(k) for k in ('OPENROUTER_KEY', 'OPENROUTER_KEY2', 'OPENROUTER_KEY3', 'OPENROUTER_API_KEY')): notes.append('OPENROUTER_KEY assente: niente modello vision')
    res = []
    for t, p in frames:
        res.append({'t': t, 'path': p, 'ocr': ocr_hit(p, terms, tess) if tess else None, 'vision': vision_hit(p, request) if vision else None})
    mode = 'vision' if any(r['vision'] is not None for r in res) else ('ocr' if any(r['ocr'] is not None for r in res) else 'manuale')
    return {'mode': mode, 'note': '; '.join(notes), 'frames': res, 'sheet': contact_sheet(frames, os.path.join(out_dir, 'contatti.jpg'))}


def check_ids(ids_times, request, out_dir, synonyms=(), vision=False, max_mb=40):
    """ids_times: {video_id: [secondi]} -> {video_id: risultato|{'mode':'non_scaricato'}}. Scarica uno alla volta e cancella."""
    out = {}
    for vid, times in ids_times.items():
        with tempfile.TemporaryDirectory() as td:
            vp = download_lowres(vid, td, max_mb)
            out[vid] = check_video(vp, times, request, os.path.join(out_dir, vid), synonyms, vision) if vp else {'mode': 'non_scaricato', 'note': 'video non scaricabile (yt-dlp assente, non disponibile o oltre il tetto)', 'frames': [], 'sheet': None}
    return out


def demo():
    import cv2, numpy as np
    with tempfile.TemporaryDirectory() as d:
        vp = os.path.join(d, 'v.avi'); w = cv2.VideoWriter(vp, cv2.VideoWriter_fourcc(*'MJPG'), 5, (640, 360))
        for k in range(30):
            im = np.full((360, 640, 3), 255, np.uint8)
            if k >= 15: cv2.putText(im, 'REAR CAMERA', (40, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.5, (0, 0, 0), 6)
            w.write(im)
        w.release()
        r = check_video(vp, [0.5, 4.0, 99], 'rear camera', os.path.join(d, 'o'))
        assert len(r['frames']) == 2 and os.path.exists(r['sheet']), r  # il secondo 99 e' oltre la durata: saltato
        if find_tesseract(): assert r['mode'] == 'ocr' and [f['ocr'] for f in r['frames']] == [False, True], r
        else: assert r['mode'] == 'manuale' and 'Tesseract' in r['note']
    print('frame_check self-check: PASS mode=' + r['mode'])


if __name__ == '__main__': demo()
