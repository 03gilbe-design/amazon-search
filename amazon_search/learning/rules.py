"""Estrattore SENZA modello: frasi della trascrizione che toccano la richiesta o contengono una misura, con citazione identica.

Stessa interfaccia di LocalTransformersExtractor (`extract(testo, categoria) -> {claims, relations}`) e stesso validatore
(la citazione deve essere presente nel testo). Limiti dichiarati: nessuna relazione tra atomi (serve un modello per inferirle),
polarita' da un piccolo lessico, l'atomo e' il termine della richiesta o il tipo di misura. E' la modalita' gratuita, non la migliore.
"""
import re
import unicodedata

from .semantics import validate_extraction

_MEASURE = re.compile(r'(\d+(?:[.,]\d+)?)\s?(%|fps|mp|gb|mb|mm|cm|hz|ore|h|min|w|v|k|euro|€|\$)(?![a-z])', re.I)
_POS = re.compile(r'\b(ottim\w*|bene|buon\w*|eccellent\w*|good|great|excellent|sharp|clear|works?\s+well)\b', re.I)
_NEG = re.compile(r'\b(mal\w*|problem\w*|difett\w*|scars\w*|sfocat\w*|bad|poor|issue|blurry|fails?|broken|worse)\b', re.I)


def _plain(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', s.lower()) if not unicodedata.combining(c))


class RuleExtractor:
    def __init__(self, request, synonyms=()):
        self.terms = sorted({w for w in _plain(' '.join([request, *synonyms])).split() if len(w) >= 4})
        self.label = request.strip()

    def extract(self, text, category='unknown'):
        claims = []
        for s in re.split(r'(?<=[.!?])\s+|\n+', text):
            s = s.strip()
            if len(s) < 15: continue
            ps = _plain(s); hits = [t for t in self.terms if t[:max(4, len(t) - 2)] in ps]; m = _MEASURE.search(s)
            if not hits and not m: continue
            pos, neg = bool(_POS.search(s)), bool(_NEG.search(s))
            claims.append({'atom': self.label if hits else f'misura {m.group(2).lower()}', 'type': 'performance' if m else 'other',
                           'value': m.group(1).replace(',', '.') if m else None, 'unit': m.group(2) if m else None, 'scenario': None,
                           'polarity': 'mixed' if pos and neg else 'positive' if pos else 'negative' if neg else 'unknown',
                           'consequence_kind': 'unknown', 'evidence_quote': s})
        return validate_extraction({'claims': claims, 'relations': []}, text)
