"""V0.9.117 🔒 a shot that stays in one frame asks H3 for that one framing only: no framing order ("close-up of …") and no
handheld / push-in camera line next to "the frame never changes" (H3 opened on the frame, then cut in closer)."""
import sys, re, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import test_studio_v090 as v90  # noqa: E402
import studio_v080 as sv  # noqa: E402
import studio_prompts_v094 as P  # noqa: E402


class LockedFrameOneFraming(v90.Base):
    def shot(self, text, lock=True):
        pic = self.s.start_frames()[0]['id']
        kw = {'lock': {'picture': pic, 'frame': True}} if lock else {}
        return self.s.plan(text, people=['Maya', 'Grandpa'], mode='next', start_frame=pic, **kw)['prompt']

    def test_no_framing_order_and_a_still_camera(self):
        for fmt in ('official', 'classic'):
            self.s.setting(prompt_format=fmt)
            for text in ('Close-up of Maya as she smiles at Grandpa.', 'Medium shot of Maya. Maya stands up and walks to Grandpa.',
                         'A wide shot of the room: Maya laughs.'):
                pr = self.shot(text)
                self.assertIn(sv.Studio.LOCK_FRAMING, pr, (fmt, text)); self.assertIn(sv.Studio.LOCK_CAMERA, pr)
                for bad in (P.FRAMING['close_up'].format(who=''), P.REAL_CAMERA, P.LIVELY_CAMERA, 'Close-up of Maya', 'Medium shot of Maya', 'push-in on Maya'):
                    self.assertNotIn(bad[:28], pr, (fmt, text, bad))
                self.assertIn('The camera never moves and the frame never changes', pr)

    def test_a_camera_move_you_ask_for_still_wins(self):           # V0.9.113: then the shot isn't frame-locked
        self.s.setting(prompt_format='official')
        pr = self.shot('Slow push-in on Maya as she laughs.')
        self.assertNotIn(sv.Studio.LOCK_FRAMING, pr); self.assertIn('push-in', pr)

    def test_unlocked_shots_unchanged(self):
        self.s.setting(prompt_format='official')
        pr = self.shot('Close-up of Maya as she smiles at Grandpa.', lock=False)
        self.assertIn('A close-up on', pr); self.assertNotIn(sv.Studio.LOCK_FRAMING, pr)

    def test_unframed(self):
        u = sv.Studio._unframed
        self.assertEqual(u('Close-up of Maya as she smiles at Grandpa.'), 'Maya as she smiles at Grandpa.')
        self.assertEqual(u('Medium shot of Maya. Maya stands up and walks to Grandpa.'), 'Maya stands up and walks to Grandpa.')
        self.assertEqual(u('Maya smiles. Close-up. She waves.'), 'Maya smiles. She waves.')
        self.assertEqual(u('Maya walks to the close of the hall.'), 'Maya walks to the close of the hall.')


if __name__ == '__main__':
    unittest.main()
