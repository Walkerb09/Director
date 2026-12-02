"""V0.8.1 (second round): recovery gaps, story memory across all clips, Clean-Chain pixel guard, hallway importer."""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / 'tests_v0739'))
import cv2, numpy as np
import studio_v080 as sv
import studio_media_v080 as m
import studio_qwen_v081 as q
import studio_cleanchain_v081 as cc
from studio_fixture import new_studio, deliver_take, settle, EV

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
    def shoot(self, text, source='Duo01_take.mp4', decision=None, note=None):
        p = self.s.plan(text); deliver_take(self.s, p, source); self.s.sync()
        if decision: self.s.review(p['shot'], p['take'], decision, note)
        return p

class Recovery(Base):
    def test_file_still_being_written_is_not_captured_until_finished(self):
        p = self.s.plan('The woman walks towards the camera'); f = deliver_take(self.s, p, 'Duo01_take.mp4')
        os.utime(f, None)                                              # ComfyUI touched it just now
        notes = self.s.sync()
        self.assertTrue(any('still being written' in n for n in notes), notes)
        self.assertEqual(self.s.state()['shots'][1]['takes'], [])
        self.assertFalse(any(e['kind'] == 'TAKE_REFUSED' for e in self.s.events()), 'a half-written file is never refused')
        settle(f); notes = self.s.sync()
        self.assertTrue(any('arrived' in n for n in notes), notes); self.assertEqual(len(self.s.timeline()), 1)
    def test_take_finished_after_capture_is_rebound_not_lost(self):
        p = self.s.plan('The woman walks towards the camera'); f = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        old = self.s.state()['shots'][1]['takes'][0]['sha256']
        deliver_take(self.s, p, 'Shot02_take.mp4')                     # same plan, final bytes differ (e.g. audio mux finished)
        notes = self.s.sync()
        t = self.s.state()['shots'][1]['takes'][0]
        self.assertNotEqual(t['sha256'], old); self.assertIsNotNone(t['analysis'])
        self.assertTrue(any('finished after it was first seen' in n for n in notes), notes)
        self.assertEqual(self.s.timeline()[0]['sha256'], t['sha256'])
    def test_changed_to_foreign_file_is_reported_not_rebound(self):
        p = self.s.plan('The woman walks towards the camera'); f = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        shutil.copyfile(EV / 'TEST_take.mp4', f); settle(f)                 # some other video, no matching plan
        notes = self.s.sync(); self.assertTrue(any('changed after capture' in n for n in notes), notes)
        self.assertEqual(self.s.sync(), [])
    def test_lost_or_corrupt_measurements_are_rebuilt(self):
        self.shoot('The woman walks towards the camera')
        t = self.s.state()['shots'][1]['takes'][0]; af = self.s.root / 'analysis' / t['analysis_file']
        af.unlink(); notes = self.s.sync()
        self.assertTrue(any('were rebuilt' in n for n in notes), notes); self.assertTrue(af.is_file())
        af.write_text('{"half'); self.assertEqual(len(self.s.timeline()), 1)        # self-heals inside the editor too
        json.loads(af.read_text())
    def test_qwen_job_is_retried_after_a_failure(self):
        real = q.enqueue_take
        try:
            sv.qwen.enqueue_take = lambda *a, **k: (_ for _ in ()).throw(OSError('disk full'))
            self.shoot('The woman walks towards the camera')
            self.assertIsNone(self.s.state()['shots'][1]['takes'][0].get('qwen_job'))
        finally: sv.qwen.enqueue_take = real
        self.s.sync()
        self.assertTrue(self.s.state()['shots'][1]['takes'][0].get('qwen_job'))
        n = len([e for e in self.s.events() if e['kind'] == 'QWEN_JOB_QUEUED']); self.s.sync()
        self.assertEqual(n, len([e for e in self.s.events() if e['kind'] == 'QWEN_JOB_QUEUED']), 'queued once')
    def test_missing_workflow_file_is_rebuilt_identically(self):
        p = self.s.plan('The woman walks towards the camera'); wf = self.s.root / 'plans' / p['workflow_file']
        before = wf.read_bytes(); wf.unlink()
        g, api = self.s.api_prompt(1, 1); self.assertEqual(wf.read_bytes(), before)
    def test_lost_submission_is_visible(self):
        p = self.s.plan('The woman walks towards the camera')
        self.s._append('GENERATION_SUBMITTED', {'shot': 1, 'take': 1, 'prompt_id': 'abc', 'authorized_by': 'EXPLICIT_USER_ACTION', 'note': None})
        self.assertEqual(self.s.summary()['waiting_for'], [{'shot': 1, 'take': 1, 'prompt_id': 'abc'}])
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        self.assertEqual(self.s.summary()['waiting_for'], [])
    def test_shots_added_after_reorder_stay_in_the_movie(self):
        self.shoot('The woman walks towards the camera'); self.shoot('Grandpa smiles at her', 'Shot02_take.mp4')
        self.s.reorder([2, 1]); self.shoot('They both laugh', 'Duo01_take.mp4')
        self.assertEqual([c['shot'] for c in self.s.timeline()], [2, 1, 3])

class StoryMemory(Base):
    def test_every_earlier_clip_is_remembered_as_text(self):
        self.shoot('The woman walks towards the camera', decision='ACCEPTED', note='she stops two steps from the lens')
        self.shoot('Grandpa waves at her', 'Shot02_take.mp4', decision='REJECTED', note='his hand melts')
        p2 = self.s.plan('Grandpa waves at her', mode='retake'); deliver_take(self.s, p2, 'Shot02_take.mp4'); self.s.sync()
        self.s.review(p2['shot'], p2['take'], 'ACCEPTED', 'warm wave, keep the smile')
        p = self.s.plan('They both laugh')
        story = self.s.story(self.s.state(), before=p['shot'])                     # the Director remembers every earlier clip...
        self.assertEqual([e['text'] for e in story][:1], ['The woman walks towards the camera']); self.assertIn('she stops two steps from the lens', [e.get('note') for e in story])
        # ...but never hands earlier ACTIONS to H3 (it would act them out again); state and your notes on the previous take do go in
        self.assertNotIn('walks towards the camera', p['prompt']); self.assertNotIn('Grandpa waves at her', p['prompt']); self.assertNotIn('Story so far', p['prompt'])
        self.assertIn('warm wave, keep the smile', p['prompt'])
        story = self.s.summary()['story_so_far']; self.assertEqual([e['shot'] for e in story if not e.get('planned')], [1, 2])
        self.assertEqual([e['shot'] for e in story if e.get('planned')], [3], 'the shot just planned is listed as planned (V0.9 storyboard)')
        self.assertEqual(story[1]['take'], 2, 'the kept take, not the rejected one')
        # Clean-Chain: the plan's references are only registered originals, never anything from output/
        st = self.s.state()
        self.assertTrue(all(st['refs'][r]['provenance'].startswith('USER_ATTESTED_ORIGINAL') for r in p['refs']))
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text())
        files = [n['widgets_values'][0] for n in g['nodes'] if n['type'] == 'LoadImage']
        self.assertTrue(all(f.startswith('director_studio/') or f.endswith('.png') for f in files))
        self.assertFalse(any('Studio_' in f for f in files))
    def test_memory_survives_restart_and_skips_excluded(self):
        self.shoot('The woman walks towards the camera'); self.shoot('Grandpa waves', 'Shot02_take.mp4')
        self.s.exclude(2)
        s2 = sv.Studio(self.s.root, self.t / 'ComfyUI')                 # a new session: everything comes from the ledger
        p = s2.plan('They hug')
        texts = [e['text'] for e in s2.story(s2.state(), before=p['shot'])]                      # remembered by the Director...
        self.assertIn('The woman walks towards the camera', texts); self.assertNotIn('Grandpa waves', texts)
        self.assertNotIn('walks towards the camera', p['prompt'])                                # ...never re-acted by H3
    def test_long_story_is_bounded_most_recent_kept(self):
        for i in range(9): self.shoot(f'Beat number {i}: the woman says something very important about the hallway and the weather')
        p = self.s.plan('Final beat')
        self.assertNotIn('Beat number', p['prompt'])                                               # earlier beats are never acted out again
        self.assertEqual(len(self.s.story(self.s.state(), before=p['shot'])), 9)                   # but all nine are remembered
        self.assertLess(len(self.s.continuity_text(self.s.state(), 10, [self.ids['Maya']])), 1200)
    def test_retake_uses_the_story_before_that_shot(self):
        self.shoot('The woman walks towards the camera'); self.shoot('Grandpa waves', 'Shot02_take.mp4')
        p = self.s.plan('again, but slower', mode='retake')
        self.assertEqual(p['shot'], 2); self.assertEqual(self.s.story(self.s.state(), before=2)[-1]['text'], 'The woman walks towards the camera')
        self.assertNotIn('walks towards the camera', p['prompt']); self.assertNotIn('follows the previous shot', p['prompt'])

class CleanChainPixels(Base):
    def last_frame(self, f): return m.read_frames(f)[-1]
    def test_last_frame_in_any_form_is_refused(self):
        p = self.s.plan('The woman walks towards the camera'); f = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        last = self.last_frame(f); h, w = last.shape[:2]; d = self.t
        cv2.imwrite(str(d / 'last.png'), last)
        cv2.imwrite(str(d / 'last_small.jpg'), cv2.resize(last, (w // 2, h // 2)), [cv2.IMWRITE_JPEG_QUALITY, 60])
        cv2.imwrite(str(d / 'last_upper.jpg'), last[int(h * .05):int(h * .45), int(w * .1):int(w * .6)])
        cv2.imwrite(str(d / 'mirrored.png'), last[:, ::-1])
        for name in ('last.png', 'last_small.jpg', 'last_upper.jpg', 'mirrored.png'):
            with self.assertRaisesRegex(sv.StudioError, 'REFUSED_PIXELS_COME_FROM_A_GENERATED_TAKE', msg=name):
                self.s.add_media(self.ids['Maya'], d / name, attest_original=True)
    def test_generated_take_reencoded_as_phone_video_is_refused(self):
        p = self.s.plan('The woman walks towards the camera'); f = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        phone = self.t / 'phone.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(f), '-map_metadata', '-1', '-vf', 'scale=540:-2',
                        '-c:v', 'libx264', '-crf', '30', '-an', str(phone)], check=True)
        with self.assertRaisesRegex(sv.StudioError, 'REFUSED_PIXELS'): self.s.add_media(self.ids['Maya'], phone, attest_original=True)
    def test_real_originals_still_accepted_with_takes_present(self):
        for src in ('TEST_take.mp4', 'Duo01_take.mp4', 'Shot02_take.mp4'):
            p = self.s.plan('The woman walks towards the camera'); deliver_take(self.s, p, src); self.s.sync()
        lid = self.s.add_character('Lucia', pronoun='she')
        for o, k in (('hallway_original_presenter_face.png', 'face'), ('hallway_original_presenter_lowerbody_identity.png', 'full')):
            self.assertTrue(self.s.add_media(lid, ROOT / 'originals' / o, attest_original=True, kind=k), o)
        self.assertTrue(self.s.add_location('Lobby', ROOT / 'originals' / 'hallway_original_opening_full.png', attest_original=True))
    def test_last_frame_requests_are_refused_in_words(self):
        self.shoot('The woman walks towards the camera')
        for t in ('Use the last frame of shot 1 as the start, grandpa waves', 'grandpa waves, starting from the final frame',
                  'take a screenshot of the previous clip and use it, grandpa waves'):
            p = self.s.plan(t, mode='next') if t else None
            self.assertTrue(p['refused'], t)
            self.assertTrue(all(self.s.state()['refs'][r]['provenance'].startswith('USER_ATTESTED_ORIGINAL') for r in p['refs']))
    def test_fingerprints_are_cached(self):
        p = self.s.plan('The woman walks towards the camera'); f = deliver_take(self.s, p, 'Duo01_take.mp4')
        c = self.t / 'fp'; t0 = time.time(); cc.fingerprint(f, c); t1 = time.time(); cc.fingerprint(f, c); t2 = time.time()
        self.assertLess(t2 - t1, (t1 - t0) / 3); self.assertEqual(len(list(c.glob('*.npz'))), 1)

class HallwayImport(unittest.TestCase):
    def setUp(self):
        from fixture import Project
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.T = Path(self.tmp.name)
        os.environ['DIRECTOR_SAVED_ROOT'] = str(self.T / 'qwen_queue')
        self.P = Project(self.T / 'src')
        self.comfy = self.T / 'ComfyUI'; (self.comfy / 'input').mkdir(parents=True)
        for f in (ROOT / 'originals').glob('*.png'): shutil.copyfile(f, self.comfy / 'input' / f.name)
    def snapshot(self, root): return {str(p.relative_to(root)): p.read_bytes() for p in Path(root).rglob('*') if p.is_file()}
    def run_import(self):
        import studio_import_v081 as imp
        return imp.import_hallway(self.P.root, self.T / 'studio', comfy_root=self.comfy, output_dir=self.P.media)
    def test_import_brings_cast_cut_and_memory_without_touching_source(self):
        before = self.snapshot(self.P.root)
        s, notes = self.run_import()
        self.assertEqual(self.snapshot(self.P.root), before, 'source project is read-only')
        x = s.summary()
        self.assertEqual(sorted(c['name'] for c in x['characters']), ['Grandpa', 'Presenter'])
        self.assertEqual([(c['shot'], c['in'], c['out']) for c in x['timeline']], [(1, 0, 124), (2, 36, 124)])
        self.assertEqual(x['movie_frames'], 212)
        self.assertTrue(all(t['status'] == 'ACCEPTED' and t['imported'] for sh in x['shots'] for t in sh['takes']))
        ev = [e for e in s.events() if e['kind'] == 'IMPORTED'][0]['payload']
        self.assertFalse(ev['source_modified']); self.assertIn('SUPERSEDED', json.dumps(ev['edit_history']))
        p = s.plan('Grandpa finishes his answer and the presenter smiles')
        self.assertEqual(p['shot'], 3)
        self.assertIn('Grandpa answers; the presenter listens', ' '.join(e['text'] for e in s.story(s.state(), before=3)))
        self.assertNotIn('Story so far', p['prompt'])
        st = s.state()
        self.assertTrue(all('IMPORTED_V0735' in st['refs'][r]['provenance'] or st['refs'][r]['provenance'].startswith('USER') for r in p['refs']))
        self.assertTrue(len(p['refs']) >= 4)
    def test_missing_footage_becomes_text_only_memory(self):
        (self.P.media / 'Director_H3_Duo01_Shadow_UNAPPROVED_00001-audio.mp4').unlink()
        s, notes = self.run_import()
        self.assertTrue(any('story context only' in n for n in notes), notes)
        x = s.summary(); self.assertEqual([c['shot'] for c in x['timeline']], [2])
        self.assertEqual([e['shot'] for e in x['story_so_far']], [1, 2])
        p = s.plan('Grandpa laughs'); self.assertEqual(p['shot'], 3)
        self.assertIn('The presenter opens the interview', ' '.join(e['text'] for e in s.story(s.state(), before=3)))
        self.assertNotIn('The presenter opens the interview', p['prompt'])
    def test_later_v0739_cut_and_takes_come_along(self):
        import director_v0739 as dv
        r = self.P.say('Continue the interview', generate=False) if 'generate' in dv.direct.__code__.co_varnames else self.P.say('Continue the interview')
        v = dv.active_variant(dv.state(self.P.root), 3)
        if v is None: self.skipTest('fixture produced no shot-3 variant')
        job, path = self.P.fake_take(3, self.P.root / 'director_v0739' / 'workflows' / v['workflow_file'])
        settle(path)
        self.P.say('sync') if False else dv.sync(self.P.root, self.P.saved, self.P.media, synthetic=True)
        s, notes = self.run_import()
        shots = {sh['shot']: sh for sh in s.summary()['shots']}
        self.assertIn(3, shots); self.assertEqual(shots[3]['takes'][0]['status'], 'CAPTURED')

if __name__ == '__main__':
    unittest.main()
