# webui/

Interfaccia web locale (Flask) sopra la stessa pipeline della CLI: non la sostituisce.

Lancio, dalla radice del repo:

    python -m webui.app

Si apre su `http://127.0.0.1:5000` (porta 5000, `debug=False`).

- `app.py`: applicazione Flask e route.
- `templates/`: `index.html` (ricerca), `loading.html`, `report.html`, `product.html`, `categorize.html`, `settings.html`, `base.html`.
- `static/`: `style.css` e animazioni SVG in `static/anim/` (`clustering.svg`, `dup_merge.svg`); esiste anche `webui/style.css` alla radice di `webui/`, non usato dai template.
