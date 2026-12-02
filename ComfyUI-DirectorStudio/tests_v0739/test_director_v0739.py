import json, hashlib, io, sqlite3, sys, tempfile, unittest, copy
from contextlib import closing
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
from fixture import Project
import comfy_graph_v0739 as cg
import director_intent_v0739 as di
import director_v0739 as dv
import director_project_v0735 as base
import director_project_progress_v0739 as life
import director_project_progress_v0736 as life36
from director_shot2_preflight import ORIGINALS

TRUTH = ROOT / 'reference' / 'live_vast_truth'
DELIVERED_SHOT3 = ROOT / 'reference' / 'Director_H3_Hallway_Shot03_Continuation_CANDIDATE.json'
LIVE_F36 = ROOT / 'reference' / 'live_vast_truth' / 'Director_LiveAutoEdit_F36_fromVast_REVIEW_ONLY.mp4'

def wf(name): return json.loads((TRUTH / name).read_text())

class GraphTests(unittest.TestCase):
    def test_converter_matches_live_vast_api_exactly(self):
        for w, a in (('Director_H3_Hallway_DuoTake01_SHADOW.json', 'Duo01_live_api_prompt.json'),
                     ('Director_H3_Hallway_Shot02_GrandpaAnswer_SHADOW.json', 'Shot02_live_api_prompt.json')):
            self.assertEqual(cg.to_api_prompt(wf(w), ORIGINALS), json.loads((TRUTH / a).read_text()))
    def test_live_dynamic_and_vhs_inputs_kept(self):
        api = cg.to_api_prompt(wf('Director_H3_Hallway_Shot02_GrandpaAnswer_SHADOW.json'))
        self.assertIn('ref_images.ref_image_0', api['136']['inputs'])
        for k in ('crf', 'pix_fmt', 'save_metadata', 'trim_to_audio'): self.assertIn(k, api['221']['inputs'])
    def test_validator_accepts_proven_graphs(self):
        for w in ('Director_H3_Hallway_DuoTake01_SHADOW.json', 'Director_H3_Hallway_Shot02_GrandpaAnswer_SHADOW.json'):
            self.assertEqual(sorted(cg.validate_director_graph(wf(w), ORIGINALS)['images']), sorted(ORIGINALS))
        cg.validate_director_graph(json.loads(DELIVERED_SHOT3.read_text()), ORIGINALS)
    def _bad(self, mutate, err):
        g = wf('Director_H3_Hallway_Shot02_GrandpaAnswer_SHADOW.json'); mutate(g, {n['id']: n for n in g['nodes']})
        with self.assertRaisesRegex(cg.GraphError, err): cg.validate_director_graph(g, ORIGINALS)
    def test_rejects_video_reference(self):
        def m(g, N):
            # rewire presenter face LoadImage into ref_videos.ref_video_0
            inp = next(i for i in N[136]['inputs'] if i['name'] == 'ref_videos.ref_video_0')
            g['links'].append([9999, 237, 0, 136, N[136]['inputs'].index(inp), 'IMAGE']); inp['link'] = 9999
            N[237]['outputs'][0]['links'].append(9999); g['last_link_id'] = 9999
        self._bad(m, 'VIDEO_OR_AUDIO_REFERENCE')
    def test_rejects_non_original_image(self):
        self._bad(lambda g, N: N[237]['widgets_values'].__setitem__(0, 'Shot02_last_frame.png'), 'NON_ORIGINAL')
    def test_rejects_turbo_model(self):
        self._bad(lambda g, N: N[127]['widgets_values'].__setitem__(0, 'minimax_h3_turbo.safetensors'), 'BF16')
    def test_rejects_format_change(self):
        self._bad(lambda g, N: N[136]['widgets_values'].__setitem__(1, 720), 'FORMAT')
    def test_rejects_unmirrored_link(self):
        self._bad(lambda g, N: N[122]['outputs'][0].__setitem__('links', []), 'MIRRORED')
    def test_rejects_audio_disconnected(self):
        def m(g, N):
            i = next(x for x in N[221]['inputs'] if x['name'] == 'audio'); lid = i['link']; i['link'] = None
            g['links'] = [l for l in g['links'] if l[0] != lid]; N[121]['outputs'][0]['links'].remove(lid)
        self._bad(m, 'AUDIO_NOT_CONNECTED')
    def test_rejects_bypassed_node(self):
        self._bad(lambda g, N: N[251].__setitem__('mode', 4), 'BYPASSED')
    def test_derive_changes_only_three_fields(self):
        t = wf('Director_H3_Hallway_Shot02_GrandpaAnswer_SHADOW.json')
        g = cg.derive_workflow(t, prompt='x' * 60, seed=7, prefix='P')
        diff = [a['id'] for a, b in zip(t['nodes'], g['nodes']) if a != b]
        self.assertEqual(sorted(diff), [129, 136, 221]); self.assertEqual(t['links'], g['links'])
    def test_embedded_provenance_of_real_shot2(self):
        p = cg.embedded_provenance(ROOT / 'media' / 'Director_H3_Shot02_GrandpaAnswer_Shadow_UNAPPROVED_00001-audio.mp4')
        self.assertEqual(p['status'], 'OK'); self.assertEqual(p['seed'], 805199126314)
        self.assertEqual(sorted(p['images']), sorted(ORIGINALS)); self.assertEqual(p['video_or_audio_refs_linked'], [])

CASES = [  # text, phase, expected action, extra checks
 ('keep going', 'PLAN', 'DIRECT', {'continue': True}),
 ('Carry on', 'PLAN', 'DIRECT', {'continue': True}),
 ('what happens next', 'PLAN', 'DIRECT', {'continue': True}),
 ('Continue the interview', 'PLAN', 'DIRECT', {}),
 ('make her react', 'PLAN', 'DIRECT', {'subject': 'presenter'}),
 ('show his reaction', 'PLAN', 'DIRECT', {'subject': 'grandpa'}),
 ('let grandpa laugh a little', 'PLAN', 'DIRECT', {'subject': 'grandpa', 'emotion': 'laugh', 'intensity': 'subtle'}),
 ('Grandpa gets choked up talking about his wife', 'PLAN', 'DIRECT', {'subject': 'grandpa', 'emotion': 'moved'}),
 ('she cracks up', 'PLAN', 'DIRECT', {'subject': 'presenter', 'emotion': 'laugh'}),
 ('make it more emotional', 'PLAN', 'DIRECT', {'emotion': 'moved', 'subject': None}),
 ('try another angle', 'PLAN', 'DIRECT', {'framing': 'new_angle'}),
 ('we need a closer angle', 'PLAN', 'DIRECT', {'framing': 'closer'}),
 ('close-up on grandpa', 'PLAN', 'DIRECT', {'framing': 'close_up', 'framing_subject': 'grandpa'}),
 ('cut to her', 'PLAN', 'DIRECT', {'framing': 'close_up', 'framing_subject': 'presenter'}),
 ('over the shoulder on him', 'PLAN', 'DIRECT', {'framing': 'over_shoulder', 'framing_subject': 'grandpa'}),
 ('pull back, wide shot', 'PLAN', 'DIRECT', {'framing': 'wider'}),
 ('slow push in on her while he talks', 'PLAN', 'DIRECT', {'move': 'push_in', 'pacing': None}),
 ('give it some time', 'PLAN', 'DIRECT', {'pacing': 'slower'}),
 ('let the moment breathe', 'PLAN', 'DIRECT', {'pacing': 'slower'}),
 ('pick up the pace', 'PLAN', 'DIRECT', {'pacing': 'faster'}),
 ('whatever you think is best', 'PLAN', 'DIRECT', {'defer': True, 'emotion': None}),
 ('your call', 'PLAN', 'DIRECT', {'defer': True}),
 ('surprise me', 'PLAN', 'DIRECT', {'defer': True}),
 ('from now on keep it wider', 'PLAN', 'DIRECT', {'standing': True, 'framing': 'wider'}),
 ('no zoom, keep it static', 'PLAN', 'DIRECT', {'move': 'static'}),
 ('she should hand him the mic', 'PLAN', 'DIRECT', {'prop': 'handoff'}),
 ('tighten the cut a bit', 'PLAN', 'EDIT', {}),
 ('trim shot 2 by 4 frames', 'PLAN', 'EDIT', {}),
 ('go back to my cut', 'PLAN', 'EDIT', {}),
 ("use the director's version", 'PLAN', 'EDIT', {}),
 ('start shot 2 at frame 40', 'PLAN', 'EDIT', {}),
 ('add shot 3 to the film', 'ACCEPTED', 'EDIT', {}),
 ('render the film', 'PLAN', 'EDIT', {}),
 ('where are we?', 'PLAN', 'STATUS', {}),
 ('catch me up', 'PLAN', 'STATUS', {}),
 ('undo that', 'PLAN', 'UNDO', {}),
 ('scratch that', 'PLAN', 'UNDO', {}),
 ('start over', 'PLAN', 'RESET', {}),
 ('stop', 'PLAN', 'STOP', {}),
 ('new scene in the kitchen', 'PLAN', 'NEW_SCENE', {}),
 ('another take', 'PLAN', 'RETAKE', {}),
 ('looks good', 'CAPTURE', 'APPROVE_TAKE', {}),
 ('that is the one', 'CAPTURE', 'APPROVE_TAKE', {}),
 ('redo it, he looks stiff', 'CAPTURE', 'REJECT_TAKE', {}),
 ('I like it but she should laugh more', 'CAPTURE', 'DIRECT', {}),
 ('maybe keep it?', 'CAPTURE', 'DIRECT', {}),
 ('looks good', 'PLAN', 'DIRECT', {}),
]

class IntentTests(unittest.TestCase):
    def test_phrasings(self):
        for text, phase, action, extra in CASES:
            with self.subTest(text=text, phase=phase):
                d = di.interpret(text, {'phase': phase, 'beat_listener': 'presenter', 'beat_speaker': 'grandpa'})
                self.assertEqual(d['action'], action)
                for k, v in extra.items(): self.assertEqual(d.get(k), v, k)
    def test_edit_values(self):
        e = lambda t: di.interpret(t, {})['edit']
        self.assertEqual(e('go back to my cut')['value'], 42); self.assertEqual(e('go back to my cut')['shot'], 2)
        self.assertEqual(e('start shot 2 at frame 40')['value'], 40)
        self.assertEqual(e('trim shot 2 by 4 frames')['delta'], 4)
        self.assertIsNone(e('tighten the cut a bit')['delta'])
        self.assertEqual(e('cut it in earlier by half a second')['direction'] if e('cut it in earlier by half a second') else None, -1)
    def test_clean_chain_refusal_keeps_rest(self):
        d = di.interpret('use the last frame of shot 2 as the reference and make her smile', {})
        self.assertTrue(d['refused']); self.assertEqual(d['emotion'], 'smile')
        self.assertNotIn('last frame', d['note'].lower())
    def test_turbo_refused(self):
        self.assertTrue(di.interpret('use turbo to save time', {})['refused'])
    def test_dialogue_speakers(self):
        d = di.interpret('have her ask "what was it like back then?" and he answers "Different."', {})
        self.assertEqual([x['speaker'] for x in d['dialogue']], ['presenter', 'grandpa'])
    def test_deterministic(self):
        for t, *_ in CASES: self.assertEqual(di.interpret(t, {}), di.interpret(t, {}))
    def test_confirmation_only_when_pending(self):
        self.assertEqual(di.interpret('yes', {'pending_confirmation': True})['action'], 'CONFIRM')
        self.assertNotEqual(di.interpret('yes', {})['action'], 'CONFIRM')
        self.assertEqual(di.interpret('no', {'pending_confirmation': True})['action'], 'DENY')
    def test_note_sanitized(self):
        d = di.interpret('make her laugh\x00 "quote" \\ end', {})
        self.assertNotIn('\x00', d['note']); self.assertNotIn('\\', d['note'])
    def test_empty_and_huge_refused(self):
        with self.assertRaises(ValueError): di.interpret('   ', {})
        with self.assertRaises(ValueError): di.interpret('x' * (di.TEXT_MAX + 1), {})     # V0.9.34: 3500 (was 2000)
        di.interpret('Maya waves. ' * 250, {})                                          # 3000 characters: fine now

class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.P = Project(self.tmp.name)
        with closing(sqlite3.connect(self.P.root / base.PROJECT_DB)) as c:
            self.base_rows = c.execute('SELECT * FROM events').fetchall()
    def tearDown(self):
        with closing(sqlite3.connect(self.P.root / base.PROJECT_DB)) as c:
            self.assertEqual(c.execute('SELECT * FROM events').fetchall(), self.base_rows, 'V0.7.35 base ledger must never change')
    def say(self, t, **k): return self.P.say(t, **k)
    def nev(self): return len(dv.events(self.P.root))

    def test_v01_is_byte_identical_to_delivered_shot3(self):
        r = self.say('Continue the interview')
        self.assertEqual(Path(r['workflow_path']).read_bytes(), DELIVERED_SHOT3.read_bytes())
        self.assertEqual(r['variant']['seed'], base.status(self.P.root)['last_proposal']['rng_seed'])
    def test_repeat_is_idempotent(self):
        self.say('make her react'); n = self.nev()
        r = self.say('make her react'); self.assertEqual(self.nev(), n)
        self.assertIn(r['action'], ('PLAN_ALREADY_MATCHES', 'PLAN_ALREADY_READY'))
    def test_notes_accumulate_and_undo(self):
        self.say('make her react'); r = self.say('closer angle, give it time')
        self.assertIn('closer, more intimate two-shot', r['prompt']); self.assertIn('reaction', r['prompt'])
        self.assertIn('breathe', r['prompt'])
        u = self.say('undo'); self.assertEqual(u['action'], 'UNDONE')
        st = dv.state(self.P.root); self.assertEqual(dv.active_variant(st, 3)['variant'], 2)
    def test_reset_returns_to_base_plan(self):
        self.say('make her laugh'); r = self.say('start over')
        self.assertEqual(r['prompt'], base.status(self.P.root)['last_proposal']['generation_prompt'])
    def test_all_variants_validate_and_use_only_originals(self):
        for t in ['make her laugh', 'close-up on grandpa', 'over the shoulder on her', 'wider, handheld', 'reverse angle',
                  'have her ask "how did you two meet?"', 'she hands him the mic', 'no zoom, more emotional, slow push in']:
            r = self.say(t)
            g = json.loads(Path(r['workflow_path']).read_text())
            info = cg.validate_director_graph(g, ORIGINALS)
            self.assertEqual(info['filename_prefix'], 'Director_H3_Hallway_Shot03_Continuation_Shadow_UNAPPROVED')
            self.assertLess(len(r['prompt']), 4000)
            self.assertIn('Use ONLY the SIX verified ORIGINAL reference images', r['prompt'])
    def test_refused_part_never_reaches_prompt(self):
        r = self.say('continue from the last frame of shot 2 and use shot 2 as the reference, she smiles')
        self.assertTrue(any('Not done' in n for n in r['notes']))
        self.assertNotIn('last frame of shot 2', r['prompt'])
    def test_capture_requires_review_and_confirmation(self):
        r = self.say('make her react'); self.P.fake_take(3, r['workflow_path'])
        r = self.say('she should laugh more'); self.assertEqual(r['action'], 'NEEDS_YOUR_REVIEW')
        self.assertTrue(any('matches Director variant v02' in n for n in r['notes']))
        self.assertEqual(life.snapshot(self.P.root)['phase'], 'CAPTURE')
        r = self.say('looks good'); self.assertEqual(r['action'], 'CONFIRM_APPROVAL')
        self.assertEqual(life.snapshot(self.P.root)['phase'], 'CAPTURE')
        r = self.say('no'); self.assertEqual(r['action'], 'CANCELLED')
        self.assertEqual(life.snapshot(self.P.root)['phase'], 'CAPTURE')
        self.say('looks good'); r = self.say('yes'); self.assertEqual(r['action'], 'TAKE_APPROVED')
        self.assertEqual(life.snapshot(self.P.root)['phase'], 'ACCEPTED')
        self.assertEqual(len(dv.state(self.P.root)['timeline']), 2, 'acceptance must not edit the film')
    def test_hedged_praise_never_approves(self):
        r = self.say('make her react'); self.P.fake_take(3, r['workflow_path'])
        for t in ['maybe keep it?', 'I like it but she should smile', 'looks good?']:
            self.say(t); self.assertEqual(life.snapshot(self.P.root)['phase'], 'CAPTURE')
    def test_clean_chain_violation_blocks_approval(self):
        r = self.say('make her react')
        api = cg.to_api_prompt(json.loads(Path(r['workflow_path']).read_text()))
        api['136']['inputs']['ref_videos.ref_video_0'] = ['999', 0]
        self.P.fake_take(3, api_override=api)
        r = self.say('where are we'); self.assertTrue(any('Approval is blocked' in n for n in r['notes']))
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'CLEAN_CHAIN'): self.say('looks good')
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'CLEAN_CHAIN'): self.say('approve it', yes=True)
    def test_manual_take_is_flagged_not_matched(self):
        self.P.fake_take(3, None)
        r = self.say('status'); self.assertTrue(any('does not match' in n for n in r['notes']))
    def _accept3(self):
        r = self.say('make her react'); self.P.fake_take(3, r['workflow_path'])
        self.say('approve it', yes=True)
    def test_reject_and_retake_cycle(self):
        r = self.say('make her react'); self.P.fake_take(3, r['workflow_path'])
        r = self.say('redo it, he looks stiff'); self.assertEqual(r['action'], 'RETAKE_PLANNED')
        s = life.snapshot(self.P.root); self.assertEqual((s['phase'], s['next_shot']), ('PLAN', 3))
        self.assertIn('he looks stiff', r['prompt'])
        self.P.fake_take(3, r['workflow_path'], counter=2,
                         source='Director_H3_Duo01_Shadow_UNAPPROVED_00001-audio.mp4')
        r = self.say('status'); self.assertEqual(life.snapshot(self.P.root)['phase'], 'CAPTURE')
        self.assertTrue(any('v03' in n for n in r['notes']))
        self.assertTrue(life.snapshot(self.P.root)['pending_capture']['video_name'].endswith('_00002-audio.mp4'))
    def test_old_v0736_module_fails_closed_on_rejection_ledger(self):
        r = self.say('make her react'); self.P.fake_take(3, r['workflow_path']); self.say('scrap it')
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'TRANSITION_INVALID'): life36.snapshot(self.P.root)
    def test_edits_bounded_reversible_and_render(self):
        r = self.say('go back to my cut'); self.assertEqual(dv.state(self.P.root)['timeline'][1]['in'], 42)
        self.assertEqual(r['render']['frames'], 206)
        r = self.say('tighten the cut a bit'); self.assertEqual(dv.state(self.P.root)['timeline'][1]['in'], 48)
        self.assertEqual(dv.state(self.P.root)['cut_basis'], 'DIRECTOR_ROUTINE_WITHIN_DELEGATED_BOUNDS')
        self.say('undo'); self.assertEqual(dv.state(self.P.root)['timeline'][1]['in'], 42)
        self.say("use the director's version"); self.assertEqual(dv.state(self.P.root)['timeline'][1]['in'], 36)
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'RANGE'): self.say('start shot 2 at frame 110')
        self.assertEqual(dv.state(self.P.root)['timeline'][0], dv.baseline_timeline(base.status(self.P.root))[0])
        self.assertEqual(base.status(self.P.root)['working_edit']['active_entry_frame'], 36)
    def test_baseline_render_matches_real_vast_f36_film(self):
        import cv2, numpy as np
        r = self.say('render the film')['render']; self.assertEqual(r['frames'], 212)
        a, b = cv2.VideoCapture(r['path']), cv2.VideoCapture(str(LIVE_F36)); worst = 0; n = 0
        while True:
            oa, fa = a.read(); ob, fb = b.read()
            if not (oa and ob): break
            worst = max(worst, float(np.mean(np.abs(fa.astype(np.float32) - fb.astype(np.float32))))); n += 1
        self.assertEqual(n, 212); self.assertLess(worst, 3.0)
    def test_append_requires_acceptance_then_auto_entry(self):
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'NO_ACCEPTED'): self.say('add shot 3 to the film')
        self._accept3()
        r = self.say('add shot 3 to the film'); tl = dv.state(self.P.root)['timeline']
        self.assertEqual([s['shot'] for s in tl], [1, 2, 3]); self.assertTrue(24 <= tl[2]['in'] < 68)
        self.assertEqual(r['render']['frames'], 212 + 124 - tl[2]['in'])
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'ALREADY_IN_FILM'): self.say('add shot 3 to the film')
    def test_next_shot_plan_standing_prefs_and_director_choice(self):
        self.say('from now on keep it wider'); self._accept3(); self.say('add shot 3 to the film')
        r = self.say('keep going'); self.assertEqual(r['variant']['shot'], 4)
        self.assertIn('wider, full-body two-shot', r['prompt'])
        self.assertEqual(r['variant']['prefix'], 'Director_H3_Hallway_Shot04_Continuation_Shadow_UNAPPROVED')
    def test_director_choice_varies_coverage(self):
        self._accept3(); self.say('add shot 3 to the film')
        r = self.say('your call')
        self.assertTrue(any("Director's choice" in n for n in r['notes'])); self.assertIn('closer, more intimate', r['prompt'])
    def test_new_scene_and_stop_change_nothing(self):
        n = self.nev()
        self.assertEqual(self.say('new scene in a kitchen')['action'], 'NEEDS_NEW_SCENE_SETUP')
        self.assertEqual(self.say('stop')['action'], 'HOLD'); self.assertEqual(self.nev(), n)
    def test_generate_requires_ready_comfy_and_posts_exact_api(self):
        r = self.say('make her react'); sent = {}
        class Resp(io.BytesIO):
            def __enter__(s): return s
            def __exit__(s, *a): return False
        def opener(req, timeout=0, busy=False):
            url = req if isinstance(req, str) else req.full_url
            if url.endswith('/object_info'): return Resp(json.dumps({'MiniMaxH3ReferenceToVideo': {}, 'VHS_VideoCombine': {}, 'DirectorV066SavedShotShadowQueue': {}}).encode())
            if url.endswith('/queue'): return Resp(json.dumps({'queue_running': [['x']] if opener.busy else [], 'queue_pending': []}).encode())
            sent['body'] = json.loads(req.data); return Resp(b'{"prompt_id": "abc", "node_errors": {}}')
        opener.busy = True
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'NOT_IDLE'): self.say('make her react', do_generate=True, opener=opener)
        opener.busy = False
        r = self.say('make her react', do_generate=True, opener=opener); self.assertEqual(r['comfyui_prompt_id'], 'abc')
        g = json.loads(Path(r['workflow_path']).read_text())
        self.assertEqual(sent['body']['prompt'], cg.to_api_prompt(g, ORIGINALS))
        self.assertEqual(sent['body']['extra_data']['extra_pnginfo']['workflow'], g)
        self.assertEqual(dv.events(self.P.root)[-1]['kind'], 'GENERATION_SUBMITTED')
    def test_no_generation_without_flag(self):
        self.say('make her react'); self.assertNotIn('GENERATION_SUBMITTED', [e['kind'] for e in dv.events(self.P.root)])
    def test_backup_roundtrip_and_tamper(self):
        self.say('make her react'); self.say('go back to my cut')
        z = Path(self.tmp.name) / 'b.zip'; dv.export_all(self.P.root, z)
        txt = dv.import_all(z, Path(self.tmp.name) / 'restored')
        self.assertIn('S2 42-123', txt)
        self.assertEqual(dv.state(Path(self.tmp.name) / 'restored')['tail'], dv.state(self.P.root)['tail'])
        import zipfile
        bad = Path(self.tmp.name) / 'bad.zip'
        with zipfile.ZipFile(z) as a, zipfile.ZipFile(bad, 'w') as b:
            for i in a.infolist():
                data = a.read(i.filename)
                if i.filename.endswith('.json') and 'workflows' in i.filename: data = data.replace(b'SINGLE', b'DOUBLE')
                b.writestr(i, data)
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'WORKFLOW_HASH'): dv.import_all(bad, Path(self.tmp.name) / 'r2')
    def test_ledger_tamper_detected(self):
        self.say('make her react')
        with closing(sqlite3.connect(self.P.root / base.PROJECT_DB)) as c:
            c.execute(f"UPDATE {dv.TABLE} SET payload=replace(payload,'presenter','grandpa') WHERE seq=2"); c.commit()
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'INTEGRITY'): dv.state(self.P.root)
    def test_stale_state_append_refused(self):
        st = dv.state(self.P.root); self.say('make her react')
        with self.assertRaisesRegex(base.MemoryErrorSafety, 'CONCURRENTLY'): dv._append(self.P.root, 'STANDING_SET', {'prefs': {}}, st['tail'])

if __name__ == '__main__':
    unittest.main()
