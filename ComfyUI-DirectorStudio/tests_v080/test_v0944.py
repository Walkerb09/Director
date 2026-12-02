"""V0.9.44 ✂ film shots join by a CUT (the default), 🔗 carry straight on, or ⏩ skip time."""
import json, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import studio_film_v0936 as fm
import studio_rewrite_v0913 as rw
import studio_thinking_v0939 as th
import studio_check_v0915 as ck

def outline(*joins):
    shots = [{'seconds': 5, 'framing': f, 'people': ['Maya', 'Grandpa'], 'place': 'Hallway', 'beat': 'Maya talks with Grandpa about the letter.', 'lines': []}
             for f in ('wide', 'close_up', 'medium', 'over_shoulder')[:len(joins) + 1]]
    for s, j in zip(shots[1:], joins): s.update(j)
    return json.dumps({'title': 'T', 'shots': shots})

class Joins(unittest.TestCase):
    def test_the_planner_is_told_how_shots_join_and_to_cut_like_an_editor(self):
        r = fm.outline_request('Maya tells Grandpa she got in.', 30, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}], places=[{'name': 'Hallway'}])
        sysp = r['system'] if 'system' in r else r['outline']['system']
        for k in ('"join"', '"cut" (the usual)', 'never spends time walking anyone into position', 'Cut on action',
                  'change the framing at every cut', '"skip": time has passed', 'never on-screen text', '"carry"'):
            self.assertIn(k, sysp)
        self.assertIn('Joins:', th.OUTLINE_CHECK); self.assertNotIn('Hand-offs', th.OUTLINE_CHECK)

    def test_joins_are_read_from_the_plan(self):
        o = fm.check_outline(outline({}, {'join': 'carry'}, {'join': 'skip', 'later': '15 minutes later'}),
                             names=['Maya', 'Grandpa'], places=['Hallway'], total=20)
        s = o['shots']
        self.assertNotIn('join', s[0], 'the first shot has nothing to join')
        self.assertEqual([x.get('join') for x in s[1:]], ['cut', 'carry', 'skip'], 'no join said = a cut')
        self.assertEqual(s[3]['later'], '15 minutes later'); self.assertEqual(s[1]['later'], '')
        self.assertEqual(fm.join_of('skip', ''), ('skip', 'a while later')); self.assertEqual(fm.join_of('weird'), ('cut', ''))
        self.assertEqual(fm.join_of('continue', 'x'), ('carry', ''))

    def test_the_shot_writer_writes_a_cut_a_carry_and_a_skip_differently(self):
        o = fm.check_outline(outline({'join': 'cut'}, {'join': 'carry'}, {'join': 'skip', 'later': 'that evening'}),
                             names=['Maya', 'Grandpa'], places=['Hallway'], total=20)
        rs = fm.shot_requests(o, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}])
        self.assertIn('CUTS straight to its action', rs[1]['user']); self.assertIn(rw.POSITIONS_RELATIVE_RULE, rs[1]['system'])
        self.assertIn('NOT known', rs[2]['user']); self.assertIn(rw.POSITIONS_UNKNOWN_RULE, rs[2]['system'])
        self.assertIn('TIME HAS PASSED since the shot before (that evening)', rs[3]['user']); self.assertIn(rw.POSITIONS_RULE, rs[3]['system'])
        self.assertIn('never left or right of the frame', rw.POSITIONS_RELATIVE_RULE)

    def test_a_skip_starts_a_new_scene_for_who_is_in_the_room(self):
        shots = [{'framing': 'wide', 'people': ['Maya', 'Grandpa'], 'place': 'H', 'beat': 'They talk.'},
                 {'framing': 'medium', 'people': ['Maya'], 'place': 'H', 'beat': 'Maya reads alone.', 'join': 'skip'},
                 {'framing': 'medium', 'people': ['Maya'], 'place': 'H', 'beat': 'Maya smiles.', 'join': 'cut'}]
        fm.stay_in_scene(shots, ['Maya', 'Grandpa'])
        self.assertEqual(shots[1]['people'], ['Maya'], 'after time has passed, Grandpa is not assumed to be there')
        self.assertEqual(shots[2]['people'], ['Maya'])

    def test_edited_films_and_rewrites_keep_the_join(self):
        f = {'shots': [{'direction': 'Maya waves at Grandpa.', 'seconds': 5, 'framing': 'wide'},
                       {'direction': 'Maya hugs Grandpa.', 'seconds': 5, 'framing': 'close_up', 'join': 'skip', 'later': 'an hour later'},
                       {'direction': 'Grandpa laughs.', 'seconds': 5, 'framing': 'medium'}]}
        c = fm.clean_edited(f)
        self.assertNotIn('join', c[0]); self.assertEqual((c[1]['join'], c[1]['later']), ('skip', 'an hour later')); self.assertEqual(c[2]['join'], 'cut')
        nums, reqs = fm.rewrite_requests(f, [2, 3], cast=[{'name': 'Maya'}, {'name': 'Grandpa'}])
        self.assertIn('TIME HAS PASSED since the shot before (an hour later)', reqs[0]['user']); self.assertIn('CUTS straight', reqs[1]['user'])

    def test_the_film_check_asks_the_right_question_for_each_join(self):
        self.assertIn('carries straight on', ck.film_points(['Maya'], has_before=True)[-1])
        self.assertIn('same side of the screen', ck.film_points(['Maya'], has_before=True, join='cut')[-1])
        self.assertIn('same place as the PREVIOUS SHOT', ck.film_points(['Maya'], has_before=True, join='skip')[-1])


import test_studio_v090 as v90  # noqa: E402

class JoinsInTheStudio(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_a_cut_keeps_only_the_sides_a_skip_nothing_and_neither_waits_for_the_continuity_pass(self):
        f = v90.MakeAFilm.film(self)
        f['shots'][1]['join'] = 'cut'; f['shots'][2]['join'] = 'skip'; f['shots'][2]['later'] = '15 minutes later'
        r = self.s.plan_film(f, count=3); self.assertIsNone(r['stopped'])
        st = self.s.state(); P = lambda x: self.s.plan_record(st, x['shot'], x['take'])
        p1, p2, p3 = (P(x) for x in r['plans'])
        self.assertNotIn('film_join', p1); self.assertEqual(p2['film_join'], 'cut'); self.assertEqual((p3['film_join'], p3['film_later']), ('skip', '15 minutes later'))
        self.assertIn('cuts straight to its own action', p2['scene_context']); self.assertIn('Then time passes (15 minutes later)', p3['scene_context'])
        for p in (p2, p3): self.assertIsNone(self.s._film_continuity_need(st, p['shot'], p['take']), 'no rewrite back to where the shot before ends')
        names = {c['id']: c['name'] for c in st['characters'].values()}
        cut = {'left_to_right': ['Maya', 'Grandpa'], 'framing': 'medium', 'heading': 'left', 'moving': 0.5, 'people': 2}
        orig = self.s._same_scene; self.s._same_scene = lambda *a: True
        story = self.s.story
        try:
            self.s.story = lambda st_, before=None: [{'text': 'x', 'cast': [], 'at_cut': cut, 'end_people': 2}]
            ids = list(names)
            c_cut = self.s.continuity_text(st, p2['shot'], ids, join='cut')
            c_skip = self.s.continuity_text(st, p3['shot'], ids, join='skip')
            c_carry = self.s.continuity_text(st, p2['shot'], ids)
        finally: self.s._same_scene = orig; self.s.story = story
        self.assertIn('Maya on the left and Grandpa on the right', c_cut); self.assertNotIn('still moving', c_cut)
        self.assertNotIn('left', c_skip); self.assertIn('still moving', c_carry)


if __name__ == '__main__':
    unittest.main()
