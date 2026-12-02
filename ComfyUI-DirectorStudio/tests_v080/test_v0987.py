"""V0.9.87 🦵 a lower-body video keeps its reference clip, and its stills can open a shot. Before: a 'which person?' answer
(a hand or a print found as a second face) or a 'face' under a caption dropped the clip; the lower-body stills weren't in the
🎞 opening-picture list; and a picture without the face made the Director think its person wasn't in it (so they 'came in')."""
import sys, subprocess, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import numpy as np, cv2
import test_studio_v090 as v90
import studio_media_v080 as m
from studio_fixture import person_video


def lying_clip(t, n=72):
    """Seen from above, lying still: the waist, part of the torso and the upper thighs across the frame (no face)."""
    fr = m.sample_frames(person_video(t / 'v.mp4'), 48); d = t / 'ly'; d.mkdir(exist_ok=True); base = None
    for _, im in fr:
        fs = m.faces(im)
        if len(fs) != 1: continue
        x, y, w, h = fs[0]['box']; fh = max(w, h); a, b = int(y + h / 2 + 2.6 * fh), int(y + h / 2 + 5.6 * fh)
        if b <= im.shape[0]: base = im[a:b]; break
    rot = cv2.rotate(base, cv2.ROTATE_90_CLOCKWISE); H, W = rot.shape[:2]
    for i in range(n):                                                    # still, breathing a little
        M = np.float32([[1, 0, 0], [0, 1, float(1.5 * np.sin(i / 8))]])
        cv2.imwrite(str(d / f'{i:03d}.png'), cv2.resize(cv2.warpAffine(rot, M, (W, H), borderMode=cv2.BORDER_REPLICATE), (W // 2 * 2, H // 2 * 2)))
    v = t / 'lying.mp4'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-framerate', '24', '-i', str(d / '%03d.png'), '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', str(v)], check=True)
    return v


class LowerBodyClipAndOpening(v90.Base):
    def test_clip_kept_and_stills_open_a_shot(self):
        maya = self.ids['Maya']; before = set(self.s.state()['refs'])
        self.s.add_media(maya, lying_clip(self.t), attest_original=True, kind='lower', who='left')    # 'which person?' answered
        st = self.s.state(); R = st['refs']; new = [r for r in R if r not in before]
        clip = [r for r in new if R[r]['kind'] == 'ref_clip']
        self.assertTrue(clip, [R[r]['kind'] for r in new])
        self.assertTrue(R[clip[0]].get('lower') and R[clip[0]].get('no_face'))
        self.assertFalse(any('several people' in w for w in self.s.last_warnings), self.s.last_warnings)
        # the lower-body stills are in the 🎞 opening-picture list
        opens = [x for x in self.s.start_frames(st) if x['id'] in new]
        self.assertTrue(opens and all(x['kind'] == 'lower' for x in opens))
        # and the person is IN that picture (no face needed): not 'coming in', no error
        lay = self.s.dots_from_picture(st, opens[0]['id'], ['Maya'])
        if lay is not None:
            self.assertEqual(lay['missing'], []); self.assertTrue(lay['at']['Maya'].get('body_only'))
        p = self.s.plan('Maya lies still on the bed', people=['Maya'], start_frame=opens[0]['id'])
        self.assertTrue(any("Maya's lower body without the face" in a for a in p['assumptions']), p['assumptions'])
        self.assertFalse(any(e.get('who') == 'Maya' for e in p['spec'].get('entrances') or []), p['spec'].get('entrances'))

    def test_a_face_under_a_caption_does_not_drop_a_body_only_clip(self):
        v = person_video(self.t / 'c.mp4'); dest = self.t / 'clip.mp4'
        rep = {'checked': True, 'union': [(10, 10, 200, 200)] * 3, 'size': (1280, 720), 'faces': [{'box': (20, 20, 50, 50)}]}
        self.assertIsNone(self.s._clean_clip(v, self.t / 'x.mp4', rep, [], auto=False))           # a real face: as before
        self.assertIsNotNone(self.s._clean_clip(v, dest, rep, [], auto=False, body_only=True))


if __name__ == '__main__':
    unittest.main()
