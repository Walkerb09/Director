import io, json, os, shutil, subprocess, sys, tempfile, unittest, importlib.util
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
import cv2, numpy as np
import studio_v080 as sv
import studio_media_v080 as m
import studio_qwen_v081 as q
import comfy_graph_v0739 as cg
import director_intent_v0739 as di
import variants as V
from studio_fixture import new_studio, deliver_take, EV

class Resp(io.BytesIO):
    def __enter__(s): return s
    def __exit__(s, *a): return False

def fake_comfy(video_nodes=True, loras=('identity_maya.safetensors',), sent=None):
    def op(req, timeout=0):
        url = req if isinstance(req, str) else req.full_url
        if '/object_info/' in url:
            node = url.rsplit('/', 1)[1]
            spec = {'MiniMaxH3ReferenceToVideo': {'input': {}},
                    'LoraLoaderModelOnly': {'input': {'required': {'lora_name': [list(loras)], 'strength_model': ['FLOAT']}}}}
            if video_nodes:
                spec.update({'LoadVideo': {'input': {'required': {'file': [[]]}}}, 'GetVideoComponents': {'input': {'required': {'video': ['VIDEO']}}},
                             'MiniMaxH3AddGuide': {'input': {'required': {'positive': ['CONDITIONING'], 'latent': ['LATENT'], 'frame_idx': ['INT']},
                                                             'optional': {'vae': ['VAE'], 'audio_vae': ['VAE'], 'image': ['IMAGE'], 'audio': ['AUDIO']}}}})
            return Resp(json.dumps({node: spec[node]} if node in spec else {}).encode())
        if sent is not None: sent.append(json.loads(req.data))
        return Resp(b'{"prompt_id":"p1","node_errors":{}}')
    return op

class MediaRobustness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory(); T = Path(cls.t.name)
        cls.base = V.person_base(T / 'base.mp4'); cls.T = T
    @classmethod
    def tearDownClass(cls): cls.t.cleanup()
    def test_exif_rotation_applied(self):
        j = V.exif_rotated_jpeg(self.T / 'phone.jpg'); im = m.load_image(j)
        self.assertEqual(im.shape[:2], (768, 512)); self.assertEqual(len(m.faces(im)), 1)
    def test_alpha_flattened_on_neutral_grey(self):
        self.assertEqual(m.load_image(V.alpha_png(self.T / 'a.png'))[5, 5].tolist(), [128, 128, 128])
    def test_greyscale_photo_becomes_refs(self):
        refs = m.person_refs_from_image(V.grey_jpeg(self.T / 'g.jpg'), self.T / 'o', 'g', kind='full')
        self.assertEqual(sorted(r['variant'] for r in refs), ['clean', 'raw'])
    def test_tiny_image_refused_with_reason(self):
        with self.assertRaisesRegex(ValueError, 'IMAGE_TOO_SMALL'): m.load_image(V.tiny_png(self.T / 't.png'))
    def test_rotated_phone_video_gives_upright_refs(self):
        refs = m.extract_person_refs(V.rotated_phone_video(self.base, self.T / 'r.mp4'), self.T / 'o2', 'p')
        full = next(r for r in refs if r['kind'] == 'full' and r['variant'] == 'raw')
        h, w = cv2.imread(full['path']).shape[:2]; self.assertGreater(h, w)
    def test_iphone_hevc_4k60_mov(self):
        v = V.hevc_4k_60_mov(self.base, self.T / 'i.mov')
        kinds = {(r['kind'], r['variant']) for r in m.extract_person_refs(v, self.T / 'o3', 'p')}
        self.assertTrue({('face', 'raw'), ('upper', 'raw'), ('full', 'raw')} <= kinds)
        clip = m.make_ref_clip(v, self.T / 'c.mp4'); meta = m.probe(clip['path'])
        self.assertLessEqual(max(meta['width'], meta['height']), 1344); self.assertAlmostEqual(meta['fps'], 24, places=1)
    def test_silent_vp9_webm(self):
        v = V.vp9_webm(self.base, self.T / 'p.webm')
        self.assertTrue(m.extract_person_refs(v, self.T / 'o4', 'p'))
        self.assertFalse(m.probe(m.make_ref_clip(v, self.T / 'c2.mp4')['path'])['audio'])
    def test_two_people_video_refused(self):
        with self.assertRaisesRegex(ValueError, 'SEVERAL_PEOPLE'): m.extract_person_refs(V.two_people_video(self.T / 'd.mp4'), self.T / 'o5', 'p')
    def test_location_video_clean_plates_first(self):
        plates = m.location_plates(V.location_video(self.T / 'loc.mp4'), self.T / 'o6', 'l')
        self.assertGreaterEqual(len(plates), 2); self.assertTrue(all(p['people_in_plate'] == 0 for p in plates))
    def test_isolation_keeps_subject_on_grey(self):
        im = m.load_image(ROOT / 'originals' / 'grandpa_original_full.png'); f = m.faces(im)[0]
        clean, info = m.isolate(im, f)
        self.assertTrue(0.1 < info['subject_fraction'] < 0.6)
        self.assertLess(np.abs(clean[2, 2].astype(int) - 128).max(), 6)            # corner = neutral grey backdrop
        x, y, w, h = f['box']; self.assertGreater(np.abs(clean[y + h // 2, x + w // 2].astype(int) - 128).max(), 10)  # face kept
    def test_optical_flow_sees_the_hidden_cut_and_still_cameras(self):
        fl = m.optical_flow(EV / 'TEST_take.mp4')
        self.assertEqual(int(np.argmax(fl['local'])), 101)
        duo = m.optical_flow(EV / 'Duo01_take.mp4')
        self.assertLess(max(np.hypot(*v) for v in duo['global']), 0.3)            # locked-off camera

class EmotionCoverage(unittest.TestCase):
    def test_38_emotions_and_no_false_positives(self):
        self.assertGreaterEqual(len(di.EMOTIONS), 38)
        for t in ['she walks down the stairs', 'the woman in a blue scarf walks in', 'camera focused on her',
                  'hopefully the light stays the same', 'that was awesome', 'a wonderful hallway', 'he relies on her']:
            self.assertIsNone(di.interpret(t, {})['emotion'], t)
        for t, e in [('I think she is angry', 'angry'), ('she gets nervous, then smiles', 'nervous'), ('he is relieved', 'relieved'),
                     ('she rolls her eyes', 'annoyed'), ('he looks at her lovingly', 'loving'), ('she smirks', 'smirk'),
                     ('he looks guilty', 'guilty'), ('heartbroken', 'heartbroken'), ('they are bored', 'bored')]:
            self.assertEqual(di.interpret(t, {})['emotion'], e, t)
    def test_every_ui_chip_maps_to_its_emotion(self):
        os.environ.setdefault('AIOHTTP_NO_EXTENSIONS', '1')
        try: import studio_routes_v080 as r
        except ImportError: self.skipTest('aiohttp not installed')
        for k, w in r.EMOTION_WORDS.items(): self.assertEqual(di.interpret('make Maya ' + w, {})['emotion'], k)

class StudioV081(unittest.TestCase):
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
    def refs_of(self, p): st = self.s.state(); return [st['refs'][r] for r in p['refs']]

    def test_raw_refs_in_same_place_clean_refs_elsewhere(self):
        p = self.s.plan('grandpa laughs at what she said')
        by = {}
        for r in self.refs_of(p): by.setdefault((r['owner'], r['kind']), r['variant'])     # V0.9.80 the first of each (a face crop can follow)
        self.assertEqual(by[(self.ids['Maya'], 'face')], 'raw', 'Maya was filmed in this hallway: her original face photo')
        self.assertEqual(by[(self.ids['Maya'], 'full')], 'clean', 'V0.9.45: never an uncut full-body photo with a place (H3 landed on it)')
        self.assertEqual(by[(self.ids['Grandpa'], 'full')], 'clean', 'Grandpa was photographed in a grey studio')
        self.assertIn('grey backdrop', p['prompt']); self.assertTrue(any('isolated' in w or 'cut-out' in w for w in p['ref_choice']))
    def test_other_place_flips_the_choice(self):
        sid = self.s.add_location('Studio', V.studio_location_image(self.t / 'studio.png'), attest_original=True)
        p = self.s.plan('Maya walks in', location=sid)
        by = {(r['owner'], r['kind']): r['variant'] for r in self.refs_of(p)}
        self.assertEqual(by[(self.ids['Maya'], 'full')], 'clean')
    def test_clean_refs_setting(self):
        self.s.setting(clean_refs='never'); p = self.s.plan('grandpa laughs')
        self.assertTrue(all(r.get('variant', 'raw') == 'raw' for r in self.refs_of(p)))
        self.s.setting(clean_refs='always'); p = self.s.plan('another take', mode='retake')
        self.assertTrue(all(r.get('variant') == 'clean' for r in self.refs_of(p) if r['kind'] in ('upper', 'full')))
    def test_nine_ref_cap_and_two_people_cap(self):
        p = self.s.plan('Maya and Grandpa look at each other'); self.assertLessEqual(len(p['refs']), 9)
        self.s.add_character('Lucia', pronoun='she'); self.s.add_media('char_lucia', ROOT / 'originals' / 'hallway_original_presenter_face.png', attest_original=True)
        q3 = self.s.plan('Maya, Grandpa and Lucia walk together')
        self.assertEqual(q3['action'], 'QUESTION'); self.assertIn('at most two', q3['question'])
    def test_same_plate_for_consistency_and_new_angle_plate(self):
        lid = self.s.add_location('Corridor', V.location_video(self.t / 'loc.mp4'), attest_original=True)
        a = self.s.plan('Maya walks towards the camera', location=lid); deliver_take(self.s, a, 'Duo01_take.mp4'); self.s.sync()
        b = self.s.plan('Maya smiles', mode='next')
        plate = lambda p: next(r for r in p['refs'] if self.s.state()['refs'][r]['kind'] == 'location')
        self.assertEqual(plate(a), plate(b)); self.assertTrue(any('same background plate' in w for w in b['ref_choice']))
        deliver_take(self.s, b, 'Shot02_take.mp4'); self.s.sync()
        c = self.s.plan('another angle on Maya', mode='next'); self.assertNotEqual(plate(c), plate(b))
        self.assertIn(lid, [self.s.state()['refs'][v]['owner'] for v in c['videos']] + [lid])
    def test_reference_clips_in_graph_and_api(self):
        p = self.s.plan('The woman walks towards the camera'); self.assertEqual(len(p['videos']), 1)
        g, api = self.s.api_prompt(p['shot'], p['take'])
        types = {v['class_type'] for v in api.values()}; self.assertTrue({'LoadVideo', 'GetVideoComponents'} <= types)
        self.assertIn('ref_videos.ref_video_0', api['136']['inputs']); self.assertNotIn('ref_video_audios.ref_video_audio_0', api['136']['inputs'])
        self.s.setting(voice_refs=True); p2 = self.s.plan('another take', mode='retake')
        self.assertIn('ref_video_audios.ref_video_audio_0', self.s.api_prompt(p2['shot'], p2['take'])[1]['136']['inputs'])
        self.s.setting(video_refs='off'); p3 = self.s.plan('another take', mode='retake'); self.assertEqual(p3['videos'], [])
    def test_generate_falls_back_to_stills_when_no_video_nodes(self):
        p = self.s.plan('The woman walks towards the camera'); sent = []
        self.s.generate(p['shot'], p['take'], opener=fake_comfy(video_nodes=False, sent=sent))
        self.assertIn('still references only', self.s.last_note)
        types = {v['class_type'] for v in sent[0]['prompt'].values()}; self.assertNotIn('LoadVideo', types)
        newest = self.s.state()['shots'][1]['plans'][-1]; self.assertEqual(newest['mode'], 'fallback')
        sent2 = []; p2 = self.s.plan('another take', mode='retake')
        self.s.generate(p2['shot'], p2['take'], opener=fake_comfy(video_nodes=True, sent=sent2))
        self.assertIn('LoadVideo', {v['class_type'] for v in sent2[0]['prompt'].values()})
    def test_take_with_wrong_clip_not_ingested(self):
        p = self.s.plan('The woman walks towards the camera')
        deliver_take(self.s, p, 'Duo01_take.mp4', tamper=lambda api: [v['inputs'].__setitem__('file', 'director_studio/other.mp4') for v in api.values() if v['class_type'] == 'LoadVideo'])
        self.assertTrue(any('differ from the plan' in n for n in self.s.sync()))
    def test_failed_analysis_is_retried_not_skipped_forever(self):
        p = self.s.plan('The woman walks towards the camera'); deliver_take(self.s, p, 'Duo01_take.mp4')
        real = m.analyze_take
        def boom(*a, **k): raise RuntimeError('ffmpeg hiccup')
        try:
            sv.media.analyze_take = boom
            n1 = self.s.sync(); self.assertTrue(any('retried automatically' in n for n in n1), n1)
            t = self.s.state()['shots'][1]['takes'][0]
            self.assertIsNone(t['analysis']); self.assertIn('ffmpeg hiccup', t['analysis_error'])
            self.assertEqual(self.s.timeline(), [])
            self.assertEqual(self.s.sync(), [], 'same failure is not re-announced every poll')
        finally:
            sv.media.analyze_take = real
        n3 = self.s.sync(); self.assertTrue(any('measured after a retry' in n for n in n3), n3)
        self.assertEqual([c['shot'] for c in self.s.timeline()], [1])
        self.assertTrue(self.s.summary()['shots'][0]['takes'][0]['measured'])
    def test_crash_between_capture_and_analysis_recovers(self):
        p = self.s.plan('The woman walks towards the camera'); f = deliver_take(self.s, p, 'Duo01_take.mp4')
        meta = m.probe(f)
        self.s._append('TAKE_CAPTURED', {'shot': 1, 'take': 1, 'file': f.name, 'sha256': m.sha256(f), 'frames': meta.get('frames'),
                       'fps': meta.get('fps'), 'audio': True, 'provenance': 'EMBEDDED_PROMPT_AND_SEED_MATCH_PLAN', 'approved': False})
        (self.s.root / 'analysis' / 'junk.partial').write_text('{"half')            # leftover from the crash
        notes = self.s.sync(); self.assertTrue(any('measured after a retry' in n for n in notes), notes)
        self.assertEqual(len(self.s.timeline()), 1)
    def test_missing_or_changed_take_file_reported_once(self):
        p = self.s.plan('The woman walks towards the camera'); f = deliver_take(self.s, p, 'Duo01_take.mp4')
        real = m.analyze_take
        try:
            sv.media.analyze_take = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('x'))
            self.s.sync()
        finally:
            sv.media.analyze_take = real
        f.write_bytes(f.read_bytes() + b'0')
        n1 = self.s.sync(); self.assertTrue(any('changed after capture' in n for n in n1)); self.assertEqual(self.s.sync(), [])
        f.unlink(); n2 = self.s.sync(); self.assertTrue(any('missing' in n for n in n2)); self.assertEqual(self.s.sync(), [])
    def test_refused_take_reported_once_not_every_poll(self):
        p = self.s.plan('The woman walks towards the camera')
        deliver_take(self.s, p, 'Duo01_take.mp4', tamper=lambda api: api['129']['inputs'].__setitem__('noise_seed', 1))
        first = self.s.sync(); self.assertTrue(any('does not match' in n for n in first))
        self.assertFalse(any('re-edited' in n for n in first))
        self.assertEqual(self.s.sync(), [])
    def test_loras(self):
        self.s.setting(loras=[{'name': 'identity_maya.safetensors', 'strength': 0.7, 'scope': self.ids['Maya'], 'trigger': 'mayaxyz woman'}])
        p = self.s.plan('Maya walks in'); self.assertEqual([l['name'] for l in p['loras']], ['identity_maya.safetensors'])
        self.assertTrue(p['prompt'].startswith('mayaxyz woman.'))
        g, api = self.s.api_prompt(p['shot'], p['take'])
        lora = next(k for k, v in api.items() if v['class_type'] == 'LoraLoaderModelOnly')
        self.assertEqual(api['124']['inputs']['model'], [lora, 0]); self.assertEqual(api['126']['inputs']['model'], [lora, 0])
        q2 = self.s.plan('grandpa alone looks out the window', mode='next')
        self.assertEqual(q2['loras'], [], 'scoped LoRA only applies to shots with Maya')
        with self.assertRaisesRegex(sv.StudioError, 'LORA_FILE_NOT_FOUND'):
            self.s.generate(p['shot'], p['take'], opener=fake_comfy(loras=('other.safetensors',)))
        with self.assertRaisesRegex(sv.StudioError, 'LORA_NAME'): self.s.setting(loras=[{'name': '../../etc/passwd'}])
    def _three(self):
        for text, src in (('The woman walks towards the camera', 'Duo01_take.mp4'), ('grandpa laughs', 'Shot02_take.mp4'), ('they look at each other', 'Duo01_take.mp4')):
            p = self.s.plan(text, mode='next'); deliver_take(self.s, p, src)
        self.s.sync()
    def test_take_checks_people_count_and_background(self):
        p = self.s.plan('The woman walks towards the camera'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        checks = self.s.state()['shots'][1]['takes'][0]['analysis']['checks']
        self.assertTrue(any(c.startswith('PEOPLE_COUNT') for c in checks))
        self.assertFalse(any(c.startswith('BACKGROUND_DRIFT') for c in checks), 'same hallway: no drift')
        sid = self.s.add_location('Studio', V.studio_location_image(self.t / 'studio.png'), attest_original=True)
        p2 = self.s.plan('Maya and Grandpa talk', location=sid, mode='next'); deliver_take(self.s, p2, 'Shot02_take.mp4'); self.s.sync()
        self.assertTrue(any(c.startswith('BACKGROUND_DRIFT') for c in self.s.state()['shots'][2]['takes'][0]['analysis']['checks']))
    def test_flow_features_in_decisions(self):
        self._three(); tl = self.s.timeline(keep_decisions=True)
        dec = tl[1]['decision']; self.assertEqual(set(next(iter(dec['features'].values()))), set(sv.FEATURES))
        self.assertIn('strongest reasons', tl[1]['why'])
    def test_learns_from_nudges_and_forgets_on_undo(self):
        self._three(); auto_in = self.s.timeline()[1]['in']
        self.assertEqual(self.s.taste()['corrections'], 0)
        self.s.set_trim(2, 1, auto_in + 12, 124)
        t1 = self.s.taste(); self.assertEqual(t1['corrections'], 1); self.assertNotEqual(t1['weights'], sv.DEFAULT_W)
        self.assertGreater(t1['pace_target'], 18)
        self.assertTrue((self.s.root.parent / '_taste' / f'{self.s.slug}.json').is_file())
        self.s.undo(); self.assertEqual(self.s.taste()['corrections'], 0)
        self.s.set_trim(2, 1, auto_in + 12, 124)
        other = sv.Studio.create(self.t / 'proj2', 'Second Film', comfy_root=self.t / 'ComfyUI')
        self.assertEqual(other.taste()['prior_corrections_from_other_projects'], 1)
        self.s.setting(learn=False); self.assertEqual(self.s.taste()['corrections'], 0)
    def test_learned_weights_bounded(self):
        prefs = [({k: 0.0 for k in sv.FEATURES} | {'speech': 1.0}, {k: 0.0 for k in sv.FEATURES} | {'match': 1.0})] * 200
        w = sv.learn_taste(sv.DEFAULT_W, prefs)
        self.assertAlmostEqual(sum(w.values()), 1.0, places=3)
        for k in sv.FEATURES: self.assertLessEqual(w[k], 3 * sv.DEFAULT_W[k] / (1 - 0.5) + 1e-6)
    def test_lessons_from_rejections_reach_the_next_prompt(self):
        p = self.s.plan('The woman walks towards the camera'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        self.s.review(1, 1, 'REJECTED', 'she looks too stiff')
        nxt = self.s.plan('Maya smiles', mode='next'); self.assertIn('too stiff', nxt['prompt'])
        other = self.s.plan('grandpa alone looks out the window', mode='next'); self.assertNotIn('too stiff', other['prompt'])
        self.s.clear_lessons(); self.assertNotIn('too stiff', self.s.plan('Maya waves', mode='next')['prompt'])
    def test_colour_match_render(self):
        self._three(); r = self.s.render(); self.assertTrue(Path(r['path']).is_file())
        self.s.setting(match_color=False); self.assertTrue(Path(self.s.render()['path']).is_file())
        g = sv.color_grade({'mean_bgr': [120, 120, 120], 'std_bgr': [50, 50, 50]}, {'mean_bgr': [60, 60, 60], 'std_bgr': [20, 20, 20]})
        self.assertTrue(all(0.85 <= x <= 1.15 for x in g['gain'])); self.assertTrue(all(-20 <= x <= 20 for x in g['offset']))
        self.assertIsNone(sv.color_grade({'mean_bgr': [100] * 3, 'std_bgr': [40] * 3}, {'mean_bgr': [100.5] * 3, 'std_bgr': [40.2] * 3}))
    def test_place_named_in_text_switches_location(self):
        sid = self.s.add_location('Studio', V.studio_location_image(self.t / 'studio.png'), attest_original=True)
        p = self.s.plan('Maya walks into the studio')
        self.assertEqual(p['location'], sid)
        plate = next(r for r in p['refs'] if self.s.state()['refs'][r]['kind'] == 'location')
        self.assertEqual(self.s.state()['refs'][plate]['owner'], sid)
        q2 = self.s.plan('she smiles', mode='next'); self.assertEqual(q2['location'], sid, 'stays in the place until another is named')
        q3 = self.s.plan('back in the hallway, Maya waves', mode='next'); self.assertEqual(q3['location'], 'loc_hallway')
    def test_location_only_shot(self):
        st = sv.Studio.create(self.t / 'land', 'Empty Places', comfy_root=self.t / 'ComfyUI')
        st.add_location('Hall', ROOT / 'originals' / 'hallway_original_opening_full.png', attest_original=True)
        p = st.plan('slow push in down the empty hallway'); self.assertIn('No people in this shot', p['prompt']); self.assertEqual(p['cast'], [])

class QwenBridge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); t = Path(self.tmp.name)
        os.environ['DIRECTOR_SAVED_ROOT'] = str(t / 'qwen_queue')
        self.s, self.comfy = new_studio(t); self.t = t
    def test_takes_become_v066_jobs_the_real_dispatcher_and_observer_accept(self):
        p = self.s.plan('The woman walks towards the camera'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        job = self.s.state()['shots'][1]['takes'][0]['qwen_job']; self.assertRegex(job, r'^[0-9a-f]{24}$')
        prof, mapping = self.s.qwen_profiles(); self.assertEqual(set(mapping.values()), set(self.s.state()['characters']))
        r = subprocess.run([sys.executable, str(ROOT / 'qwen' / 'director_idle_dispatcher_v0751.py'), '--root', str(self.t / 'qwen_queue'),
                            '--profiles-dir', str(prof.parent)], capture_output=True, text=True)
        self.assertIn('V075_CANDIDATE ' + job, r.stdout); self.assertIn('V075_DRY_RUN_ONLY_NO_GPU_NO_WRITES', r.stdout)
        spec = importlib.util.spec_from_file_location('v0722', ROOT / 'reference' / 'qwen_chain' / 'profiled_observer_v0722.py')
        v = importlib.util.module_from_spec(spec); spec.loader.exec_module(v)
        v.validate_profile(json.loads(prof.read_text()))
        v.validate_job(Path(self.t / 'qwen_queue' / 'jobs' / f'{job}.json'), json.loads(prof.read_text()), root=self.comfy / 'output')
    def test_job_id_identical_to_v066_capture_node_formula(self):
        f = EV / 'Duo01_take.mp4'; dst = self.comfy / 'output' / 'x_00001-audio.mp4'; shutil.copyfile(f, dst)
        jid = q.enqueue_take(dst, self.t / 'qq')
        token = {'source_video_path': str(dst.resolve()), 'source_sha256': q.sha(dst), 'source_class': 'H3_GENERATED_OBSERVATION_ONLY', 'samples': 8}
        import hashlib; self.assertEqual(jid, hashlib.sha256(json.dumps(token, sort_keys=True).encode()).hexdigest()[:24])
        self.assertEqual(q.enqueue_take(dst, self.t / 'qq'), jid)          # idempotent
    def test_hints_and_status(self):
        p = self.s.plan('The woman walks towards the camera'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        job = self.s.state()['shots'][1]['takes'][0]['qwen_job']
        self.assertEqual(self.s.qwen_status()['1:1']['state'], 'QUEUED')
        rep = json.loads((ROOT.parent / 'x' / 'evidence' / 'director_postshot_v074 (1).json').read_text()) if (ROOT.parent / 'x').is_dir() else \
              {'candidate_cut_barriers': [{'frame': 101}], 'observed_candidate_segments': [{'frames': [0, 100], 'sample_agreement_candidates': {'cast': {'MAYA': 'YES', 'GRANDPA': 'NO'}, 'microphone_visible': 'YES'}}]}
        rep = json.loads(json.dumps(rep).replace('PRESENTER', 'MAYA'))
        d = self.t / 'qwen_queue' / 'results' / job; d.mkdir(parents=True); (d / 'director_postshot_v074.json').write_text(json.dumps(rep))
        hs = self.s.qwen_status()['1:1']['hints']
        self.assertTrue(any('possible cut at F101' in h for h in hs)); self.assertTrue(any('Maya' in h and 'unverified' in h for h in hs))
    def test_run_once_single_instance(self):
        class P:
            def __init__(s, *a, **k): s.args = a
            def poll(s): return None
        self.assertEqual(self.s.run_qwen(popen=P), 'STARTED'); self.assertEqual(self.s.run_qwen(popen=P), 'ALREADY_RUNNING')
    def test_qwen_off_queues_nothing(self):
        self.s.setting(qwen='off'); p = self.s.plan('The woman walks towards the camera'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        self.assertIsNone(self.s.state()['shots'][1]['takes'][0].get('qwen_job'))

if __name__ == '__main__':
    unittest.main()
