"""V0.9.81 🎭 movement videos travel in backups (they didn't: on a fresh instance a motion clip or the stick figures said
MOTION_CLIP_VIDEO_MISSING_OR_CHANGED), a missing one is named on the list and in the error, and adding it again brings
the file back for every shot that uses it."""
import os, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_backup_v090 as bk
import studio_v080 as sv


class MovementVideos(v90.Base):
    def add(self):
        return self.s.add_motion(self.t / 'maya_phone.mp4', name='me walking', attest=True)

    def test_a_backup_carries_them(self):
        mid = self.add()
        z = self.t / 'b.zip'; man = bk.make_backup(self.s, z)
        self.assertTrue(any(k.startswith('project/motions/') for k in man['files']))
        o = self.t / 'other'; c = o / 'ComfyUI'; (c / 'input').mkdir(parents=True); (c / 'output').mkdir()
        s2, _ = bk.restore_backup(z, o / 'projects', comfy_root=c)
        src = next(x for x in s2.pose_sources() if x['id'] == 'mot:' + mid)
        self.assertNotIn('missing', src); self.assertTrue(Path(src['path']).is_file())
        p = s2.plan('Maya walks to the window', people=['Maya'], pose={'source': 'clip:mot:' + mid})
        self.assertIn('motion_clip', p)

    def test_a_missing_one_is_named_and_comes_back_when_added_again(self):
        mid = self.add()
        f = next(x for x in self.s.pose_sources() if x['id'] == 'mot:' + mid)['path']; os.remove(f)
        src = next(x for x in self.s.pose_sources() if x['id'] == 'mot:' + mid)
        self.assertTrue(src['missing']); self.assertIn('not on this instance', src['label'])
        with self.assertRaisesRegex(sv.StudioError, r'MOTION_CLIP_VIDEO_MISSING: movement video "me walking" is not on this instance'):
            self.s.plan('Maya walks', people=['Maya'], pose={'source': 'clip:mot:' + mid})
        with self.assertRaisesRegex(sv.StudioError, 'POSE_VIDEO_MISSING'):
            self.s.plan('Maya walks', people=['Maya'], pose={'source': 'mot:' + mid, 'strength': .6})
        self.assertEqual(self.add(), mid, 'the same video: the same movement')
        self.assertTrue(Path(f).is_file())
        p = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': 'clip:mot:' + mid})
        self.assertIn('motion_clip', p)


if __name__ == '__main__':
    unittest.main()
