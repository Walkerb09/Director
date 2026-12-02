"""V0.9.85 🦵 a LOWER BODY reference: Type: 🦵 Lower body (or the answer to "no face in this video / photo") makes waist-down
stills (cut below the waist when the face shows, so they never carry a face), marked as the lower body, used in the shot as
its own reference after the face, full and upper body, and named to H3 as the lower body. Before, legs-only pictures could
only be filed as a full or upper body, took that slot, and H3 was told they were a torso or the whole person."""
import json, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import numpy as np
import test_studio_v090 as v90
import studio_media_v080 as m
import studio_prompts_v094 as pr
from studio_fixture import person_video


class BelowTheWaist(unittest.TestCase):
    def test_cut_below_the_waist_when_the_face_shows(self):
        im = np.zeros((1000, 400, 3), np.uint8)
        face = {'box': (150, 50, 100, 100), 'h': 0.1}
        low = m.below_waist(im, face)
        self.assertEqual(low.shape[0], 1000 - int(50 + 50 + m.WAIST_HEADS * 100))     # face middle + 2.6 face heights
        self.assertIs(m.below_waist(im), im)                                         # no face: it already is the legs

    def test_a_frame_that_ends_at_the_waist_has_no_lower_body(self):
        self.assertIsNone(m.below_waist(np.zeros((420, 400, 3), np.uint8), {'box': (150, 50, 100, 100), 'h': 0.25}))

    def test_its_name_for_h3(self):
        self.assertIn('lower body', pr.KIND_WORDS['lower'])


class InTheStudio(v90.Base):
    def lower_refs(self, cid):
        st = self.s.state()
        return [r for r in st['characters'][cid]['refs'] if st['refs'][r]['kind'] == 'lower']

    def test_a_photo_as_the_lower_body(self):
        gp = self.ids['Grandpa']
        res = self.s.add_media(gp, ROOT / 'originals' / 'grandpa_original_full.png', attest_original=True, kind='lower')
        low = self.lower_refs(gp)
        self.assertTrue(low, res)
        st = self.s.state(); R = st['refs']
        self.assertTrue(all(R[r].get('no_face') for r in low))                       # cut below the waist: no face in it
        raw = next(r for r in low if R[r].get('variant', 'raw') == 'raw')
        img = m.load_image(self.s.input_dir / self.s.input_sub / R[raw]['file'])
        self.assertFalse(m.faces(img))                                                 # really no face left
        self.assertNotIn('lying', json.dumps({k: R[r].get('pose') for r in low for k in [r]}))
        # the full and upper body photos keep their own slots; the lower body comes as its own reference
        p = self.s.plan('Grandpa walks down the hallway', people=['Grandpa'])
        chosen = p['refs'] if 'refs' in p else p.get('ref_ids') or []
        kinds = [R[r]['kind'] for r in chosen if r in R and R[r]['owner'] == gp]
        self.assertIn('lower', kinds); self.assertIn('full', kinds)
        self.assertIn('lower body (waist down', p['prompt'])

    def test_a_video_as_the_lower_body(self):
        maya = self.ids['Maya']
        try:
            self.s.add_media(maya, person_video(self.t / 'maya_legs.mp4'), attest_original=True, kind='lower')
        except Exception as e:                                                         # the fixture video may stop at the waist
            self.assertIn('NO_LOWER_BODY', str(e)); return
        low = self.lower_refs(maya)
        self.assertTrue(low)
        R = self.s.state()['refs']
        self.assertTrue(all(R[r].get('no_face') for r in low))


class LegsOnlyIsRecognised(v90.Base):
    """A photo or video of the legs only (no face) is the lower body without a question; a chest close-up is not."""
    def crops(self):
        import cv2
        g = m.load_image(ROOT / 'originals' / 'grandpa_original_full.png'); f = m.faces(g)[0]
        x, y, w, h = f['box']
        legs = m.below_waist(g, f); torso = g[int(y + h):int(y + h / 2 + m.WAIST_HEADS * max(w, h)), :]
        lp, tp = self.t / 'legs.png', self.t / 'torso.png'
        cv2.imwrite(str(lp), legs); cv2.imwrite(str(tp), torso)
        return legs, torso, lp, tp

    def test_the_shape_test_on_real_pictures(self):
        legs, torso, _, _ = self.crops()
        self.assertTrue(m.looks_like_legs(legs)); self.assertFalse(m.looks_like_legs(torso))

    def test_a_legs_photo_needs_no_type(self):
        _, _, lp, tp = self.crops()
        gp = self.ids['Grandpa']
        self.s.add_media(gp, lp, attest_original=True)
        st = self.s.state()
        self.assertTrue(any(st['refs'][r]['kind'] == 'lower' for r in st['characters'][gp]['refs']))
        self.assertTrue(any('shows only the legs' in w for w in self.s.last_warnings), self.s.last_warnings)
        with self.assertRaises(Exception) as e:                       # the chest is still asked about
            self.s.add_media(gp, tp, attest_original=True)
        self.assertIn('NO_CLEAR_FACE_FOUND', str(e.exception))

    def test_a_legs_video_needs_no_type(self):
        import cv2, subprocess
        legs, _, _, _ = self.crops()
        d = self.t / 'fr'; d.mkdir()
        H, W = legs.shape[:2]; W2, H2 = W * 2, H * 2
        for i in range(48):                                          # the legs, moving a little
            big = cv2.resize(legs, (W2, H2)); sh = float(6 * np.sin(i / 5))    # sway a little (edges repeated: no seam)
            M = np.float32([[1, 0, sh], [0, 1, 0]])
            cv2.imwrite(str(d / f'{i:03d}.png'), cv2.warpAffine(big, M, (W2, H2), borderMode=cv2.BORDER_REPLICATE))
        v = self.t / 'legs.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-framerate', '24', '-i', str(d / '%03d.png'),
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(v)], check=True)
        gp = self.ids['Grandpa']
        self.s.add_media(gp, v, attest_original=True)
        st = self.s.state(); R = st['refs']
        low = [r for r in st['characters'][gp]['refs'] if R[r]['kind'] == 'lower']
        self.assertTrue(low); self.assertTrue(all(R[r].get('no_face') for r in low))
        self.assertFalse(any(R[r].get('pose') == 'lying' for r in low))


def midsection_clip(t):
    """A clip like a phone filming the waist, part of the torso and the upper thighs (no face), cut from Maya's video."""
    import cv2, subprocess
    fr = m.sample_frames(person_video(t / 'v.mp4'), 48); d = t / 'mid'; d.mkdir(exist_ok=True); k = 0
    for _, im in fr:
        fs = m.faces(im)
        if len(fs) != 1: continue
        x, y, w, h = fs[0]['box']; fh = max(w, h); a, b = int(y + h / 2 + 2.6 * fh), int(y + h / 2 + 5.6 * fh)
        if b > im.shape[0]: continue
        cv2.imwrite(str(d / f'{k:03d}.png'), cv2.resize(im[a:b], (720, int(720 * (b - a) / im.shape[1]) // 2 * 2))); k += 1
    v = t / 'mid.mp4'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-framerate', '24', '-i', str(d / '%03d.png'), '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', str(v)], check=True)
    return v


class LowerBodyVideos(v90.Base):
    """Videos give the stills AND the reference clip (its best part), and the clip never shows the face."""
    def new(self, before):
        st = self.s.state(); return st, [r for r in st['refs'] if r not in before]

    def test_waist_to_thighs_needs_no_type_and_gives_a_clip(self):
        maya = self.ids['Maya']; before = set(self.s.state()['refs'])
        self.s.add_media(maya, midsection_clip(self.t), attest_original=True)
        st, new = self.new(before); R = st['refs']
        kinds = [R[r]['kind'] for r in new]
        self.assertIn('lower', kinds); self.assertIn('ref_clip', kinds)
        clip = next(r for r in new if R[r]['kind'] == 'ref_clip')
        self.assertTrue(R[clip].get('no_face') and R[clip].get('lower'))
        self.assertEqual(R[clip].get('chosen'), 'auto'); self.assertIn('best part', R[clip].get('why') or '')
        self.assertFalse(any('Removed captions' in w for w in self.s.last_warnings), self.s.last_warnings)   # the jersey's 88 is kept
        # in a shot: the lower-body clip goes along as an extra video, named for H3
        p = self.s.plan('Maya walks down the hallway', people=['Maya'])
        self.assertIn('lower body, from the waist down', p['prompt'])

    def test_a_video_with_the_face_cut_below_it_clip_too(self):
        maya = self.ids['Maya']; before = set(self.s.state()['refs'])
        self.s.add_media(maya, person_video(self.t / 'again.mp4'), attest_original=True, kind='lower')
        st, new = self.new(before); R = st['refs']
        clip = next(r for r in new if R[r]['kind'] == 'ref_clip')
        self.assertTrue(R[clip].get('lower'))
        frames = m.sample_frames(self.s.input_dir / self.s.input_sub / R[clip]['file'], 12)
        self.assertFalse(any(m.faces(im) for _, im in frames))                 # the clip is cut below the face


class BackToTheCamera(v90.Base):
    def test_the_whole_shot_seen_from_behind(self):
        pos = {'start': [{'who': 'Maya', 'x': 0.5, 'y': 0.7, 'posture': 'standing', 'facing': 'away'}]}
        p = self.s.plan('Maya walks down the hallway', people=['Maya'], positions=pos)
        self.assertIn('camera is directly behind her head', p['prompt'])
        self.assertEqual(p['spec']['back_to_camera'], ['Maya']); self.assertIn('Maya', p['spec']['hide_faces'])
        R = self.s.state()['refs']
        self.assertFalse([r for r in p.get('refs') or p.get('ref_ids') or [] if r in R and R[r]['kind'] == 'face'
                          and R[r]['owner'] == self.ids['Maya']])          # no face photo pulling her round

    def test_turning_round_at_the_end_keeps_the_face(self):
        pos = {'start': [{'who': 'Maya', 'x': 0.5, 'y': 0.7, 'posture': 'standing', 'facing': 'away'}],
               'end': [{'who': 'Maya', 'x': 0.5, 'y': 0.7, 'posture': 'standing', 'facing': 'camera'}]}
        p = self.s.plan('Maya turns round to the camera', people=['Maya'], positions=pos)
        self.assertNotIn('back_to_camera', p['spec']); self.assertNotIn('hide_faces', p['spec'])


if __name__ == '__main__':
    unittest.main()
