"""V0.9.48: positions tied to the room (on what, no standing photo for someone not standing, clashes with the shot's text),
and the ⏱ lead-in for shots that open on a picture (H3, Qwen, the movie's cut and the 🔍 checks all know it)."""
import json, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import studio_positions_v0945 as pm
import studio_film_v0936 as fm
import studio_check_v0915 as ck

class Words(unittest.TestCase):
    def test_what_they_sit_or_lean_on(self):
        p = pm.clean({'start': [{'who': 'Maya', 'x': 0.2, 'y': 0.7, 'posture': 'sitting', 'on': 'the bed'},
                                {'who': 'Max', 'x': 0.8, 'y': 0.5, 'posture': 'leaning', 'on': '"the door"'}]}, ['Maya', 'Max'])
        a, _ = pm.for_h3(p)
        self.assertIn('Maya sits on the bed, on the left of the frame', a); self.assertIn('Max leans against the door, on the right', a)
        p2 = pm.clean({'start': [{'who': 'Maya', 'posture': 'standing', 'on': 'at the window'}]}, ['Maya'])
        self.assertIn('Maya stands at the window, in the center', pm.for_h3(p2)[0])
    def test_the_shots_own_text_clashing_with_your_positions_is_found(self):
        p = pm.clean({'start': [{'who': 'Maya', 'x': 0.2, 'posture': 'sitting'}, {'who': 'Max', 'x': 0.8, 'posture': 'standing'}]}, ['Maya', 'Max'])
        w = pm.clashes('Maya stands by the window. Max walks in on the left and waves. Then Maya sits down.', p)
        self.assertEqual(len(w), 2); self.assertIn('Maya standing at the start', w[0]); self.assertIn('puts Max on the left', w[1])
        self.assertEqual(pm.clashes('Maya sits on the bed. Max leans on the right wall.', p), [])

class LeadInForQwen(unittest.TestCase):
    def test_the_writer_and_the_planner_know_about_the_lead_in(self):
        o = {'title': 'T', 'shots': [{'beat': 'Maya waves.', 'people': ['Maya'], 'place': '', 'framing': 'wide', 'seconds_planned': 5, 'lines': []}]}
        r = fm.shot_requests(o, cast=[{'name': 'Maya'}], opens_on={0: ['START PICTURE (an ORIGINAL photo)', '/x.jpg']}, lead_in=2)
        self.assertIn('LEAD-IN: this shot gets 2 extra seconds', r[0]['user'])
        self.assertNotIn('LEAD-IN', fm.shot_requests(o, cast=[{'name': 'Maya'}], lead_in=2)[0]['user'], 'only a shot that opens on a picture')
        req = fm.outline_request('Maya waves at the camera.', 20, cast=[{'name': 'Maya'}], places=[], opening=True, lead_in=1.5)
        self.assertIn('1.5 extra seconds at its start', req['user'])
        self.assertEqual(fm.lead_of({}), 1.5); self.assertEqual(fm.lead_of({'lead_in': 0}), 0); self.assertEqual(fm.lead_of({'lead_in': 7}), 1.5)
    def test_the_check_leaves_the_lead_in_out(self):
        import cv2, numpy as np, tempfile
        d = Path(tempfile.mkdtemp()); f = d / 'v.mp4'
        w = cv2.VideoWriter(str(f), cv2.VideoWriter_fourcc(*'mp4v'), 24, (64, 64))
        for i in range(120): w.write(np.full((64, 64, 3), i, np.uint8))
        w.release()
        t0 = [t for t, _ in ck.frames_of(f, d, n=6)]; t1 = [t for t, _ in ck.frames_of(f, d, n=6, start=2.0)]
        self.assertLess(t0[0], 1.0); self.assertGreaterEqual(t1[0], 2.0)


import test_studio_v090 as v90  # noqa: E402

class InTheStudio(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_someone_set_sitting_gets_no_standing_full_body_photo(self):
        p = self.s.plan('Grandpa reads a letter', people=['Grandpa'], positions={'start': [{'who': 'Grandpa', 'posture': 'sitting', 'on': 'the bench'}]})
        st = self.s.state(); kinds = [st['refs'][r]['kind'] for r in p['refs'] if st['refs'][r]['owner'] == self.ids['Grandpa']]
        self.assertNotIn('full', kinds); self.assertIn('face', kinds)
        self.assertTrue(any('no full-body photo this time' in w for w in p['ref_choice']))
        self.assertIn('sits on the bench', p['prompt'])
        q = self.s.plan('Grandpa stands up', people=['Grandpa'], mode='next', positions={'start': [{'who': 'Grandpa', 'posture': 'standing'}]})
        self.assertIn('full', [self.s.state()['refs'][r]['kind'] for r in q['refs'] if self.s.state()['refs'][r]['owner'] == self.ids['Grandpa']])
    def test_clash_warnings_reach_the_plan_card(self):
        p = self.s.plan('Grandpa stands by the lockers', people=['Grandpa'], positions={'start': [{'who': 'Grandpa', 'posture': 'sitting'}]})
        self.assertTrue(p['positions_warnings']); self.assertIn('Grandpa standing at the start', p['positions_warnings'][0])

    def test_a_shot_that_opens_on_a_picture_gets_its_lead_in_everywhere(self):
        f = v90.MakeAFilm.film(self); sf = self.s.start_frames()[0]['id']
        f['shots'][0]['start_frame'] = sf; f['lead_in'] = 2
        r = self.s.plan_film(f, count=2); self.assertIsNone(r['stopped'])
        st = self.s.state(); p1, p2 = (self.s.plan_record(st, x['shot'], x['take']) for x in r['plans'])
        self.assertEqual(p1['spec']['lead_in'], 2.0); self.assertNotIn('lead_in', p2['spec'], 'only a shot that opens on a picture')
        self.assertIn('In the first 2 seconds everyone moves calmly and directly', p1['prompt'])
        want = p1['spec']['duration']; self.assertGreaterEqual(p1['frames'], int((want + 2) * 24), 'generated longer: the lead-in is on top')
        self.assertTrue(any('⏱ the first 2 s' in w for w in p1['ref_choice']))
        rt = self.s.plan('again', mode='retake', target_shot=p1['shot'])
        self.assertEqual(rt['spec'].get('lead_in'), 2.0, 'a new take keeps it')

    def test_the_movie_cuts_in_after_the_lead_in(self):
        from studio_fixture import deliver_take
        sf = self.s.start_frames()[0]['id']
        p = self.s.plan('Maya waves', people=['Maya'], start_frame=sf, _extra={'lead_in': 2})
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        clip = next(c for c in self.s.timeline() if c['shot'] == p['shot'])
        self.assertGreaterEqual(clip['in'], 48); self.assertIn('lead-in', clip['why'])


class BodyOnlyPhoto(v90.Base):
    """A photo of someone's body without the face: H3 takes the body from it and the face from their face photos."""
    def test_body_from_one_photo_face_from_another(self):
        ROOT = HERE.parent
        # 🦵 V0.9.85+: a picture of the legs only needs no question: it is the lower body (before, it was asked about)
        auto = self.s.add_media(self.ids['Maya'], ROOT / 'originals' / 'hallway_original_presenter_lowerbody_identity.png', attest_original=True)
        self.assertTrue(auto and all(self.s.state()['refs'][r]['kind'] == 'lower' for r in auto))
        for r in auto: self.s.remove_ref(r)
        ids = self.s.add_media(self.ids['Maya'], ROOT / 'originals' / 'hallway_original_presenter_lowerbody_identity.png', attest_original=True, kind='full')
        st = self.s.state(); self.assertTrue(ids and all(st['refs'][r].get('no_face') for r in ids))
        self.assertTrue(any('Body-only photo added for Maya' in w and 'face from' in w for w in self.s.last_warnings))
        for fmt in ('official', 'classic'):
            self.s.setting(prompt_format=fmt)
            p = self.s.plan('Maya walks towards the camera', people=['Maya'], mode='next')
            body = [r for r in p['refs'] if self.s.state()['refs'][r].get('no_face')]
            self.assertTrue(body, 'the body-only photo is the body'); self.assertIn('without the face', p['prompt'])
            self.assertTrue(any(self.s.state()['refs'][r]['kind'] == 'face' and not self.s.state()['refs'][r].get('no_face') for r in p['refs']), 'the face comes from a face photo')


class EveryShotOnThePicture(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_every_shot_opens_on_the_picture_with_its_lead_in(self):
        sf = self.s.start_frames()[0]['id']
        with self.assertRaisesRegex(v90.sv.StudioError, 'FILM_PIN_ALL_NEEDS_AN_OPENING_PICTURE'):
            self.s.film_request('Maya tells Grandpa she got into college.', 20, pin_all=True)
        req = self.s.film_request('Maya tells Grandpa she got into college.', 20, opens_on=sf, pin_all=True)
        self.assertTrue(req['pin_all']); self.assertEqual(req['lead_in'], 1.5)
        f = self.s.film_from_reply(req, {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'Qwen/Qwen3-VL-8B-Instruct',
                                         'shot_replies': [json.dumps({'direction': self.SHOT2})] * 3})
        self.assertEqual({x['start_frame'] for x in f['shots']}, {sf}); self.assertTrue(f['pin_all'])
        r = self.s.plan_film(f, count=3); self.assertIsNone(r['stopped'], r['stopped'])
        st = self.s.state()
        for x in r['plans']:
            p = self.s.plan_record(st, x['shot'], x['take'])
            self.assertEqual(p['start_frame'], sf); self.assertEqual(p['spec']['lead_in'], 1.5)
    def test_a_carry_on_shot_leads_in_to_where_the_shot_before_ended(self):
        sf = self.s.start_frames()[0]['id']; st = self.s.state(); ids = list(st['characters'])
        cut = {'left_to_right': ['Maya', 'Grandpa'], 'framing': 'medium', 'people': 2}
        orig, story = self.s._same_scene, self.s.story
        self.s._same_scene = lambda *a: True
        self.s.story = lambda st_, before=None: [{'text': 'x', 'cast': [], 'at_cut': cut, 'end_people': 2}]
        try:
            carry = self.s.continuity_text(st, 2, ids, opens_on=True, join='carry', lead=1.5)
            cutj = self.s.continuity_text(st, 2, ids, opens_on=True, join='cut', lead=1.5)
        finally: self.s._same_scene, self.s.story = orig, story
        self.assertIn('By the end of the first 1.5 seconds everyone is where the previous shot ended: Maya on the left and Grandpa on the right', carry)
        self.assertNotIn('previous shot ended', cutj)


class HiddenFace(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2
    def test_a_hidden_face_gets_no_face_photo_and_h3_is_told(self):
        for fmt in ('official', 'classic'):
            self.s.setting(prompt_format=fmt)
            p = self.s.plan('Maya and Grandpa walk down the hall', people=['Maya', 'Grandpa'], hide_faces=['Grandpa'], mode='next')
            st = self.s.state(); g = [st['refs'][r] for r in p['refs'] if st['refs'][r]['owner'] == self.ids['Grandpa']]
            self.assertNotIn('face', [r['kind'] for r in g]); self.assertIn('face', [st['refs'][r]['kind'] for r in p['refs'] if st['refs'][r]['owner'] == self.ids['Maya']])
            self.assertIn('seen only from behind, turned away from the camera, or with the head out of the frame', p['prompt'])
            self.assertTrue(any('add one (a photo of the body without the face)' in w for w in p['ref_choice']))
        r = self.s.plan('again', mode='retake'); self.assertEqual(r['spec'].get('hide_faces'), ['Grandpa'], 'a new take keeps it')
        ids = self.s.add_media(self.ids['Grandpa'], HERE.parent / 'originals' / 'hallway_original_presenter_lowerbody_identity.png', attest_original=True, kind='full')
        q = self.s.plan('Grandpa walks away', people=['Grandpa'], hide_faces=['Grandpa'], mode='next')
        self.assertTrue(set(ids) & set(q['refs']), 'the body-only photo is the body'); self.assertTrue(any('body-only photo' in w for w in q['ref_choice']))

    def test_a_pinned_picture_that_shows_the_hidden_face_is_flagged(self):
        sf = next(x['id'] for x in self.s.start_frames() if x['owner'] == self.ids['Grandpa'] and x['kind'] == 'face')
        p = self.s.plan('Grandpa looks out of the window', people=['Grandpa'], hide_faces=['Grandpa'], start_frame=sf)
        self.assertTrue(any("Grandpa's face is visible in the picture this shot opens on" in w for w in p['ref_choice']), p['ref_choice'])
        loc = next(x['id'] for x in self.s.start_frames() if x['kind'] == 'location')
        q = self.s.plan('Grandpa walks in', people=['Grandpa'], hide_faces=['Grandpa'], start_frame=loc, mode='next')
        self.assertFalse(any('face is visible in the picture' in w for w in q['ref_choice']))

    def test_the_film_hides_then_reveals(self):
        import studio_film_v0936 as fm
        o = json.loads(json.dumps(self.OUTLINE))
        o['shots'][0]['people'] = ['Maya', 'Grandpa']; o['shots'][0]['hide_face'] = ['Grandpa']; o['shots'][1]['people'] = ['Maya', 'Grandpa']
        chk = fm.check_outline(json.dumps(o), names=['Maya', 'Grandpa'], places=['Hallway'], total=20)
        self.assertEqual(chk['shots'][0]['hide_face'], ['Grandpa'])
        rs = fm.shot_requests(chk, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}])
        self.assertIn("Grandpa's FACE is never shown in this shot", rs[0]['user']); self.assertIn('THE REVEAL', rs[1]['user'])
        self.assertNotIn('THE REVEAL', rs[2]['user'])
        req = self.s.film_request('Maya tells Grandpa she got into college.', 20)
        f = self.s.film_from_reply(req, {'outline_reply': json.dumps(o), 'model_id': 'm', 'shot_replies': [json.dumps({'direction': self.SHOT2})] * 3})
        r = self.s.plan_film(f, count=2); st = self.s.state()
        p1, p2 = (self.s.plan_record(st, x['shot'], x['take']) for x in r['plans'])
        self.assertEqual(p1['spec']['hide_faces'], ['Grandpa']); self.assertEqual(p2['spec'].get('reveal'), ['Grandpa'])
        self.assertIn("first time", p2['prompt'])
        import studio_check_v0915 as ck
        self.assertIn('Grandpa is seen only from behind or without the face', ' '.join(ck.film_points(['Maya', 'Grandpa'], hidden=['Grandpa'])))


class InTheStudioOfficial(InTheStudio):
    def setUp(self):
        super().setUp(); self.s.setting(prompt_format='official')


if __name__ == '__main__':
    unittest.main()
