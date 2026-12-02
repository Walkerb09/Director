import io, json, shutil, sqlite3, struct, subprocess, sys, tempfile, unittest, zlib
from contextlib import closing
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
import studio_v080 as sv
import studio_media_v080 as media
import studio_intent_v080 as si
import comfy_graph_v0739 as cg
from studio_fixture import new_studio, deliver_take, person_video, EV

CAST = [{'id': 'm', 'name': 'Maya', 'pronoun': 'she', 'descriptors': ['the woman', 'presenter']},
        {'id': 'g', 'name': 'Grandpa', 'pronoun': 'he', 'descriptors': ['old man']}]

class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test = media.analyze_take(EV / 'TEST_take.mp4')
        cls.duo = media.analyze_take(EV / 'Duo01_take.mp4')
        cls.s2 = media.analyze_take(EV / 'Shot02_take.mp4')
    def test_hidden_cut_found_exactly_where_v074_saw_it(self):
        self.assertEqual([c['frame'] for c in self.test['candidate_cuts']], [101])
    def test_no_false_cuts_on_real_continuous_takes(self):
        self.assertEqual(self.duo['candidate_cuts'], []); self.assertEqual(self.s2['candidate_cuts'], [])
    def test_two_people_left_and_right_in_duo(self):
        es = self.duo['end_state']
        self.assertEqual(es['face_count_mode'], 2)
        self.assertLess(es['face_positions_left_to_right'][0], 0.5); self.assertGreater(es['face_positions_left_to_right'][1], 0.5)
    def test_measurement_only_authority(self):
        self.assertEqual(self.duo['authority'], 'MEASUREMENT_ONLY_NOT_STORY_TRUTH')
    def test_person_video_reference_extraction(self):
        with tempfile.TemporaryDirectory() as t:
            v = person_video(Path(t) / 'p.mp4')
            refs = media.extract_person_refs(v, Path(t) / 'o', 'x')
            kinds = [r['kind'] for r in refs]
            self.assertIn('face', kinds); self.assertIn('upper', kinds); self.assertIn('full', kinds)
            for r in refs: self.assertTrue(Path(r['path']).is_file())
            clip = media.make_ref_clip(v, Path(t) / 'c.mp4')
            self.assertLessEqual(clip['seconds'], 5.0)
            self.assertAlmostEqual(media.probe(clip['path'])['fps'], 24.0, places=2)

class IntentTests(unittest.TestCase):
    def t(self, text, **k): return si.interpret(text, CAST, **k)
    def test_simple_prompt_resolves_descriptor(self):
        d = self.t('The woman walks towards the camera'); self.assertEqual(d['cast'], ['m']); self.assertTrue(d['has_motion'])
    def test_pronoun_subject(self):
        d = self.t('make him laugh a lot'); self.assertEqual(d['subject'], 'g'); self.assertEqual(d['intensity'], 'strong')
    def test_group(self):
        self.assertEqual(sorted(self.t('they walk together', previous_cast=['m', 'g'])['cast']), ['g', 'm'])
    def test_names_in_dialogue_are_not_cast(self):
        d = self.t('she says "hi grandpa"'); self.assertEqual(d['cast'], ['m']); self.assertEqual(d['dialogue'][0]['speaker'], 'm')
    def test_ambiguity_asks(self):
        two = [{'id': 'a', 'name': 'Ana', 'pronoun': 'she'}, {'id': 'b', 'name': 'Lucia', 'pronoun': 'she'}]
        self.assertTrue(si.interpret('the woman sits down', two)['question'])
        self.assertEqual(si.interpret('Ana sits down', two)['cast'], ['a'])
    def test_no_one_named_keeps_previous_cast(self):
        self.assertEqual(self.t('keep going', previous_cast=['g'])['cast'], ['g'])
    def test_close_up_subject(self):
        d = self.t('close-up on the old man'); self.assertEqual(d['framing'], 'close_up'); self.assertEqual(d['framing_subject'], 'g')

def png_with_text(path, key):
    raw = b''.join(b'\x00' + b'\x00\x00\x00' * 4 for _ in range(4))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 4, 4, 8, 2, 0, 0, 0)) +
                     chunk(b'tEXt', key.encode() + b'\x00{"1":{}}') + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
    return path

class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpc = tempfile.TemporaryDirectory()
        cls.base_s, _ = new_studio(cls.tmpc.name)
    @classmethod
    def tearDownClass(cls): cls.tmpc.cleanup()
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        shutil.copytree(Path(self.tmpc.name), t, dirs_exist_ok=True)
        self.s = sv.Studio(t / 'proj', t / 'ComfyUI')
        self.ids = {c['name']: c['id'] for c in self.s.state()['characters'].values()}

    # provenance gate
    def test_gate_requires_attestation(self):
        with self.assertRaisesRegex(sv.StudioError, 'CONFIRM'): self.s.add_media(self.ids['Maya'], ROOT / 'originals' / 'grandpa_original_face.png')
    def test_gate_refuses_generated_video_metadata(self):
        with self.assertRaisesRegex(sv.StudioError, 'GENERATION_METADATA'): self.s.add_media(self.ids['Maya'], EV / 'Duo01_take.mp4', attest_original=True)
    def test_gate_refuses_png_with_comfy_metadata(self):
        p = png_with_text(Path(self.tmp.name) / 'gen.png', 'prompt')
        with self.assertRaisesRegex(sv.StudioError, 'PNG_GENERATION_METADATA'): self.s.add_media(self.ids['Maya'], p, attest_original=True)
    def test_gate_refuses_files_in_comfy_output_and_known_takes(self):
        p = self.s.plan('The woman walks towards the camera'); f = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        with self.assertRaisesRegex(sv.StudioError, 'COMFYUI_OUTPUT'): self.s.add_media(self.ids['Maya'], f, attest_original=True)
        copy = Path(self.tmp.name) / 'copy.mp4'; subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(f), '-map_metadata', '-1', '-c', 'copy', str(copy)], check=True)
        stripped = Path(self.tmp.name) / 'same.mp4'; shutil.copyfile(f, stripped)
        with self.assertRaisesRegex(sv.StudioError, 'GENERATED_TAKE|GENERATION_METADATA'): self.s.add_media(self.ids['Maya'], stripped, attest_original=True)
    def test_video_upload_made_face_upper_full_and_clip(self):
        kinds = sorted({r['kind'] for r in self.s.state()['refs'].values() if r['owner'] == self.ids['Maya']})
        self.assertEqual(kinds, ['face', 'full', 'ref_clip', 'upper'])
        for r in self.s.state()['refs'].values():
            self.assertTrue((self.s.input_dir / r['input_name']).is_file())

    # planning
    def test_simple_prompt_plan(self):
        p = self.s.plan('The woman walks towards the camera')
        st = self.s.state()
        self.assertEqual(p['cast'], [self.ids['Maya']])
        owners = {st['refs'][r]['owner'] for r in p['refs']}
        self.assertEqual(owners, {self.ids['Maya'], 'loc_hallway'})
        self.assertEqual(st['refs'][p['refs'][0]]['kind'], 'location')
        self.assertIn('Action: The woman walks towards the camera.', p['prompt'])          # never quoted (quotes read as speech/text)
        self.assertIn('Only Maya appears', p['prompt'])
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text())
        self.assertNotIn('DirectorV066SavedShotShadowQueue', {n['type'] for n in g['nodes']})
        self.assertFalse(any('widgets_values_named' in n for n in g['nodes']))
        shas = {st['refs'][r]['input_name']: st['refs'][r]['sha256'] for r in p['refs']}
        vids = {st['refs'][r]['input_name']: st['refs'][r]['sha256'] for r in p['videos']}
        self.assertEqual(len(vids), 1, 'Maya came from a video, so her original 5 s clip is a reference video')
        cg.validate_director_graph(g, shas, require_capture=False, videos=vids)
        api = cg.to_api_prompt(g, shas)
        self.assertEqual(sum(1 for v in api.values() if v['class_type'] == 'LoadImage'), len(p['refs']))
    def test_two_person_shot_respects_nine_ref_cap(self):
        p = self.s.plan('grandpa laughs at what she said'); self.assertLessEqual(len(p['refs']), 9)
        owners = {self.s.state()['refs'][r]['owner'] for r in p['refs']}
        self.assertTrue({self.ids['Maya'], self.ids['Grandpa']} <= owners)
    def test_revise_then_next_then_retake(self):
        a = self.s.plan('The woman walks towards the camera'); b = self.s.plan('make her smile a little')
        self.assertEqual((b['shot'], b['mode'], b['cast']), (1, 'revise', a['cast']))
        self.assertIn('smile', b['prompt']); self.assertIn('walks towards the camera', b['prompt'])
        deliver_take(self.s, b, 'Duo01_take.mp4'); self.s.sync()
        c = self.s.plan('grandpa answers'); self.assertEqual((c['shot'], c['mode']), (2, 'next'))
        d = self.s.plan('another take', mode='retake'); self.assertEqual((d['shot'], d['take']), (2, 2)); self.assertNotEqual(d['seed'], c['seed'])
    def test_question_when_ambiguous_and_refusal(self):
        self.s.add_character('Lucia', pronoun='she')
        q = self.s.plan('the girl sits down'); self.assertEqual(q['action'], 'QUESTION')
        self.assertEqual(self.s.plan('the woman sits down')['cast'], [self.ids['Maya']])  # explicit nickname wins
        r = self.s.plan('Maya smiles, use the last frame of shot 1 as the reference')
        self.assertTrue(r['refused']); self.assertNotIn('last frame of shot 1', r['prompt'])
    def test_missing_refs_reported(self):
        self.s.add_character('Lucia', pronoun='she')
        p = self.s.plan('Lucia walks in'); self.assertEqual(p['missing_refs_for'], ['Lucia'])

    # generation + intake
    def test_generate_posts_exact_api(self):
        p = self.s.plan('The woman walks towards the camera'); sent = {}
        class R(io.BytesIO):
            def __enter__(s): return s
            def __exit__(s, *a): return False
        def op(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if '/object_info/' in url:
                node = url.rsplit('/', 1)[1]
                spec = {'LoadVideo': {'input': {'required': {'file': [[]]}}}, 'GetVideoComponents': {'input': {'required': {'video': ['VIDEO']}}}}
                return R(json.dumps({node: spec.get(node, {'input': {}})}).encode())
            sent['b'] = json.loads(req.data); return R(b'{"prompt_id":"x","node_errors":{}}')
        self.assertEqual(self.s.generate(p['shot'], p['take'], opener=op), 'x')
        g, api = self.s.api_prompt(p['shot'], p['take']); self.assertEqual(sent['b']['prompt'], api)
    def test_generate_refuses_changed_reference(self):
        p = self.s.plan('The woman walks towards the camera')
        f = self.s.input_dir / self.s.state()['refs'][p['refs'][1]]['input_name']; f.write_bytes(f.read_bytes() + b'x')
        with self.assertRaisesRegex(sv.StudioError, 'CHANGED'): self.s.api_prompt(p['shot'], p['take'])
    def test_sync_ingests_only_matching_takes(self):
        p = self.s.plan('The woman walks towards the camera')
        deliver_take(self.s, p, 'Duo01_take.mp4', tamper=lambda api: api['129']['inputs'].__setitem__('noise_seed', 1))
        notes = self.s.sync(); self.assertTrue(any('does not match' in n for n in notes)); self.assertFalse(self.s.state()['shots'][1]['takes'])
    def test_sync_refuses_take_with_video_refs(self):
        p = self.s.plan('The woman walks towards the camera')
        deliver_take(self.s, p, 'Duo01_take.mp4', tamper=lambda api: api['136']['inputs'].__setitem__('ref_videos.ref_video_0', ['9', 0]))
        notes = self.s.sync(); self.assertTrue(any('video/audio' in n for n in notes))
    def test_hidden_cut_take_uses_clean_part(self):
        p = self.s.plan('The woman walks towards the camera'); deliver_take(self.s, p, 'TEST_take.mp4')
        notes = self.s.sync(); self.assertTrue(any('hidden cut at F101' in n for n in notes))
        tl = self.s.timeline(); self.assertLessEqual(tl[0]['out'], 101)

    # editing
    def _three(self):
        out = []
        for text, src in (('The woman walks towards the camera', 'Duo01_take.mp4'), ('grandpa laughs', 'Shot02_take.mp4'), ('they look at each other', 'Duo01_take.mp4')):
            p = self.s.plan(text, mode='next'); deliver_take(self.s, p, src); out.append(p)
        self.s.sync(); return out
    def test_auto_edit_builds_movie_and_cuts_at_plausible_points(self):
        self._three(); tl = self.s.timeline()
        self.assertEqual([c['shot'] for c in tl], [1, 2, 3])
        self.assertEqual((tl[0]['in'], tl[0]['out']), (0, 124), 'outgoing tail is never trimmed just for being quiet')
        self.assertTrue(18 <= tl[1]['in'] <= 60, tl[1])
        self.assertTrue(all(c['why'] for c in tl))
    def test_jump_cut_warning_same_framing(self):
        self._three(); tl = self.s.timeline()
        self.assertTrue(any('JUMP_CUT' in w for w in tl[2]['warnings']), tl[2]['warnings'])
    def test_review_trim_exclude_order_undo(self):
        self._three()
        self.s.review(2, 1, 'REJECTED', 'stiff'); self.assertEqual([c['shot'] for c in self.s.timeline()], [1, 3])
        self.s.undo(); self.assertEqual([c['shot'] for c in self.s.timeline()], [1, 2, 3])
        self.s.set_trim(2, 1, 40, 110); c = self.s.timeline()[1]; self.assertEqual((c['in'], c['out'], c['basis']), (40, 110, 'HUMAN'))
        self.s.exclude(3); self.assertEqual(len(self.s.timeline()), 2); self.s.exclude(3, on=False)
        self.s.reorder([2, 1, 3]); self.assertEqual([c['shot'] for c in self.s.timeline()], [2, 1, 3])
        with self.assertRaisesRegex(sv.StudioError, 'TRIM'): self.s.set_trim(2, 1, 100, 105)
    def test_auto_edit_off_uses_only_kept_takes(self):
        self._three(); self.s.setting(auto_edit=False); self.assertEqual(self.s.timeline(), [])
        self.s.review(1, 1, 'ACCEPTED'); self.assertEqual([c['shot'] for c in self.s.timeline()], [1])
    def test_render_movie(self):
        self._three(); r = self.s.render()
        self.assertEqual(r['frames'], sum(c['out'] - c['in'] for c in r['timeline']))
        self.assertTrue(Path(r['path']).is_file())
        with self.assertRaisesRegex(sv.StudioError, 'GENERATED'):
            cp = Path(self.tmp.name) / 'movie_copy.mp4'; shutil.copyfile(r['path'], cp)
            self.s.add_media(self.ids['Maya'], cp, attest_original=True)
    def test_ledger_tamper_detected(self):
        with closing(sqlite3.connect(self.s.db)) as c:
            c.execute("UPDATE events SET payload=replace(payload,'Maya','Mara') WHERE kind='CHARACTER_ADDED'"); c.commit()
        with self.assertRaisesRegex(sv.StudioError, 'INTEGRITY'): self.s.state()

class GraphBuildTests(unittest.TestCase):
    def test_ref_counts(self):
        for n in range(1, 10):
            g = sv.build_graph([f'director_studio/x/r{i}.png' for i in range(n)], 'p' * 60, 5, 'Studio_x_S01_T01')
            cg.validate_director_graph(g, {f'director_studio/x/r{i}.png': '0' * 64 for i in range(n)}, require_capture=False)
        with self.assertRaises(sv.StudioError): sv.build_graph(['a'] * 10, 'p' * 60, 5, 'x')

if __name__ == '__main__':
    unittest.main()
