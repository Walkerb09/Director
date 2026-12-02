"""V0.9.83 🎞 a motion clip through a scene: each shot picks the video up where the one before left off, and when the
video runs out the rest move freely (it said MOTION_CLIP_START_IS_PAST_THE_END_OF_THE_VIDEO and stopped the scene)."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_v080 as sv
import studio_media_v080 as media


class SceneWithAClip(v90.Base):
    def test_the_video_running_out_does_not_stop_the_scene(self):
        src = next(x for x in self.s.pose_sources() if x['kind'] == 'original')
        dur = media.probe(src['path'])['duration']
        r = self.s.cover('Maya walks to the window. Then she turns around. Then she waves at Grandpa. Then she sits down.',
                         people=['Maya', 'Grandpa'], pose={'source': 'clip:' + src['id']})
        plans = r['plans']
        self.assertGreaterEqual(len(plans), 2); self.assertTrue(all(p['action'] == 'PLANNED' for p in plans))
        self.assertIn('motion_clip', plans[0])
        starts = [p['motion_clip']['start'] for p in plans if p.get('motion_clip')]
        self.assertTrue(all(s < dur for s in starts), (starts, dur))
        if dur < 5 * len(plans): self.assertNotIn('motion_clip', plans[-1], 'the video ran out: the rest move freely')

    def test_the_error_says_how_long_the_video_is(self):
        src = next(x for x in self.s.pose_sources() if x['kind'] == 'original')
        with self.assertRaisesRegex(sv.StudioError, r'MOTION_CLIP_START_IS_PAST_THE_END_OF_THE_VIDEO: it starts at 500 s and the video is [\d.]+ s long'):
            self.s.plan('Maya walks', people=['Maya'], pose={'source': 'clip:' + src['id'], 'start': 500})


if __name__ == '__main__':
    unittest.main()
