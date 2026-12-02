"""V0.9.80 ⭐ faces from your BODY photos too: an upload with no face photo of its own still lends its face to the identity,
as a close crop of the face (the body photo stays a body photo), and the plan card says why a person got fewer faces
than you asked for."""
import sys, unittest
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_bestref_v0965 as br


class Info:
    def __init__(self, d): self.d = d
    def get(self, ref): return self.d.get(ref['id'], {})

def emb(seed, base=None):
    rng = np.random.default_rng(seed); v = rng.normal(size=128)
    if base is not None: v = base * 3 + v * 0.6
    return list(v / np.linalg.norm(v))


class Planner(unittest.TestCase):
    def setUp(self):
        base = np.array(emb(1))
        self.refs = {
            'fA': {'id': 'fA', 'kind': 'face', 'source_sha256': 'A', 'time': 1.0, 'quality': {'score': .8}},
            'bA': {'id': 'bA', 'kind': 'full', 'source_sha256': 'A', 'time': 1.0, 'quality': {'score': .8}},
            'bB': {'id': 'bB', 'kind': 'upper', 'source_sha256': 'B', 'time': 2.0, 'quality': {'score': .7}},
            'bC': {'id': 'bC', 'kind': 'full', 'source_sha256': 'C', 'time': 3.0, 'quality': {'score': .7}}}
        self.info = Info({
            'fA': {'emb': emb(2, base), 'yaw': 0.0, 'px': [100, 100, 200, 220]},
            'bA': {'emb': emb(3, base), 'yaw': 0.0, 'px': [300, 100, 90, 100], 'clothes': None},
            'bB': {'emb': emb(4, base), 'yaw': 0.3, 'px': [300, 120, 110, 130], 'clothes': None},
            'bC': {'emb': emb(5, base), 'yaw': -0.3, 'px': [300, 120, 30, 40], 'clothes': None}})

    def test_an_upload_with_only_a_body_photo_lends_its_face(self):
        B = br.plan_person(self.refs, list(self.refs), self.info, max_faces=3)
        self.assertEqual(B['faces'][0], 'fA', 'the first face is the real face photo of the main look')
        self.assertIn('bB', B['faces']); self.assertIn('bB', B['from_body']); self.assertIn('bB', B['support'], 'it goes as a crop')
        self.assertNotIn('bA', B['faces'], 'the same moment as a face photo is not counted twice')
        self.assertNotIn('bC', B['faces']); self.assertEqual(B['skipped']['small'], 1, 'a face too small in a body photo')


class InAShot(v90.Base):
    def test_a_body_photo_face_crop_is_a_face(self):
        st = self.s.state()
        full = next(r for r, R in st['refs'].items() if R['kind'] == 'full' and R.get('variant', 'raw') == 'raw' and R['owner'] == self.ids['Maya']
                    and self.s._refinfo().get(R).get('px'))
        nid = self.s._face_crop(st['refs'], full)
        self.assertIsNotNone(nid)
        R = self.s.state()['refs'][nid]
        self.assertEqual((R['kind'], R['face_from'], R['variant'], R['support_of']), ('face', 'full', 'support', full))
        self.assertTrue((self.s.input_dir / R['input_name']).is_file())
        self.assertEqual(self.s._face_crop(self.s.state()['refs'], full), nid, 'made once')

    def test_the_card_says_why_fewer_faces(self):
        self.s.setting(faces_per_person=4)
        p = self.s.plan('Maya waves', people=['Maya'])
        self.assertTrue(any('faces you asked for' in w or 'best 4 of' in w for w in p['ref_choice']), p['ref_choice'])


if __name__ == '__main__':
    unittest.main()
