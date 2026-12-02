"""V0.9.93 🎥 staging from current practice, and 🔎 optional live research.
- Built in (from MiniMax's H3 prompt guides and current blocking / screen-direction practice): screen direction kept across
  cuts, eyelines that meet, body facing and eye direction as separate facts, landmarks, entering from a named edge, the hand
  that holds a thing, the camera's counter-move for a walking person, a camera move instead of a cut for a small change; the
  continuity supervisor checks sides and eyelines.
- 🔎 Research staging on the web (Make a film): only GENERIC craft queries leave the machine (never the brief, names or
  photos), the key comes only from the environment and goes only to its own host, results reach Qwen as notes."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import studio_research_v0993 as rs
import studio_film_v0936 as fm
import studio_rewrite_v0913 as rw

FAKE = [{'title': 'Blocking a two-person scene', 'url': 'https://example.org/a', 'text': 'Keep each actor on the same side of the frame across cuts.'},
        {'title': 'Eyelines', 'url': 'https://example.org/b', 'text': 'The person on the left looks screen-right.'}]


class Rules(unittest.TestCase):
    def test_built_in(self):
        self.assertIn('SCREEN DIRECTION', fm.OUTLINE_RULES); self.assertIn('on which side of the frame', fm.OUTLINE_RULES)
        self.assertIn('STAGING', rw.RULES); self.assertIn('where the EYES look', rw.RULES); self.assertIn('Name the', rw.RULES)
        self.assertIn('counter-move', rw.CAMERA_FREE)
        self.assertIn('eyelines no longer meet', fm.SUPERVISE_SYS)
        r = fm.outline_request('Maya tells Grandpa she got into college; he is speechless.', 20, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}], places=[])
        self.assertIn('SCREEN DIRECTION', r['system'])


class Private(unittest.TestCase):
    BRIEF = 'Maya tells Grandpa Walter she got into Stanford, then they argue about money at the kitchen table.'

    def test_queries_are_generic(self):
        qs = rs.queries_for(self.BRIEF, 2, 'close_up')
        self.assertEqual(len(qs), 2); self.assertIn('two-person argument scene', qs[0]); self.assertIn('close-up', qs[1])
        for q in qs:
            for w in ('Maya', 'Grandpa', 'Walter', 'Stanford', 'money', 'kitchen'): self.assertNotIn(w.lower(), q.lower())

    def test_no_key_no_search(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(rs.available()); self.assertEqual(rs.search('x'), [])
            self.assertEqual(rs.notes_for(self.BRIEF)['text'], '')

    def test_key_goes_only_to_its_own_host(self):
        seen = []
        class R:
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return self.body
        def fake(req, timeout=None):
            seen.append(req); host = req.full_url.split('/')[2]
            if host == rs.BRAVE_HOST: return R(json.dumps({'web': {'results': [{'title': 't', 'url': 'https://e/1', 'description': '<b>keep</b> sides'}]}}).encode())
            return R(json.dumps({'results': [{'title': 't', 'url': 'https://e/2', 'content': 'eyelines'}]}).encode())
        with mock.patch.dict(os.environ, {'BRAVE_API_KEY': 'K1'}, clear=True), mock.patch('urllib.request.urlopen', fake):
            out = rs.search('blocking')
        self.assertEqual(out[0]['text'], 'keep sides')
        self.assertEqual(seen[-1].full_url.split('/')[2], rs.BRAVE_HOST); self.assertEqual(seen[-1].get_header('X-subscription-token'), 'K1')
        with mock.patch.dict(os.environ, {'TAVILY_API_KEY': 'K2'}, clear=True), mock.patch('urllib.request.urlopen', fake):
            out = rs.search('blocking')
        self.assertEqual(seen[-1].full_url.split('/')[2], rs.TAVILY_HOST); self.assertEqual(seen[-1].get_header('Authorization'), 'Bearer K2')
        self.assertNotIn('K2', seen[-1].data.decode())

    def test_a_failing_search_is_no_notes(self):
        def boom(q, key): raise OSError('down')
        self.assertEqual(rs.notes_for(self.BRIEF, _fetch=boom)['text'], '')

    def test_notes_and_cache(self):
        calls = []
        def f(q, key): calls.append(q); return FAKE
        with tempfile.TemporaryDirectory() as d:
            n = rs.notes_for(self.BRIEF, 2, None, d, _fetch=f)
            self.assertTrue(n['text'].startswith(rs.NOTES_HEAD)); self.assertIn('same side of the frame', n['text'])
            self.assertEqual([x['url'] for x in n['sources']], ['https://example.org/a', 'https://example.org/b'])     # no duplicates
            rs.notes_for(self.BRIEF, 2, None, d, _fetch=f)
            self.assertEqual(len(calls), 2, 'cached: the second time searches nothing')
        big = [{'title': str(i), 'url': f'https://e/{i}', 'text': 'x' * 390} for i in range(20)]
        self.assertLessEqual(len(rs.notes_for(self.BRIEF, _fetch=lambda q, k: big)['text']), rs.MAX_CHARS + len(rs.NOTES_HEAD) + 2)


class InTheFilm(unittest.TestCase):
    def test_notes_reach_the_outline_and_every_shot(self):
        notes = rs.NOTES_HEAD + '\n- Keep each actor on the same side.'
        r = fm.outline_request('Maya tells Grandpa she got into college; he is speechless.', 20, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}], places=[], research=notes)
        self.assertIn('same side', r['user']); self.assertNotIn('same side', r['system'])          # notes, never rules
        req = fm.with_research({'user': 'U'}, notes); self.assertTrue(req['user'].endswith('Keep each actor on the same side.'))
        self.assertEqual(fm.with_research({'user': 'U'}, ''), {'user': 'U'})
        self.assertIn("film.with_research(r, req['research'])", (ROOT / 'studio_film_worker_v0936.py').read_text())
        self.assertIn("@routes.get('/director/api/research/status')", (ROOT / 'studio_routes_v080.py').read_text())
        self.assertIn('id="filmResearch"', (ROOT / 'web' / 'index.html').read_text())


import test_studio_v090 as v90


class InTheStudio(v90.Base):
    def test_film_request_and_film_keep_it(self):
        found = {'text': rs.NOTES_HEAD + '\n- Keep each actor on the same side.', 'sources': [{'title': 'A', 'url': 'https://example.org/a'}]}
        req = self.s.film_request('Maya tells Grandpa she got into college; he is speechless, then proud.', 20, research=found)
        self.assertIn('same side', req['outline']['user']); self.assertEqual(req['research_sources'], found['sources'])
        plain = self.s.film_request('Maya tells Grandpa she got into college; he is speechless, then proud.', 20)
        self.assertNotIn('research', plain); self.assertNotIn('STAGING RESEARCH', plain['outline']['user'])
        res = {'outline_reply': json.dumps(v90.MakeAFilm.OUTLINE), 'model_id': 'Qwen/Qwen3-VL-8B-Instruct',
               'shot_replies': [json.dumps({'direction': 'Maya rushes in from the left waving an envelope. By the end she stops beside him, grinning.'}),
                                json.dumps({'direction': v90.MakeAFilm.SHOT2}),
                                json.dumps({'direction': "Grandpa's jaw drops. By the end he laughs, shaking his head."})]}
        f = self.s.film_from_reply(req, res)
        self.assertEqual(f['research_sources'], found['sources'])
        g = self.s.film_rewrite_request(f, [2])
        self.assertIn('same side', g['shots_only'][0]['user'])


if __name__ == '__main__':
    unittest.main()
