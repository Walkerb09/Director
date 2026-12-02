"""V0.8.2: numbered reference mapping, background choice, changing characters, multi-person media, and a
project built from scratch with different names/places (nothing hallway-specific)."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
import cv2, numpy as np
import studio_v080 as sv
import studio_media_v080 as m
import comfy_graph_v0739 as cg
import variants as V
from studio_fixture import new_studio, deliver_take, EV

ORIG = ROOT / 'originals'

class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpc = tempfile.TemporaryDirectory(); new_studio(cls.tmpc.name)
    @classmethod
    def tearDownClass(cls): cls.tmpc.cleanup()
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); t = Path(self.tmp.name)
        shutil.copytree(Path(self.tmpc.name), t, dirs_exist_ok=True)
        os.environ['DIRECTOR_SAVED_ROOT'] = str(t / 'qwen_queue')
        self.s = sv.Studio(t / 'proj', t / 'ComfyUI'); self.t = t
        self.ids = {c['name']: c['id'] for c in self.s.state()['characters'].values()}
        self.loc = next(iter(self.s.state()['locations']))
    def refs(self, p): st = self.s.state(); return [st['refs'][r] for r in p['refs']]
    def loadimage_order(self, p):
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        h3 = next(v for v in api.values() if v['class_type'] == 'MiniMaxH3ReferenceToVideo')['inputs']
        return [api[h3[f'ref_images.ref_image_{k}'][0]]['inputs']['image'] for k in range(len(p['refs']))]

class Numbering(Base):
    def test_prompt_says_which_numbered_image_is_whom_in_the_order_h3_gets_them(self):
        p = self.s.plan('Maya and Grandpa look at each other')
        refs = self.refs(p)
        self.assertEqual(self.loadimage_order(p), [r['input_name'] for r in refs])          # slot k = refs[k]
        owners = [r['owner'] for r in refs]
        for o in set(owners):                                                                # each person's refs are together
            idx = [i for i, x in enumerate(owners) if x == o]; self.assertEqual(idx, list(range(idx[0], idx[-1] + 1)))
        self.assertEqual(owners[0], self.loc)
        maya = [i + 1 for i, o in enumerate(owners) if o == self.ids['Maya']]
        self.assertIn('Reference images, in order: image 1 = the place (Hallway)', p['prompt'])
        rng = f'images {maya[0]}-{maya[-1]}' if len(maya) > 1 else f'image {maya[0]}'
        self.assertIn(f'{rng} = Maya', p['prompt']); self.assertIn(f'Maya (black NEW YORK 88 jersey), shown in reference {rng}', p['prompt'])
        self.assertIn('Reference videos: video 1 = Maya', p['prompt'])
    def test_numbering_can_be_turned_off(self):
        self.s.setting(ref_numbering=False); p = self.s.plan('Maya and Grandpa look at each other')
        self.assertNotIn('Reference images, in order', p['prompt']); self.assertIn('reference image(s)', p['prompt'])

class Background(Base):
    def test_background_from_the_peoples_own_photos(self):
        p = self.s.plan('Maya walks towards the camera', background='people')
        self.assertIsNone(p['location']); self.assertEqual(p['background'], {'mode': 'people', 'from': self.ids['Maya']})
        first = self.refs(p)[0]
        self.assertEqual((first['owner'], first['kind'], first.get('variant', 'raw')), (self.ids['Maya'], 'full', 'raw'))
        self.assertNotIn('Location:', p['prompt']); self.assertIn('Background: the real place seen behind Maya in her own reference photo (image 1)', p['prompt'])
        self.assertFalse(any(r['kind'] == 'location' for r in self.refs(p)))
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        q = self.s.plan('she smiles')                                                       # the choice carries over
        self.assertEqual(q['background']['mode'], 'people')
        r = self.s.plan('Maya waves in the Hallway', mode='next')                           # naming a place switches back
        self.assertEqual(r['background'], {'mode': 'place', 'location': self.loc})
    def test_background_from_photo_in_words(self):
        p = self.s.plan('Grandpa smiles, keep the background from his photo')
        self.assertEqual(p['background']['mode'], 'people'); self.assertEqual(p['background']['from'], self.ids['Grandpa'])
        self.assertNotIn('background from his photo', p['prompt'].split('Action:')[1])
    def test_change_background_to_another_place(self):
        sid = self.s.add_location('Studio', V.studio_location_image(self.t / 'studio.png'), attest_original=True)
        p = self.s.plan('Maya walks in', background=sid)
        self.assertEqual(p['location'], sid); self.assertIn('Location: Studio', p['prompt'])
        by = {(r['owner'], r['kind']): r.get('variant', 'raw') for r in self.refs(p)}
        self.assertEqual(by[(self.ids['Maya'], 'full')], 'clean', 'filmed elsewhere -> cut out onto the new background')
    def test_project_without_places_uses_peoples_background(self):
        tmp = Path(self.tmp.name) / 'np'; comfy = tmp / 'ComfyUI'; (comfy / 'input').mkdir(parents=True); (comfy / 'output').mkdir()
        s = sv.Studio.create(tmp / 'p', 'No Place', comfy_root=comfy, extra_settings={'prompt_format': 'classic'})
        g = s.add_character('Walt', pronoun='he')
        for k in ('face', 'full'): s.add_media(g, ORIG / f'grandpa_original_{k}.png', attest_original=True, kind=k)
        p = s.plan('Walt looks at the camera')
        self.assertEqual(p['background']['mode'], 'people'); self.assertIn('Background: the real place seen behind Walt', p['prompt'])

class ChangeCharacters(Base):
    def test_rename_and_new_nicknames(self):
        self.s.update_character(self.ids['Maya'], name='Ava', descriptors=['the dancer'], description='red hoodie')
        p = self.s.plan('the dancer spins')
        self.assertEqual(p['cast'], [self.ids['Maya']]); self.assertIn('Ava (red hoodie)', p['prompt']); self.assertNotIn('Maya', p['prompt'])
        self.s.undo(); self.assertEqual(self.s.state()['characters'][self.ids['Maya']]['name'], 'Ava', 'undo removed the plan first')
        self.s.undo(); self.assertEqual(self.s.state()['characters'][self.ids['Maya']]['name'], 'Maya')
    def test_remove_a_reference_and_undo(self):
        st = self.s.state(); full = [r for r in st['characters'][self.ids['Grandpa']]['refs'] if st['refs'][r]['kind'] == 'full']
        for r in full: self.s.remove_ref(r)
        p = self.s.plan('Grandpa smiles'); self.assertFalse(set(full) & set(p['refs']))
        self.s.undo()                                                                        # the plan
        for _ in full: self.s.undo()
        self.assertTrue(set(full) <= set(self.s.state()['characters'][self.ids['Grandpa']]['refs']))
    def test_replace_photos_with_a_new_video(self):
        old = list(self.s.state()['characters'][self.ids['Grandpa']]['refs'])
        two = V.two_people_video(self.t / 'two.mp4')
        new = self.s.add_media(self.ids['Grandpa'], two, attest_original=True, who='right', replace=True)
        now = self.s.state()['characters'][self.ids['Grandpa']]['refs']
        self.assertEqual(sorted(now), sorted(new)); self.assertFalse(set(old) & set(now))
        self.assertTrue(any('several people' in w for w in self.s.last_warnings))
        self.assertFalse(any(self.s.state()['refs'][r]['kind'] == 'ref_clip' for r in now), 'no clip that shows both people')
    def test_remove_and_bring_back_a_character(self):
        lid = self.s.add_character('Lucia', pronoun='she', descriptors=['the neighbour'])
        self.s.add_media(lid, ORIG / 'hallway_original_presenter_face.png', attest_original=True, kind='face')
        self.s.retire(lid)
        p = self.s.plan('everyone laughs'); self.assertNotIn(lid, p['cast'])
        self.assertEqual(self.s.plan('the neighbour waves', mode='next')['cast'], p['cast'], 'a removed person is not recognised')
        self.s.retire(lid, on=False); self.assertIn(lid, self.s.plan('the neighbour waves', mode='next')['cast'])
    def test_recast_a_shot(self):
        lid = self.s.add_character('Lucia', pronoun='she')
        self.s.add_media(lid, ORIG / 'hallway_original_presenter_face.png', attest_original=True, kind='face')
        p = self.s.plan('Maya and Grandpa talk'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        r = self.s.plan('replace Grandpa with Lucia', mode='retake')
        self.assertEqual(r['shot'], 1); self.assertEqual(sorted(r['cast']), sorted([self.ids['Maya'], lid]))
        self.assertTrue(any('Lucia replaces Grandpa' in a for a in r['assumptions']))
        self.assertNotIn('replace', r['prompt'].lower()); self.assertIn('Action: Maya and Lucia talk.', r['prompt'])
        self.assertNotIn('Grandpa', r['prompt'])
        q = self.s.plan('Lucia instead of Maya', mode='retake'); self.assertEqual(sorted(q['cast']), sorted([lid]))
        w = self.s.plan('Maya and Grandpa again', mode='retake'); self.assertEqual(sorted(w['cast']), sorted([self.ids['Maya'], self.ids['Grandpa']]))
        x = self.s.plan('the same, without Grandpa', mode='retake'); self.assertEqual(x['cast'], [self.ids['Maya']])

class MultiPersonMedia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory(); T = Path(cls.t.name); cls.T = T
        cls.two = V.two_people_video(T / 'two.mp4')
        f = m.read_frames(cls.two)[60]; cls.frame = f; cv2.imwrite(str(T / 'two.png'), f)
    @classmethod
    def tearDownClass(cls): cls.t.cleanup()
    def test_asks_which_person(self):
        with self.assertRaisesRegex(ValueError, 'SEVERAL_PEOPLE_CHOOSE_WHICH:2'): m.extract_person_refs(self.two, self.T / 'a', 'p')
        with self.assertRaisesRegex(ValueError, 'SEVERAL_PEOPLE_CHOOSE_WHICH:2'): m.person_refs_from_image(self.T / 'two.png', self.T / 'a', 'p')
    def side_of(self, img):
        h, w = self.frame.shape[:2]
        L = m.small_hist(self.frame[:, :w // 2]); R = m.small_hist(self.frame[:, w // 2:]); x = m.small_hist(img)
        return 'left' if m.hist_dist(x, L) < m.hist_dist(x, R) else 'right'
    def test_left_and_right_person_from_a_video(self):
        for who in ('left', 'right'):
            refs = m.extract_person_refs(self.two, self.T / who, 'p', who=who)
            raw = [r for r in refs if r['variant'] == 'raw']
            self.assertTrue({'face', 'upper', 'full'} <= {r['kind'] for r in raw}, who)
            full = cv2.imread(next(r['path'] for r in raw if r['kind'] == 'full'))
            self.assertLess(full.shape[1], self.frame.shape[1]); self.assertEqual(len(m.faces(full)), 1)
            self.assertEqual(self.side_of(full), who)
    def test_left_and_right_person_from_a_photo(self):
        for who in ('left', 'right'):
            refs = m.person_refs_from_image(self.T / 'two.png', self.T / ('p' + who), 'p', who=who, kind='full')
            raw = cv2.imread(next(r['path'] for r in refs if r['variant'] == 'raw'))
            self.assertEqual(len(m.faces(raw)), 1); self.assertEqual(self.side_of(raw), who)
    def test_mixed_video_never_guesses(self):
        # a video where both people are on screen most of the time must not silently pick lone-person frames
        with self.assertRaisesRegex(ValueError, 'CHOOSE_WHICH'): m.extract_person_refs(self.two, self.T / 'b', 'p')

class FromScratch(unittest.TestCase):
    """A different project: new names, nicknames, places; nothing from the hallway setup leaks into prompts."""
    def test_new_cast_and_places_end_to_end(self):
        T = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, T, True)
        comfy = T / 'ComfyUI'; (comfy / 'input').mkdir(parents=True); (comfy / 'output').mkdir()
        os.environ['DIRECTOR_SAVED_ROOT'] = str(T / 'q')
        s = sv.Studio.create(T / 'coffee', 'Coffee Date', comfy_root=comfy, tone='Warm romantic comedy, natural light')
        ava = s.add_character('Ava', pronoun='she', descriptors=['the customer'], description='denim jacket')
        leo = s.add_character('Leo', pronoun='he', descriptors=['the barista'], description='green apron')
        s.add_media(ava, V.two_people_video(T / 'phone_clip.mp4'), attest_original=True, who='left')
        for k in ('face', 'upper', 'full'): s.add_media(leo, ORIG / f'grandpa_original_{k}.png', attest_original=True, kind=k)
        cafe = s.add_location('Cafe', V.location_video(T / 'cafe_walkthrough.mp4'), attest_original=True, description='small corner cafe')
        roof = s.add_location('Rooftop', V.studio_location_image(T / 'roof.png'), attest_original=True)
        lines = ['The barista hands Ava a coffee', 'Ava laughs a lot', 'close-up on Leo, he looks nervous',
                 'they both walk out onto the Rooftop', 'Ava says "same time tomorrow?"']
        plans = []
        for i, text in enumerate(lines):
            p = s.plan(text, mode='next'); self.assertEqual(p['action'], 'PLANNED', text); plans.append(p)
            for bad in ('hallway', 'presenter', 'grandpa', 'microphone', 'interview', 'maya'):
                self.assertNotIn(bad, p['prompt'].lower(), f'{bad!r} leaked into: {text}')
            deliver_take(s, p, ['Duo01_take.mp4', 'Shot02_take.mp4'][i % 2]); s.sync()
        self.assertEqual(sorted(plans[0]['cast']), sorted([ava, leo]))
        self.assertEqual(plans[1]['spec'].get('subject'), ava); self.assertEqual(plans[2]['spec'].get('framing'), 'close_up')
        self.assertEqual(plans[3]['location'], roof); self.assertEqual(plans[0]['location'], cafe)
        pr = plans[4]['prompt']                                        # new projects use MiniMax's official reference format
        self.assertIn(', says: <d>[English] same time tomorrow?</d>', pr); self.assertNotIn('"', pr)
        self.assertNotIn('Story so far', pr); self.assertNotIn('The barista hands Ava a coffee', pr)     # earlier actions are never acted out again
        self.assertIn('<Subject 1> is the place, Rooftop', pr)
        self.assertEqual(len(s.timeline()), 5)
        r = s.render(); self.assertGreater(r['frames'], 300)

if __name__ == '__main__':
    unittest.main()
