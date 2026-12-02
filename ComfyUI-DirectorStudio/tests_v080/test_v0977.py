"""V0.9.77 🎞 a shot's own motion clip: 3 s of one of YOUR videos goes to H3 as a motion reference (<Video N>), with the
people cut out on the plain grey backdrop (like the cut-out stills) and faces covered unless it is the mover's own video."""
import json, subprocess, sys, unittest
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_motionclip_v0977 as mc
import studio_v080 as sv
import comfy_graph_v0739 as cg


def nframes(f):
    out = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries', 'stream=nb_read_frames',
                          '-of', 'csv=p=0', str(f)], capture_output=True, text=True).stdout.strip()
    return int(out.split(',')[0])

def has_audio(f):
    return bool(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index', '-of', 'csv=p=0', str(f)],
                               capture_output=True, text=True).stdout.strip())


class Parse(unittest.TestCase):
    def test_spelling(self):
        self.assertEqual(mc.parse({'source': 'mot:ab', 'strength': .6}), (None, {'source': 'mot:ab', 'strength': .6}), 'stick figures: as before')
        c, p = mc.parse({'source': 'clip:mot:ab', 'start': 1.5, 'who': 'Maya'})
        self.assertEqual(c, {'source': 'mot:ab', 'start': 1.5, 'face': 'auto', 'who': 'Maya'}); self.assertEqual(p, 'none')
        c, p = mc.parse({'source': 'clip,cover+pose:orig:12', 'strength': .7})
        self.assertEqual(c['face'], 'cover'); self.assertEqual(p['source'], 'orig:12'); self.assertEqual(p['strength'], .7)
        self.assertEqual(mc.parse('none'), (None, 'none')); self.assertEqual(mc.parse(None), (None, None))


class CutOut(unittest.TestCase):
    def test_people_on_grey_and_faces_covered(self):
        im = np.full((200, 120, 3), (10, 200, 30), np.uint8)
        mask = np.zeros((200, 120), np.float32); mask[40:190, 30:90] = 1
        face = [{'box': [45, 45, 30, 30]}]
        out, info = mc.cut_out([im] * 5, cover_faces=True, mask_fn=lambda x: mask, faces_fn=lambda x: face)
        f = out[-1]
        self.assertEqual(tuple(f[5, 5]), (128, 128, 128), 'the room becomes plain grey')
        self.assertEqual(tuple(f[150, 60]), (10, 200, 30), 'the body stays')
        self.assertTrue(np.abs(f[60, 60].astype(int) - 128).max() <= 3, 'the face is covered with the same grey')
        self.assertEqual(info['faces_covered_frames'], 5); self.assertGreater(info['person_share'], .3)
        kept, _ = mc.cut_out([im], cover_faces=False, mask_fn=lambda x: mask, faces_fn=lambda x: face)
        self.assertEqual(tuple(kept[0][60, 60]), (10, 200, 30))

    def test_a_face_lost_for_a_moment_stays_covered(self):
        im = np.full((100, 100, 3), 200, np.uint8); m = np.ones((100, 100), np.float32)
        seen = iter([[{'box': [40, 20, 20, 20]}]] + [[]] * 3)
        out, _ = mc.cut_out([im] * 4, cover_faces=True, mask_fn=lambda x: m, faces_fn=lambda x: next(seen))
        self.assertTrue(np.abs(out[3][30, 50].astype(int) - 128).max() <= 3)

    def test_the_prompt_lines(self):
        pr = 'subject_definitions:\n<Subject 1> is the place, hall.\n<Subject 2> is Maya, a woman, from <Picture 1>.\n\nsummary:\nA shot.'
        out = mc.add_to_prompt(pr, 2, 'Maya', True, True)
        head, _, rest = out.partition('\n\nsummary:\n')
        self.assertIn('<Video 2> is the motion reference for <Subject 2> (Maya): a real person cut out on a plain grey backdrop', head)
        self.assertIn('with the face covered in grey', head); self.assertIn('Maya looks exactly as in the pictures', head)
        self.assertEqual(rest, 'A shot.')
        cl = mc.add_to_prompt('Maya walks. AUDIO: room tone.', 1, 'Maya', False, False)
        self.assertIn('Reference video 1 shows only the movement for Maya', cl); self.assertTrue(cl.endswith(' AUDIO: room tone.'))


class InAShot(v90.Base):
    def mayas_video(self):
        return next(x for x in self.s.pose_sources() if x['kind'] == 'original')

    def test_plan_a_shot_with_the_clip(self):
        self.s.setting(prompt_format='official')
        src = self.mayas_video()
        p = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': 'clip:' + src['id'], 'start': 0.5})
        self.assertNotIn('pose', p, 'no stick figures: only the clip')
        mcrec = p['motion_clip']; self.assertEqual(mcrec['who'], 'Maya'); self.assertEqual(mcrec['start'], 0.5)
        st = self.s.state(); last = st['refs'][p['videos'][-1]]
        self.assertEqual(last['kind'], 'motion_clip'); self.assertEqual(last['owner'], '__motion')
        f = self.s.input_dir / last['input_name']
        self.assertTrue(f.is_file()); self.assertLessEqual(nframes(f), 73); self.assertFalse(has_audio(f), 'a motion reference has no sound')
        n = len(p['videos'])
        self.assertIn(f'<Video {n}> is the motion reference for <Subject', p['prompt'])
        self.assertTrue(any(w.startswith('🎞') for w in p['ref_choice']), p['ref_choice'])
        # auto: Maya's own original video -> her face is kept; covered when you say so
        self.assertFalse(mcrec['faces_covered'])
        q = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': 'clip,cover:' + src['id']})
        self.assertTrue(q['motion_clip']['faces_covered']); self.assertIn('with the face covered in grey', q['prompt'])
        g = json.loads((self.s.root / 'plans' / q['workflow_file']).read_text())
        names = [n['widgets_values'][0] for n in g['nodes'] if n['type'] == 'LoadVideo']
        self.assertEqual(names[-1], self.s.state()['refs'][q['videos'][-1]]['input_name'], 'the clip is the last video in the workflow')
        print('\n' + q['prompt'].partition('\n\nsummary:')[0])

    def test_someone_else_moving_like_mayas_video_gets_faces_covered(self):
        src = self.mayas_video()
        p = self.s.plan('Grandpa walks to the window', people=['Grandpa'], pose={'source': 'clip:' + src['id'], 'who': 'Grandpa'})
        self.assertTrue(p['motion_clip']['faces_covered']); self.assertIn('shows only the movement for Grandpa', p['prompt'])
        self.assertIn('with the face covered', p['prompt'])

    def test_a_retake_keeps_it_and_none_removes_it(self):
        src = self.mayas_video()
        p = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': 'clip:' + src['id']})
        r = self.s.plan('Maya walks to the window', mode='retake', target_shot=p['shot'])
        self.assertEqual(r['motion_clip']['source'], src['id'], 'a new take keeps its clip')
        self.assertEqual(r['videos'][-1], p['videos'][-1])
        r2 = self.s.plan('Maya walks to the window', mode='retake', target_shot=p['shot'], pose='none')
        self.assertNotIn('motion_clip', r2); self.assertNotIn('motion reference', r2['prompt'])

    def test_clip_and_stick_figures_together(self):
        src = self.mayas_video()
        p = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': 'clip+pose:' + src['id'], 'strength': 0.6})
        self.assertIn('pose', p); self.assertIn('motion_clip', p)

    def test_only_your_own_videos(self):
        with self.assertRaisesRegex(sv.StudioError, 'MOTION_CLIP_ONLY_FROM_YOUR_OWN_VIDEOS'):
            self.s.plan('Maya walks', people=['Maya'], pose={'source': 'clip:orig:0000000000000000'})

    def test_preview(self):
        src = self.mayas_video()
        before = set(self.s.state()['refs'])
        r = self.s.motion_clip_preview({'source': src['id'], 'start': 0, 'face': 'cover'})
        self.assertTrue(r['url'].endswith('_c.mp4')); self.assertTrue(r['faces_covered'])
        self.assertEqual(set(self.s.state()['refs']), before, 'a preview adds nothing to the project')

    def test_classic_format(self):
        src = self.mayas_video()
        p = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': 'clip:' + src['id']})
        self.assertIn(f"Reference video {len(p['videos'])} shows only the movement for Maya", p['prompt'])


if __name__ == '__main__':
    unittest.main()
