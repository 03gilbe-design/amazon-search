"""amazon_search: ricerca prodotti Amazon (`amazon/`) e analisi video (`video/`).

Compatibilita' all'indietro: i moduli spostati in `amazon/` e `video/` restano
importabili con il vecchio nome (`amazon_search.pipeline`, `python -m
amazon_search.video_review`...). L'alias restituisce lo STESSO oggetto modulo
del nome nuovo, quindi patch e stato condiviso funzionano uguale.
"""
import importlib
import importlib.abc
import importlib.util
import sys

_MOVED = {
    "amazon": "searcher specs imagecache dedup scoring query_suggest pipeline "
              "enrich report html_gen render montage night_runner config_search",
    "video": "video_census video_comment_triage video_compare_labels video_discovery "
             "video_group_titles video_ingest_batch video_pipeline video_provenance "
             "video_review video_triage youtube_data transcripts relevance "
             "frame_check validation_set",
}
_NEW = {n: sub for sub, names in _MOVED.items() for n in names.split()}


class _OldNameAlias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """amazon_search.<vecchio> -> amazon_search.<amazon|video>.<vecchio>."""

    def __init__(self):
        self._saved = {}

    def find_spec(self, fullname, path=None, target=None):
        pkg, _, name = fullname.rpartition(".")
        if pkg != __name__ or name not in _NEW:
            return None
        real = importlib.util.find_spec(f"{__name__}.{_NEW[name]}.{name}")
        return importlib.util.spec_from_loader(fullname, self, origin=real.origin)

    def create_module(self, spec):
        name = spec.name.rpartition(".")[2]
        real = importlib.import_module(f"{__name__}.{_NEW[name]}.{name}")
        # l'import machinery riscrive __spec__/__loader__: li salvo per ripristinarli
        self._saved[real.__name__] = (real.__spec__, real.__loader__)
        return real

    def exec_module(self, module):
        module.__spec__, module.__loader__ = self._saved.pop(module.__name__)

    def get_code(self, fullname):  # serve a `python -m amazon_search.<vecchio>`
        name = fullname.rpartition(".")[2]
        real = importlib.util.find_spec(f"{__name__}.{_NEW[name]}.{name}")
        return real.loader.get_code(real.name)


sys.meta_path.append(_OldNameAlias())
