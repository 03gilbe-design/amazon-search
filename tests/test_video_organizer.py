import hashlib, sys, os, unittest
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from amazon_search import video_organizer as vo

def fake(texts, kind='passage', cache=None):  # embedding deterministico a sacco di parole: nessun modello
    E = np.zeros((len(texts), 64), np.float32)
    for r, t in enumerate(texts):
        for w in t.lower().replace('.', ' ').split(): E[r, int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
    return E / (np.linalg.norm(E, axis=1, keepdims=True) + 1e-9)

def corpus():
    m, k = {}, 0
    for brand, code in (('Acme', 'X100'), ('Zeta', 'Q7B'), ('Omni', 'K55')):
        for kind in ('review night test footage', 'how to install firmware update', 'unboxing video'):
            for j in range(7): m[f'v{k:03d}'] = {'title': f'{brand} {code} {kind} {j}'}; k += 1
    for j in range(9): m[f'v{k:03d}'] = {'title': f'Garden tomatoes recipe number {j}'}; k += 1
    return m

PROF = {'intent': 'review test footage', 'queries': {'en': ['review night test']}, 'topics': {'test': {'pattern': 'review|test|footage', 'relevance': 'candidate'}, 'howto': {'pattern': 'install|firmware', 'relevance': 'background'}, 'fuori': {'pattern': 'tomatoes|recipe', 'relevance': 'off_topic'}}}

class T(unittest.TestCase):
    def test_products_discovered_and_masked(self):
        titles = [m['title'] for m in corpus().values()]; codes, brands = vo.discover_products(titles, min_df=3, max_df=.5)  # corpus minuscolo: soglia di frequenza alzata
        self.assertTrue({'x100', 'q7b', 'k55'} <= codes); self.assertTrue({'acme', 'zeta', 'omni'} <= brands)
        self.assertNotIn('review', brands); self.assertEqual(vo.product_key('Acme X100 review', codes, brands), 'acme x100'); self.assertNotIn('X100', vo.mask_products('Acme X100 review', codes, brands))

    def test_rrf_ignores_nan_and_scale(self):
        a = np.array([1., 2., 3.]); self.assertTrue(np.allclose(vo.rrf(a), vo.rrf(a * 1000)))  # invariante di scala
        r = vo.rrf(a, np.array([np.nan, 1., 5.])); self.assertEqual(int(np.argmax(r)), 2); self.assertGreater(r[0], 0)  # NaN non azzera il primo elemento

    def test_mmr_prefers_diverse(self):
        E = np.array([[1, 0], [1, .01], [0, 1.]], np.float32); E /= np.linalg.norm(E, axis=1, keepdims=True)
        self.assertEqual(vo.mmr(E, np.array([1., .99, .8]), 2, lam=.5), [0, 2])  # il quasi-duplicato viene saltato

    def test_organize_end_to_end_with_abstention_and_noise(self):
        r = vo.organize(corpus(), PROF, budget=12, min_group=5, embedder=fake); rep = r['report']
        self.assertEqual(rep['videos'], 72); self.assertEqual(rep['chiamate_esterne'], 0); self.assertGreater(rep['gruppi'], 1)
        top = [x['title'] for x in r['rows'][:10]]; self.assertTrue(all('tomatoes' not in t for t in top))  # off_topic in coda
        self.assertTrue(any(x['abstain_topic'] for x in r['rows'] if 'unboxing' in x['title']))  # nessun tema debole: astensione
        self.assertEqual(len({s[0] for s in r['selection']}), len(r['selection']))  # niente duplicati nella selezione

    def test_no_profile_discovers_groups_without_ranking(self):
        r = vo.organize(corpus(), None, min_group=5, embedder=fake); self.assertGreater(r['report']['gruppi'], 1); self.assertEqual(r['selection'], [])

if __name__ == '__main__': unittest.main()
