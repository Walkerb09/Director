"""V0.9.79 ✎ editing a shot of a film keeps what the film gave it: the take stays that shot of its film (join, built frame,
continuity rewrite, film check, and the film's own Plan keeps your take), and Edit brings the shot's own settings back
to the page (movement and motion clip, background, end picture, hidden faces)."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90

FILM = {'film': 'f1', 'film_shot': 2, 'film_title': 'T', 'written_by': 'qwen_film', 'film_sig': 'abc', 'film_direction': 'Maya walks to Grandpa.',
        'film_framing': 'medium', 'film_angle': 'eye', 'film_lock': True, 'film_join': 'cut', 'scene_context': 'Just before: they met.'}


class EditAFilmShot(v90.Base):
    def film_shot(self, **kw):
        st = self.s.state(); loc = next(iter(st['locations']))
        return self.s.plan('Medium two-shot. Maya walks to Grandpa and they talk.', mode='next', people=['Maya', 'Grandpa'], background=loc,
                           duration=3.5, pose='none', hide_faces=['Grandpa'], _extra=dict(FILM), **kw), loc

    def test_an_edit_stays_part_of_its_film(self):
        p, loc = self.film_shot()
        src = next(x for x in self.s.pose_sources() if x['kind'] == 'original')
        q = self.s.plan(p['text'], mode='retake', target_shot=p['shot'], people=['Maya', 'Grandpa'], pose={'source': 'clip:' + src['id']},
                        positions={'start': [{'who': 'Maya', 'x': .3, 'y': .8, 'posture': 'standing', 'facing': 'camera'}], 'end': []})
        for k in ('film', 'film_shot', 'film_sig', 'film_angle', 'film_lock', 'film_join', 'scene_context', 'written_by'):
            self.assertEqual(q.get(k), p.get(k), k)
        self.assertTrue(q['edited_by_you']); self.assertEqual(q['spec']['duration'], 3.5); self.assertEqual(q['spec']['hide_faces'], p['spec']['hide_faces'])
        r = self.s.plan(q['text'], mode='retake', target_shot=p['shot'], people=['Maya', 'Grandpa'])
        self.assertEqual(r['film'], 'f1'); self.assertEqual(r['motion_clip']['source'], src['id'])

    def test_a_shot_outside_a_film_gets_no_film_keys(self):
        p = self.s.plan('Maya waves', people=['Maya'])
        q = self.s.plan('Maya waves again', mode='retake', target_shot=p['shot'], people=['Maya'])
        self.assertNotIn('film', q); self.assertNotIn('edited_by_you', q)

    def test_edit_gets_the_settings_back(self):
        p, loc = self.film_shot()
        src = next(x for x in self.s.pose_sources() if x['kind'] == 'original')
        self.s.plan(p['text'], mode='retake', target_shot=p['shot'], people=['Maya', 'Grandpa'], pose={'source': 'clip,cover:' + src['id'], 'start': 0.5, 'who': 'Maya'})
        shot = next(x for x in self.s.summary()['shots'] if x['shot'] == p['shot'])
        last = shot['plans'][-1]
        self.assertEqual(last['background'], {'mode': 'place', 'location': loc})
        self.assertEqual(last['motion_clip']['source'], src['id']); self.assertEqual(last['motion_clip']['face'], 'cover')
        self.assertEqual(last['motion_clip']['start'], 0.5); self.assertEqual(last['motion_clip']['who'], 'Maya')
        self.assertEqual(last['hide_faces'], p['spec']['hide_faces'])
        self.assertIn('end_frame', last)


if __name__ == '__main__':
    unittest.main()


import json
import studio_coverage_v098 as cv
LONG = ('Maya walks slowly down the hallway toward Grandpa, glancing at the lockers as she passes, her hand trailing along the metal doors, '
        'she slows near the right wall where he waits with his hands in his pockets, Grandpa turns his head to her and smiles warmly, '
        'he rests a hand on her shoulder while she looks up at him a little nervous, she laughs softly and leans into him, '
        'they turn together toward the window at the end of the hall, the afternoon light falling across their faces as they stand side by side, '
        'Grandpa points at something outside and Maya follows his finger with her eyes, then she nods slowly')


class AScene(v90.Base):
    def test_qwen_answering_a_scene_with_one_shot_is_cut_at_its_beats(self):
        reply = json.dumps({'shots': [{'framing': 'medium', 'people': ['Maya', 'Grandpa'], 'direction': LONG}]})
        res = self.s.rewrite('Maya and Grandpa at the window', people=['Maya', 'Grandpa'], mode='scene', reply=reply)
        self.assertGreaterEqual(len(res['shots']), 2); self.assertLessEqual(len(res['shots']), 4)
        self.assertEqual(res['shots'][0]['framing'], 'wide')
        self.assertTrue(any('cut it at its beats' in w for w in res['warnings']))
        joined = ' '.join(s['direction'] for s in res['shots'])
        for w in ('lockers', 'window', 'nods slowly'): self.assertIn(w, joined)

    def test_qwen_is_asked_for_more_than_one_shot(self):
        req, _ = self.s.rewrite_request(LONG, people=['Maya', 'Grandpa'], mode='scene')
        self.assertIn('SCENE: this is more than one', req['user']); self.assertIn('Answer with 2 shots', req['user'])
        self.assertNotIn('SCENE: this is more', self.s.rewrite_request(LONG, people=['Maya'], mode='shot')[0]['user'])

    def test_plan_as_a_scene_from_one_long_sentence(self):
        r = self.s.cover(LONG, people=['Maya', 'Grandpa'])
        self.assertGreaterEqual(len(r['plans']), 2)
        self.assertTrue(all(p['action'] == 'PLANNED' for p in r['plans']))
        sizes = [len(s['text']) for s in r['shots']]
        self.assertLess(max(sizes), 2.5 * (sum(sizes) / len(sizes)), f'no shot carries all the rest: {sizes}')

    def test_plan_as_a_scene_when_it_is_too_long_for_one_shot(self):
        text = ' then '.join([LONG] * 6)
        self.assertGreater(len(text), 3500)
        r = self.s.cover(text, people=['Maya', 'Grandpa'])
        self.assertEqual(len(r['plans']), 4)
        self.assertTrue(all(p['action'] == 'PLANNED' for p in r['plans']))


class Balance(unittest.TestCase):
    def test_beats_are_shared_out(self):
        bs = [('action', f'beat {i} ' + 'x' * 50, None) for i in range(9)]
        out = cv.balance(bs)
        self.assertEqual(len(out), 4); self.assertLess(max(len(b[1]) for b in out), 3 * min(len(b[1]) for b in out))
        self.assertIn('beat 0', out[0][1]); self.assertIn('beat 8', out[-1][1])
