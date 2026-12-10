from amazon_search import transcripts, keys


def test_transcripts_selfcheck():
    transcripts.demo()


def test_groq_keys_unified_and_deduped():
    env = {'GROQ_KEY': 'a', 'GROQ_API_KEY': 'a', 'GROQ_KEY2': 'b', 'GROQ_API_KEY7': 'c', 'OTHER': 'z'}
    assert keys.groq_keys(env=env) == ['a', 'b', 'c']
    assert keys.groq_keys(env={}) == []          # nessuna chiave: lista vuota, mai errore
    assert keys.groq_keys('x', env=env)[0] == 'x'
