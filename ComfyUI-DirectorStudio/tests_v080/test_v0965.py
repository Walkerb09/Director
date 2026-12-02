"""V0.9.65 ⭐ best faces and bodies from ALL of a person's uploads, around ONE main reference per person: it sets the
clothes, hair and makeup (every body photo, the clip and the first face come from it); faces from other uploads only
support it, as close crops, and the prompt says so. Odd faces out are left out; off = the first upload's stills."""
import sys, tempfile, unittest
from pathlib import Path
import cv2, numpy as np
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_bestref_v0965 as br
import studio_media_v080 as m
ORIG = HERE.parent / 'originals'


def variant(src, out, *, flip=False, gain=1.0, scale=1.0, clothes_hue=None):
    im = m.load_image(ORIG / src)
    if flip: im = cv2.flip(im, 1)
    if scale != 1.0: im = cv2.resize(im, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    if gain != 1.0: im = np.clip(im.astype(np.float32) * gain, 0, 255).astype(np.uint8)
    if clothes_hue is not None:                                  # other clothes: the colour below the head changed
        fs = m.faces(im); h = im.shape[0]
        top = int(fs[0]['box'][1] + 1.15 * fs[0]['box'][3]) if fs else int(h * 0.30)     # everything below the chin
        hsv = cv2.cvtColor(im[top:], cv2.COLOR_BGR2HSV).astype(np.int16)
        hsv[..., 0] = (hsv[..., 0] + clothes_hue) % 180; hsv[..., 1] = np.clip(hsv[..., 1] + 90, 0, 255)
        im[top:] = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    cv2.imwrite(str(out), im); return out


class Pure(unittest.TestCase):
    def test_the_odd_one_out_leaves_the_identity(self):
        rng = np.random.default_rng(1); base = rng.normal(size=128)
        same = [base + rng.normal(scale=0.6, size=128) for _ in range(4)]
        other = rng.normal(size=128)
        c, kept = br.robust_centroid(same + [other])
        self.assertNotIn(4, kept)
        self.assertGreater(float(br._unit(base) @ c), float(br._unit(np.mean([br._unit(x) for x in same + [other]], 0)) @ br._unit(base)))

    def test_clothes_tell_outfits_apart(self):
        import studio_identity_v090 as idn
        def sig(im):
            f = idn.embed(im)[0]['px']; mf = m.faces(im); return br.clothes_signature(im, f, m.person_mask(im, mf[0]))
        L = lambda f: m.load_image(ORIG / f)
        g = L('grandpa_original_full.png'); a = sig(g)
        self.assertLess(br.clothes_distance(sig(L('grandpa_original_upper.png')), a), br.SAME_OUTFIT)     # his other photo, same hoodie
        mf = sig(L('hallway_original_opening_full.png'))
        self.assertLess(br.clothes_distance(sig(L('hallway_original_presenter_face.png')), mf), br.SAME_OUTFIT)
        self.assertGreater(br.clothes_distance(a, mf), br.SAME_OUTFIT)                                  # Maya's clothes are not his
        for mul in ([.7] * 3, [1.12, 1, .88]):                                                           # the same clothes in other light
            self.assertLess(br.clothes_distance(a, sig(np.clip(g * np.array(mul), 0, 255).astype(np.uint8))), br.SAME_OUTFIT)
        with tempfile.TemporaryDirectory() as d:
            other = m.load_image(variant('grandpa_original_full.png', Path(d) / 'x.png', clothes_hue=90))
        self.assertGreater(br.clothes_distance(a, sig(other)), br.SAME_OUTFIT)


class InTheStudio(v90.Base):
    OUTLINE = v90.MakeAFilm.OUTLINE; SHOT2 = v90.MakeAFilm.SHOT2

    def add(self, who, path, kind=None):
        return self.s.add_media(self.ids[who], path, attest_original=True, **({'kind': kind} if kind else {}))

    def test_faces_from_several_uploads_and_the_wrong_person_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            a = self.add('Grandpa', variant('grandpa_original_face.png', d / 'g2.png', flip=True, gain=1.05))
            b = self.add('Grandpa', variant('grandpa_original_face.png', d / 'g3.png', scale=0.8, gain=0.92))
            wrong = self.add('Grandpa', variant('hallway_original_presenter_face.png', d / 'not_him.png'), kind='face')
        p = self.s.plan('Grandpa smiles at the camera', people=['Grandpa'])
        R = self.s.state()['refs']
        faces = [r for r in p['refs'] if R[r]['kind'] == 'face' and R[r]['owner'] == self.ids['Grandpa']]
        self.assertGreaterEqual(len(faces), 2, p['ref_choice'])
        self.assertGreaterEqual(len({R[r]['source_sha256'] for r in faces}), 2)
        self.assertFalse([r for r in faces if r in wrong or R[r].get('support_of') in wrong], 'Maya\'s face filed under Grandpa is not used')
        self.assertTrue(any('left out a face still' in w for w in p['ref_choice']), p['ref_choice'])
        self.assertTrue(any('same photo session' in w for w in p['ref_choice']), p['ref_choice'])   # crops of the same portrait
        self.assertFalse([r for r in faces if R[r].get('variant') == 'support'], 'same look: no crops needed')

    def test_supporting_faces_from_another_look_are_cropped_and_named_in_the_prompt(self):
        """Pure: a main upload (face + full body) and another day's upload (other clothes, a face that is clearly him but
        not the same session): the other day's face supports, its body is never used."""
        rng = np.random.default_rng(3); me = rng.normal(size=128)
        e = lambda k: list(br._unit(me + rng.normal(scale=k, size=128)))
        refs = {'f1': {'kind': 'face', 'source_sha256': 'A', 'quality': {'score': 6}, 'sha256': 'f1'},
                'b1': {'kind': 'full', 'source_sha256': 'A', 'quality': {'score': 5}, 'sha256': 'b1'},
                'b1c': {'kind': 'full', 'source_sha256': 'A', 'variant': 'clean', 'feet_in': True, 'sha256': 'b1c'},
                'f2': {'kind': 'face', 'source_sha256': 'B', 'quality': {'score': 7}, 'sha256': 'f2'},
                'b2': {'kind': 'full', 'source_sha256': 'B', 'quality': {'score': 9}, 'sha256': 'b2'},
                'b2c': {'kind': 'full', 'source_sha256': 'B', 'variant': 'clean', 'feet_in': True, 'sha256': 'b2c'}}
        red = [0.0] * 108; red[5] = 1.0; blue = [0.0] * 108; blue[90] = 1.0
        meas = {'f1': {'emb': e(0.7), 'yaw': 0.0, 'px': [1, 1, 50, 50]}, 'b1': {'emb': e(0.7), 'clothes': blue, 'px': [1, 1, 20, 20]},
                'f2': {'emb': e(0.7), 'yaw': 0.3, 'px': [1, 1, 50, 50]}, 'b2': {'emb': e(0.7), 'clothes': red, 'px': [1, 1, 20, 20]}}
        class Info:
            def get(self, ref): return meas.get(ref['sha256'], {})
        P = br.plan_person(refs, list(refs), Info(), main_source='A')
        self.assertEqual(P['main'], 'A'); self.assertEqual(P['look'], {'A'})
        self.assertEqual({d['source'] for d in P['full']}, {'A'})                   # never the other day's clothes
        self.assertEqual(P['faces'][0], 'f1'); self.assertEqual(P['support'], {'f2'})
        crop = br.identity_crop(np.zeros((400, 300, 3), np.uint8), [100, 120, 80, 100])
        self.assertTrue(crop is not None and crop.shape[0] < 200)
        import studio_prompts_v094 as sp
        st = {'refs': {'a': {'owner': 'c', 'kind': 'face'}, 's': {'owner': 'c', 'kind': 'face', 'variant': 'support'}},
              'characters': {'c': {'name': 'Ava'}}, 'locations': {}}
        self.assertEqual(sp.ref_map(st, ['a', 's'])[0][0]['kinds'], ['face', 'face close-up from another photo, for the facial features only'])

    def test_ref_map_numbers_faces_in_order(self):
        import studio_prompts_v094 as sp
        st = {'refs': {'a': {'owner': 'c', 'kind': 'face'}, 'b': {'owner': 'c', 'kind': 'face', 'alt': True}, 'x': {'owner': 'c', 'kind': 'face'},
                       'f': {'owner': 'c', 'kind': 'full', 'variant': 'clean'}, 'g': {'owner': 'c', 'kind': 'full'}},
              'characters': {'c': {'name': 'Ava'}}, 'locations': {}}
        out, _ = sp.ref_map(st, ['a', 'f', 'b', 'x', 'g'])
        self.assertEqual(out[0]['kinds'], ['face', 'full body (cut out on grey)', 'second face', 'third face', 'second full body'])

    def test_off_gives_the_first_uploads_stills_as_before(self):
        with tempfile.TemporaryDirectory() as d:
            self.add('Grandpa', variant('grandpa_original_face.png', Path(d) / 'g2.png', flip=True))
        before = self.s.plan('Grandpa smiles at the camera', people=['Grandpa'], _settings={'best_refs': False})
        self.assertFalse(any(w.startswith('⭐') for w in before['ref_choice']))
        R = self.s.state()['refs']
        self.assertLessEqual(len([r for r in before['refs'] if R[r]['kind'] == 'face']), 2)

    def test_body_photos_and_clip_come_from_the_main_reference_only(self):
        with tempfile.TemporaryDirectory() as d:
            other = self.add('Grandpa', variant('grandpa_original_full.png', Path(d) / 'red_coat.png', clothes_hue=90), kind='full')
        R = self.s.state()['refs']; red = R[other[0]]['source_sha256']
        p = self.s.plan('Grandpa walks to the lockers', people=['Grandpa'])
        R = self.s.state()['refs']
        bodies = [r for r in p['refs'] if R[r]['owner'] == self.ids['Grandpa'] and R[r]['kind'] in ('full', 'upper')]
        self.assertTrue(bodies); self.assertNotIn(red, {R[r]['source_sha256'] for r in bodies}, 'never two sets of clothes for one person')
        self.assertTrue(any('body photos only from the main reference' in w for w in p['ref_choice']), p['ref_choice'])
        # ★ the red-coat photo: now IT is the main reference, and only its body is used
        self.s.set_main_source(self.ids['Grandpa'], red)
        q = self.s.plan('Grandpa walks to the lockers', people=['Grandpa'], mode='next')
        R = self.s.state()['refs']
        bodies = [r for r in q['refs'] if R[r]['owner'] == self.ids['Grandpa'] and R[r]['kind'] in ('full', 'upper')]
        self.assertEqual({R[r]['source_sha256'] for r in bodies}, {red})
        self.assertTrue(any('★ starred' in w for w in q['ref_choice']), q['ref_choice'])
        self.assertFalse([v for v in q['videos'] if R[v]['owner'] == self.ids['Grandpa'] and R[v]['source_sha256'] != red], 'no clip in other clothes')

    def test_two_people_still_fit_and_stay_grouped(self):
        with tempfile.TemporaryDirectory() as d:
            self.add('Grandpa', variant('grandpa_original_face.png', Path(d) / 'g2.png', flip=True))
        p = self.s.plan('Maya and Grandpa talk', people=['Maya', 'Grandpa'])
        self.assertLessEqual(len(p['refs']), 9)
        R = self.s.state()['refs']; owners = [R[r]['owner'] for r in p['refs'] if R[r]['kind'] != 'location']
        self.assertEqual(owners, sorted(owners, key=owners.index))         # each person's images together

    def test_settings(self):
        self.s.setting(faces_per_person=4, best_refs=True)
        with self.assertRaises(v90.sv.StudioError): self.s.setting(faces_per_person=7)
        self.assertIn('best_refs', self.s.AB_SETTINGS)


if __name__ == '__main__':
    unittest.main()
