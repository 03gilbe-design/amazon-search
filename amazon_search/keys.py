"""Un solo punto per le chiavi Groq (prima c'erano quattro elenchi diversi). Nessuna chiave e' obbligatoria."""
import os
import re

_GROQ = re.compile(r'^GROQ_(API_)?KEY\d*$')


def groq_key_names(env=None):
    """Nomi di variabile Groq presenti in `env` (default os.environ), in ordine stabile."""
    env = os.environ if env is None else env
    return sorted((n for n in env if _GROQ.match(n)), key=lambda n: (n.replace('_API', ''), n))


def groq_keys(explicit='', env=None):
    """Valori delle chiavi Groq senza doppioni. Lista vuota = nessuna chiave: chi chiama prosegue senza LLM."""
    env = os.environ if env is None else env
    keys = [explicit] if explicit else []
    for n in groq_key_names(env):
        v = env.get(n, '')
        if v and v not in keys:
            keys.append(v)
    return keys
