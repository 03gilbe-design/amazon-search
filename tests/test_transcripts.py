from amazon_search.video import transcripts
from amazon_search import keys


def test_transcripts_selfcheck():
    transcripts.demo()


def test_groq_keys_unified_and_deduped():
    env = {'GROQ_KEY': 'a', 'GROQ_API_KEY': 'a', 'GROQ_KEY2': 'b', 'GROQ_API_KEY7': 'c', 'OTHER': 'z'}
    assert keys.groq_keys(env=env) == ['a', 'b', 'c']
    assert keys.groq_keys(env={}) == []          # nessuna chiave: lista vuota, mai errore
    assert keys.groq_keys('x', env=env)[0] == 'x'


def test_rolling_autocaptions_not_repeated():
    t = 'WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nwe are no strangers\n\n00:00:03.000 --> 00:00:05.000\nwe are no strangers\nto love you know\n\n00:00:05.000 --> 00:00:07.000\nto love you know\nthe rules\n'
    assert [s['text'] for s in transcripts.parse_subtitles(t)] == ['we are no strangers', 'to love you know', 'the rules']
