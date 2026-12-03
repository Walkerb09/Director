"""V0.9: backup/restore, audio fades + J/L cuts, editor export, identity check, several takes ranked, A/B tests, storyboard."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
import numpy as np
import studio_v080 as sv
import studio_media_v080 as m
import studio_backup_v090 as bk
import studio_export_v090 as ex
import studio_identity_v090 as idn
import director_v0739 as dv
import comfy_graph_v0739 as cg
import variants as V
from studio_fixture import new_studio, deliver_take, settle, EV

def carry(film):
    """V0.9.44: film shots join by a CUT by default; these tests are about shots that CARRY ON from the one before."""
    for x in film['shots'][1:]: x['join'] = 'carry'
    return film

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
    def shoot(self, text, source='Duo01_take.mp4', **kw):
        p = self.s.plan(text, **kw); deliver_take(self.s, p, source); self.s.sync(); return p
    def deliver_flipped(self, plan, source='Duo01_take.mp4'):
        g = json.loads((self.s.root / 'plans' / plan['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        out = self.s.output_dir / f"{plan['prefix']}_00001-audio.mp4"
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / source), '-map_metadata', '-1', '-vf', 'hflip', '-c:v', 'libx264',
                        '-crf', '18', '-c:a', 'copy', '-metadata', 'prompt=' + json.dumps(api), '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
        settle(out); return out

class Backup(Base):
    def other_instance(self):
        o = self.t / 'other'; c = o / 'ComfyUI'; (c / 'input').mkdir(parents=True); (c / 'output').mkdir(); return o / 'projects', c
    def test_backup_and_restore_on_a_fresh_instance(self):
        self.shoot('The woman walks towards the camera'); self.shoot('Grandpa answers her', 'Shot02_take.mp4')
        self.s.review(1, 1, 'ACCEPTED', 'lovely walk'); self.s.set_trim(2, 1, 30, 124)
        before = self.s.summary()
        z = self.t / 'b.zip'; man = bk.make_backup(self.s, z, with_takes=True)
        self.assertTrue(any(k.startswith('output/') for k in man['files'])); self.assertTrue(any(k.startswith('input/') for k in man['files']))
        root, comfy = self.other_instance()
        s2, notes = bk.restore_backup(z, root, comfy_root=comfy)
        after = s2.summary()
        self.assertEqual(s2.state()['tail'], self.s.state()['tail'])
        self.assertEqual([(c['shot'], c['take'], c['in'], c['out']) for c in after['timeline']], [(c['shot'], c['take'], c['in'], c['out']) for c in before['timeline']])
        self.assertEqual(after['story_so_far'], before['story_so_far'])
        p = s2.plan('they both laugh'); self.assertEqual(p['shot'], 3)
        self.assertIn('lovely walk', [e.get('note') for e in s2.story(s2.state(), before=3)])        # the restored story is remembered
        s2.api_prompt(3, 1)                                                   # every reference file verified in the new ComfyUI/input
    def test_backup_without_takes_keeps_the_story(self):
        self.shoot('The woman walks towards the camera')
        z = self.t / 'b.zip'; bk.make_backup(self.s, z)
        root, comfy = self.other_instance(); s2, notes = bk.restore_backup(z, root, comfy_root=comfy)
        self.assertTrue(any('not in this backup' in n for n in notes)); self.assertEqual(s2.timeline(), [])
        self.assertEqual([e['shot'] for e in s2.summary()['story_so_far']], [1])
    def test_corrupted_or_tampered_backup_is_refused_and_nothing_is_written(self):
        self.shoot('The woman walks towards the camera')
        z = self.t / 'b.zip'; bk.make_backup(self.s, z)
        bad = self.t / 'bad.zip'
        with zipfile.ZipFile(z) as a, zipfile.ZipFile(bad, 'w') as b:
            for i in a.infolist():
                data = a.read(i.filename)
                if i.filename == 'project/studio.sqlite3': data = data[:-1] + bytes([data[-1] ^ 1])
                b.writestr(i, data)
        root, comfy = self.other_instance()
        with self.assertRaisesRegex(bk.BackupError, 'CORRUPTED'): bk.restore_backup(bad, root, comfy_root=comfy)
        self.assertFalse((root / 'hallway_walk').exists()); self.assertEqual(list((comfy / 'input').iterdir()), [])
        evil = self.t / 'evil.zip'
        with zipfile.ZipFile(z) as a, zipfile.ZipFile(evil, 'w') as b:
            man = json.loads(a.read('manifest.json')); man['files']['input/../../x.png'] = {'sha256': '0' * 64, 'size': 1}
            b.writestr('manifest.json', json.dumps(man))
            for i in a.infolist():
                if i.filename != 'manifest.json': b.writestr(i, a.read(i.filename))
            b.writestr('input/../../x.png', b'x')
        with self.assertRaises(bk.BackupError): bk.restore_backup(evil, root, comfy_root=comfy)
    def test_never_overwrites_different_files_or_projects(self):
        self.shoot('The woman walks towards the camera')
        z = self.t / 'b.zip'; man = bk.make_backup(self.s, z)
        root, comfy = self.other_instance()
        one = next(k for k in man['files'] if k.startswith('input/')); f = comfy / 'input' / one[len('input/'):]
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b'someone elses file')
        with self.assertRaisesRegex(bk.BackupError, 'DIFFERENT_FILES_ALREADY'): bk.restore_backup(z, root, comfy_root=comfy)
        f.unlink(); bk.restore_backup(z, root, comfy_root=comfy)
        with self.assertRaisesRegex(bk.BackupError, 'ALREADY_EXISTS'): bk.restore_backup(z, root, comfy_root=comfy)

class Finishing(Base):
    def test_render_has_tiny_fades_and_still_verifies(self):
        self.shoot('The woman walks towards the camera'); self.shoot('Grandpa answers her', 'Shot02_take.mp4')
        r = self.s.render(); self.assertEqual(r['frames'], sum(c['out'] - c['in'] for c in r['timeline']))
        ev = [e for e in self.s.events() if e['kind'] == 'RENDERED'][-1]['payload']
        self.assertTrue(all(sg.get('afade') == sv.AUDIO_FADE for sg in ev['segments']))
    def test_l_cut_render_is_frame_exact_and_audio_follows_the_outgoing_take(self):
        a = EV / 'Duo01_take.mp4'; b = EV / 'Shot02_take.mp4'
        d = self.t / 'm'; d.mkdir(); shutil.copy(a, d / a.name); shutil.copy(b, d / b.name)
        segs = [{'shot': 1, 'filename': a.name, 'sha256': m.sha256(a), 'in': 0, 'out': 100, 'a_in': 0, 'a_out': 108, 'afade': 0.012},
                {'shot': 2, 'filename': b.name, 'sha256': m.sha256(b), 'in': 30, 'out': 124, 'a_in': 38, 'a_out': 124, 'afade': 0.012}]
        r = dv.render(segs, [d], self.t / 'lcut.mp4'); self.assertEqual(r['frames'], 194)
        import editorial_audio_v0721 as au
        out = au.pcm_decode(self.t / 'lcut.mp4', 194 / 24); src = au.pcm_decode(a, 124 / 24); sr = au.SR
        t0 = int(103 / 24 * sr); w = int(0.08 * sr)                         # 3 frames AFTER the picture cut: still take A's audio
        c = np.corrcoef(out[t0:t0 + w], src[t0:t0 + w])[0, 1] if np.std(src[t0:t0 + w]) > 0.002 else 1.0
        self.assertGreater(c, 0.9)
        with self.assertRaisesRegex(dv.DirectorError, 'AUDIO_AND_PICTURE_LENGTHS_DIFFER'):
            dv.render([{**segs[0], 'a_out': 110}, segs[1]], [d], self.t / 'bad.mp4')
    def test_audio_overlap_rules(self):
        talk = [0.05] * 124; quiet = [0.001] * 124
        def clip(i, a, b): return {'shot': i, 'take': 1, 'in': a, 'out': b}
        c = sv.audio_overlaps([clip(1, 0, 100), clip(2, 30, 124)], [{'audio_rms': talk, 'frames': 124}, {'audio_rms': quiet[:30] + talk[30:], 'frames': 124}])
        self.assertEqual((c[0]['a_out'], c[1]['a_in']), (106, 36)); self.assertIn('L-cut', c[1]['audio'])
        c = sv.audio_overlaps([clip(1, 0, 100), clip(2, 30, 124)], [{'audio_rms': talk[:96] + quiet[96:], 'frames': 124}, {'audio_rms': talk, 'frames': 124}])
        self.assertEqual((c[0]['a_out'], c[1]['a_in']), (94, 24)); self.assertIn('J-cut', c[1]['audio'])
        c = sv.audio_overlaps([clip(1, 0, 100), clip(2, 30, 124)], [{'audio_rms': quiet, 'frames': 124}, {'audio_rms': quiet, 'frames': 124}])
        self.assertNotIn('a_out', c[0])
        self.s.setting(audio_overlap='off'); self.shoot('The woman walks'); self.shoot('Grandpa answers', 'Shot02_take.mp4')
        self.assertFalse(any('a_in' in x for x in self.s.timeline()))
    def test_export_for_other_editors(self):
        self.shoot('The woman walks towards the camera'); self.shoot('Grandpa answers her', 'Shot02_take.mp4')
        tl = self.s.timeline(); z = self.t / 'edit.zip'; r = ex.export_package(self.s, z)
        with zipfile.ZipFile(z) as f:
            names = f.namelist(); slug = 'hallway_walk'
            self.assertTrue(all(any(n.endswith('media/' + c['file']) for n in names) for c in tl))
            edl = f.read(f'{slug}_edit/{slug}.edl').decode()
            x7 = ET.fromstring(f.read(f'{slug}_edit/{slug}_premiere_resolve.xml')); fx = ET.fromstring(f.read(f'{slug}_edit/{slug}_finalcut.fcpxml'))
        self.assertIn('FCM: NON-DROP FRAME', edl); self.assertEqual(edl.count(' V     C '), len(tl))
        self.assertIn(f"{ex.tc(tl[1]['in'])} {ex.tc(tl[1]['out'])} {ex.tc(ex.REC_START + tl[0]['out'] - tl[0]['in'])}", edl)
        self.assertEqual(int(x7.find('sequence/duration').text), r['frames'])
        self.assertEqual([int(c.find('in').text) for c in x7.iter('clipitem') if c.get('id', '').startswith('v')], [c['in'] for c in tl])
        self.assertEqual(fx.find('.//sequence').get('duration'), f"{r['frames']}/24s"); self.assertEqual(len(fx.findall('.//spine/asset-clip')), len(tl))
        self.assertEqual(ex.tc(24 * 3600 + 25), '01:00:01:01')

@unittest.skipUnless(idn.available(), 'identity models not shipped')
class Identity(Base):
    def test_two_people_recognised_and_ordered(self):
        p = self.shoot('Maya and Grandpa talk')
        t = self.s.state()['shots'][1]['takes'][0]; ident = t['analysis']['identity']
        self.assertEqual(ident['left_to_right'], [self.ids['Maya'], self.ids['Grandpa']])
        self.assertGreater(ident['people'][self.ids['Maya']]['median'], 0.30); self.assertGreater(ident['people'][self.ids['Grandpa']]['median'], 0.30)
        self.assertFalse([c for c in t['analysis']['checks'] if c.startswith('IDENTITY')])
        self.assertEqual(set(self.s.summary()['shots'][0]['takes'][0]['identity']), {'Maya', 'Grandpa'})
    def test_missing_person_and_swapped_sides_are_flagged(self):
        self.shoot('Maya and Grandpa talk')
        p = self.s.plan('Maya and Grandpa keep talking'); self.deliver_flipped(p); self.s.sync()
        chk = self.s.state()['shots'][2]['takes'][0]['analysis']['checks']
        self.assertTrue(any(c.startswith('SCREEN_SIDES') for c in chk), chk)
        q = self.s.plan('Maya and Grandpa again'); deliver_take(self.s, q, 'TEST_take.mp4'); self.s.sync()
        chk = self.s.state()['shots'][3]['takes'][0]['analysis']['checks']
        self.assertTrue(any('Grandpa' in c and c.startswith('IDENTITY') for c in chk), chk)
    def test_known_person_found_in_a_group_video_without_asking(self):
        two = V.two_people_video(self.t / 'two.mp4')
        new = self.s.add_media(self.ids['Grandpa'], two, attest_original=True)
        self.assertTrue(any('recognised on the right' in w for w in self.s.last_warnings), self.s.last_warnings)
        self.assertTrue(all('_right_' in r for r in new))

class SeveralTakes(Base):
    def test_more_takes_are_ranked_and_the_best_is_cut_in(self):
        p = self.s.plan('Maya and Grandpa talk')
        extra = self.s.more_takes(1, 1, 3); self.assertEqual(extra, [2, 3])
        st = self.s.state(); seeds = {q['seed'] for q in st['shots'][1]['plans']}; self.assertEqual(len(seeds), 3)
        self.assertEqual({q['prompt'] for q in st['shots'][1]['plans']}, {p['prompt']})
        for take, src in ((1, 'TEST_take.mp4'), (2, 'Duo01_take.mp4'), (3, 'TEST_take.mp4')):
            deliver_take(self.s, self.s.plan_record(self.s.state(), 1, take), src)
        self.s.sync()
        rank = self.s.summary()['ranking'][1]
        self.assertEqual(rank[0]['take'], 2, rank)
        self.assertEqual(self.s.timeline()[0]['take'], 2, 'best measured, not newest')
        self.s.review(1, 3, 'ACCEPTED'); self.assertEqual(self.s.timeline()[0]['take'], 3, 'your choice always wins')

class ABTests(Base):
    def test_same_seed_one_difference_and_tally(self):
        self.shoot('Maya and Grandpa talk')
        r = self.s.ab_test(1, 'ref_numbering')
        self.assertEqual(r['a']['seed'], r['b']['seed']); self.assertEqual(r['a']['refs'], r['b']['refs'])
        self.assertIn('Reference images, in order', r['a']['prompt']); self.assertNotIn('Reference images, in order', r['b']['prompt'])
        self.s.ab_result(r['id'], 'a')
        self.assertEqual(self.s.ab_summary()['tally'], {'ref_numbering': {'True': 1, 'False': 0, 'same': 0}})
    def test_no_difference_is_refused_and_cleaned_up(self):
        self.shoot('Maya walks in')
        n = len(self.s.state()['shots'][1]['plans'])
        with self.assertRaisesRegex(sv.StudioError, 'MAKES_NO_DIFFERENCE'): self.s.ab_test(1, 'max_refs')
        self.assertEqual(len(self.s.state()['shots'][1]['plans']), n)

class Storyboard(Base):
    def test_plan_a_scene_then_generate_all(self):
        ps = self.s.storyboard(['The woman walks towards the camera', 'Grandpa waves at her', 'they both laugh'])
        self.assertEqual([p['shot'] for p in ps], [1, 2, 3])
        story = [e['text'] for e in self.s.story(self.s.state(), before=3)]                         # the Director remembers the scene...
        self.assertEqual(story, ['The woman walks towards the camera', 'Grandpa waves at her'])
        self.assertNotIn('walks towards the camera', ps[2]['prompt']); self.assertNotIn('Grandpa waves', ps[2]['prompt'])   # ...H3 never re-acts it
        self.assertEqual(self.s.unsent_plans(), [(1, 1), (2, 1), (3, 1)])
        for p, src in zip(ps, ('Duo01_take.mp4', 'Shot02_take.mp4', 'Duo01_take.mp4')): deliver_take(self.s, p, src)
        self.s.sync(); self.assertEqual([c['shot'] for c in self.s.timeline()], [1, 2, 3]); self.assertEqual(self.s.unsent_plans(), [])
    def test_storyboard_stops_at_a_question(self):
        lid = self.s.add_character('Lucia', pronoun='she')
        self.s.add_media(lid, ROOT / 'originals' / 'hallway_original_presenter_face.png', attest_original=True, kind='face')
        ps = self.s.storyboard(['The woman walks in', 'Maya, Grandpa and Lucia dance', 'they laugh'])
        self.assertEqual(len(ps), 2); self.assertEqual(ps[1]['action'], 'QUESTION'); self.assertIn('at most two', ps[1]['question'])


if __name__ == '__main__':
    unittest.main()

class Durations(Base):
    def test_length_words(self):
        import studio_intent_v080 as si
        ch = list(self.s.state()['characters'].values())
        for t, want in (('a quick 2 second shot of Maya waving', 2.0), ('Maya smiles, about 3 seconds', 3.0), ('Grandpa laughs, use the whole take', 'full'),
                        ('a short shot of Grandpa', 2.5), ('Maya says "give me 5 seconds"', None), ('Maya walks in', None)):
            self.assertEqual(si.interpret(t, ch)['duration'], want, t)
    def test_editor_aims_for_the_requested_length(self):
        p = self.s.plan('Maya walks towards the camera, about 3 seconds'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        c = self.s.timeline()[0]; n = c['out'] - c['in']
        self.assertTrue(66 <= n <= 78, n); self.assertIn('about 3 s as you asked', c['why'])
        self.assertIn('within about 3 seconds', p['prompt'])
        self.s.set_trim(1, 1, 0, 124); self.assertEqual(self.s.timeline()[0]['out'], 124, 'your own trim wins')
    def test_open_plan_survives_a_closed_page(self):
        p = self.s.plan('Maya walks in'); op = self.s.summary()['open_plan']
        self.assertEqual((op['shot'], op['take'], op['sent']), (p['shot'], p['take'], False)); self.assertEqual(op['prompt'], p['prompt'])
        self.s._append('GENERATION_SUBMITTED', {'shot': 1, 'take': 1, 'prompt_id': 'x', 'authorized_by': 'EXPLICIT_USER_ACTION', 'note': None})
        self.assertTrue(self.s.summary()['open_plan']['sent'])
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.assertIsNone(self.s.summary()['open_plan'])
    def test_experimental_generation_length_end_to_end(self):
        self.s.setting(gen_length=107)
        p = self.s.plan('Maya and Grandpa talk')
        self.assertEqual(p['frames'], 107); self.assertIn('about 4 seconds', p['prompt'])
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text())
        self.assertEqual(next(n for n in g['nodes'] if n['type'] == 'MiniMaxH3ReferenceToVideo')['widgets_values'][3], 107)
        g2, api = self.s.api_prompt(1, 1)
        self.assertEqual(next(v for v in api.values() if v['class_type'] == 'MiniMaxH3ReferenceToVideo')['inputs']['length'], 107)
        out = self.s.output_dir / f"{p['prefix']}_00001-audio.mp4"            # a 107-frame take, like H3 makes for this length
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / 'Duo01_take.mp4'), '-frames:v', '107', '-t', '4.46', '-map_metadata', '-1',
                        '-c:v', 'libx264', '-crf', '18', '-c:a', 'aac', '-metadata', 'prompt=' + json.dumps(cg.to_api_prompt(g)),
                        '-movflags', '+faststart+use_metadata_tags', str(out)], check=True); settle(out)
        self.s.sync()
        t = self.s.state()['shots'][1]['takes'][0]; self.assertEqual(t['frames'], 107)
        q = self.s.plan('Grandpa answers', mode='next'); deliver_take(self.s, q, 'Shot02_take.mp4'); self.s.sync()
        r = self.s.render(); self.assertEqual(r['frames'], sum(c['out'] - c['in'] for c in r['timeline']))
        self.assertLessEqual(self.s.timeline()[0]['out'], 107)
        with self.assertRaises(sv.StudioError): self.s.setting(gen_length=100)
        self.s.setting(gen_length=96); self.assertEqual(self.s.state()['settings']['gen_length'], 107)      # an older choice -> what H3 makes for it
        self.assertTrue(all(n % 17 == 5 for n in sv.GEN_LENGTHS))

class NoSpokenDirections(Base):
    """H3 makes the audio: directions must never be read out as dialogue."""
    def test_only_dialogue_is_quoted_and_directions_are_labelled_silent(self):
        self.s.add_location('Rooftop', V.studio_location_image(self.t / 'roof.png'), attest_original=True, description='golden hour light, windy')
        p1 = self.s.plan('The woman walks towards the camera on the Rooftop'); deliver_take(self.s, p1, 'Duo01_take.mp4'); self.s.sync()
        self.s.review(1, 1, 'ACCEPTED', 'great "energy" here')
        p = self.s.plan('Maya smiles and says "same time tomorrow?"')
        pr = p['prompt']
        self.assertTrue(pr.startswith('VISUAL DIRECTION (silent: never spoken'))
        self.assertEqual(re.findall(r'"([^"]*)"', pr), ['same time tomorrow?'], 'the line is the ONLY quoted text')
        self.assertIn('AUDIO (the only words spoken in this shot', pr)
        self.assertLess(pr.index('golden hour light'), pr.index('AUDIO'))
    def test_speech_settings(self):
        p = self.s.plan('Maya walks in'); self.assertIn('nobody speaks in this shot', p['prompt'], 'V0.9.27: only your lines by default')
        self.assertIn('stays silent, lips together between breaths', p['prompt'])
        self.s.setting(speech='natural'); p = self.s.plan('Maya walks in', mode='next'); self.assertIn('Nobody says, reads out, narrates or describes', p['prompt'])
        self.s.setting(speech='silent'); q = self.s.plan('Maya waves', mode='next'); self.assertIn('no spoken words at all', q['prompt'])
        self.s.setting(speech='lines_only'); r = self.s.plan('Maya waves again', mode='next'); self.assertIn('nobody speaks in this shot', r['prompt'])
        self.assertNotIn('"', r['prompt'])

class OfficialFormat(Base):
    """MiniMax-H3 official reference-mode prompt (docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md)."""
    def setUp(self):
        super().setUp(); self.s.setting(prompt_format='official')
        self.s.update_character(self.ids['Maya'], voice='warm, mid-pitch, relaxed')
    def test_six_sections_labels_and_dialogue(self):
        p = self.s.plan('Maya and Grandpa sit together; Maya says "how was the war, grandpa?"')
        pr = p['prompt']
        heads = ['subject_definitions:', 'summary:', 'retention_analysis:', 'detailed_description:', 'overall_soundscape:', 'non_diegetic_music:']
        self.assertEqual([pr.index(h) for h in heads], sorted(pr.index(h) for h in heads))
        self.assertNotIn('"', pr, 'quotation marks mean on-screen text for H3')
        self.assertIn('<d>[English] how was the war, grandpa?</d>', pr)
        self.assertIn('(S1), a woman with a warm, mid-pitch, relaxed voice, speaking at', pr)
        self.assertNotIn('; Maya.', pr); self.assertEqual(pr.count('how was the war'), 1, 'the line is only inside <d>')
        g = self.ids['Grandpa']; gsub = re.search(r'<Subject (\d+)> is Grandpa', pr).group(1)
        self.assertIn(f'<Subject {gsub}> stays silent and reacts visibly while <Subject ', pr, 'V0.9.35: the listener reacts')
        st = self.s.state()
        for name in ('Maya', 'Grandpa'):
            idx = [i + 1 for i, r in enumerate(p['refs']) if st['refs'][r]['owner'] == self.ids[name]]
            want = f'<Picture {idx[0]}>' + (f'–<Picture {idx[-1]}>' if len(idx) > 1 else '')
            self.assertIn(want, re.search(rf'<Subject \d+> is {name}[^\n]*', pr).group(0), name)
        self.assertIn('summary:\n[reference generation] One continuous 9:16 shot', pr)
        self.assertIn('non_diegetic_music:\nN/A', pr); self.assertIn('overall_soundscape:\nNatural room tone', pr)
    def test_long_line_warns_it_will_sound_rushed(self):
        p = self.s.plan('Maya says "I have been thinking about everything you told me last week about the farm and the old house by the river"')
        self.assertTrue(any('may sound rushed' in a for a in p['assumptions']), p['assumptions'])

class ExtendYourVideo(Base):
    def test_extension_starts_on_your_originals_last_second(self):
        """V0.9.12: H3 copies a reference clip, so an extension replayed the original's ending. Now the take STARTS on the last
        22 frames of YOUR original (MiniMaxH3AddGuide at frame 0: pinned, never denoised), no clip is sent, and the movie cuts
        that pinned second off so the original flows straight into the new action."""
        self.s.setting(prompt_format='official')
        o = next(x for x in self.s.originals() if x['owner'] == self.ids['Maya'])
        p = self.s.extend(o['source_sha256'], 'she turns and walks away down the hallway'); st = self.s.state()
        self.assertEqual(p['videos'], []); self.assertEqual(len(p['anchors']), 1)
        A = st['refs'][p['anchors'][0]]; self.assertEqual(A['kind'], 'anchor_clip'); self.assertTrue(A['provenance'].startswith('USER_ATTESTED_ORIGINAL'))
        self.assertEqual(m.probe(self.s.input_dir / A['input_name'])['frames'], m.ANCHOR_FRAMES)
        self.assertNotIn('<Video', p['prompt']); self.assertIn('first second is already given', p['prompt']); self.assertIn('never goes back to or repeats', p['prompt'])
        api = cg.to_api_prompt(json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()))
        guide = [v for v in api.values() if v['class_type'] == 'MiniMaxH3AddGuide']; self.assertEqual(len(guide), 1); gi = guide[0]['inputs']
        self.assertEqual(gi['frame_idx'], 0); self.assertEqual(api[gi['positive'][0]]['class_type'], 'MiniMaxH3ReferenceToVideo')
        self.assertEqual(gi['latent'], [gi['positive'][0], 1]); self.assertEqual(api[api[gi['image'][0]]['inputs']['video'][0]]['inputs']['file'], A['input_name'])
        bg = next(v for v in api.values() if v['class_type'] == 'BasicGuider'); self.assertEqual(api[bg['inputs']['conditioning'][0]]['class_type'], 'MiniMaxH3AddGuide')
        self.assertFalse(any(k.startswith('ref_videos.') for v in api.values() if v['class_type'] == 'MiniMaxH3ReferenceToVideo' for k in v['inputs']))
        from test_studio_v081 import fake_comfy
        sent = []; self.s.generate(p['shot'], p['take'], url='http://x', opener=fake_comfy(sent=sent)); self.assertEqual(len(sent), 1)
        with self.assertRaisesRegex(sv.StudioError, 'COMFYUI_HAS_NO_ADD_GUIDE_NODE'):
            q0 = self.s.plan('again', mode='retake', target_shot=p['shot']); self.s.generate(q0['shot'], q0['take'], url='http://x', opener=fake_comfy(video_nodes=False))
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        tl = self.s.timeline(); self.assertEqual([c['shot'] for c in tl], [1, 2]); self.assertEqual(tl[1]['in'], m.ANCHOR_FRAMES)
        self.assertIn('pinned last second', tl[1]['why'])
        rt = self.s.plan('again, slower', mode='retake', target_shot=2); self.assertEqual(rt['anchors'], p['anchors'], 'a retake still starts on your original')
        # Clean-Chain: a validator refuses a guide that isn't your declared original ending
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text())
        with self.assertRaisesRegex(cg.GraphError, 'GUIDE_FRAMES_NOT_DECLARED'):
            cg.validate_director_graph(g, {st['refs'][r]['input_name']: st['refs'][r]['sha256'] for r in p['refs']}, require_capture=False)
        # the other two ways
        self.s.setting(extend_with='anchor_clip'); q = self.s.plan('she waves', mode='retake', target_shot=2)
        self.assertEqual(len(q['anchors']), 1); self.assertEqual(self.s.state()['refs'][q['videos'][0]]['kind'], 'tail_clip')
        self.assertIn('<Video 1> is the source video, the seconds just before', q['prompt'])
        self.s.setting(extend_with='clip'); q = self.s.plan('she waves', mode='retake', target_shot=2)
        self.assertEqual(q['anchors'], []); self.assertIn('picks up right after the final frame of <Video 1>', q['prompt'])
        with self.assertRaisesRegex(sv.StudioError, 'EXTEND_WITH'): self.s.setting(extend_with='frames')
    def test_extend_an_original_then_continue_with_pristine_refs_only(self):
        self.s.setting(prompt_format='official', extend_with='clip')
        o = [x for x in self.s.originals() if x['owner'] == self.ids['Maya']]; self.assertEqual(len(o), 1)
        p = self.s.extend(o[0]['source_sha256'], 'she turns and walks away down the hallway')
        st = self.s.state()
        self.assertTrue(st['shots'][1].get('source')); self.assertEqual(p['shot'], 2)
        self.assertEqual(st['refs'][p['videos'][0]]['kind'], 'tail_clip')
        self.assertEqual(len(p['videos']), 1, 'an extension uses only its own ending as video, never a second clip of the same footage')
        self.assertIn('picks up right after the final frame of <Video 1>', p['prompt']); self.assertNotIn('<Video 2>', p['prompt'])
        self.assertIn('<Video 1> is the source video', p['prompt']); self.assertIn('never replays or repeats any part of <Video 1>', p['prompt'])
        self.assertNotIn('main reference for how they look', p['prompt']); self.assertNotIn('noted about the previous shot: your original video', p['prompt'])
        tail = self.s.input_dir / st['refs'][p['videos'][0]]['input_name']
        self.assertLessEqual(m.probe(tail)['frames'], m.REF_CLIP_FRAMES); self.assertAlmostEqual(m.probe(tail)['duration'], m.REF_CLIP_SECONDS, delta=0.1)
        self.assertIn('[video continuation', p['prompt']); self.assertIn('<Video 1>: fully_preserved', p['prompt'])
        self.assertIn('the same person seen in <Video 1>', p['prompt'])
        self.assertTrue(all(st['refs'][r]['provenance'].startswith('USER_ATTESTED') for r in p['refs'] + p['videos']))
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        tl = self.s.timeline(); self.assertEqual([c['shot'] for c in tl], [1, 2])
        self.assertEqual(tl[0]['in'], 0); self.assertIn('continues your original video', tl[1]['why'])
        r = self.s.render(); self.assertEqual(r['frames'], sum(c['out'] - c['in'] for c in tl))
        # the Director takes it from there with constant pristine refs: no tail clip, nothing generated
        q = self.s.plan('Grandpa walks in behind her', mode='next')
        self.assertFalse(any(self.s.state()['refs'][v]['kind'] == 'tail_clip' for v in q['videos']))
        self.assertNotIn('[video continuation', q['prompt'])
        rt = self.s.plan('again, slower', mode='retake', target_shot=2)
        self.assertEqual(self.s.state()['refs'][rt['videos'][0]]['kind'], 'tail_clip', 'a retake of the extension still continues your video')
    def test_generated_takes_can_never_be_extended(self):
        p = self.s.plan('Maya walks in'); f = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        with self.assertRaisesRegex(sv.StudioError, 'ONLY_YOUR_UPLOADED_ORIGINAL_VIDEOS'): self.s.extend(m.sha256(f), 'continue')
    def test_main_reference_video(self):
        sha = [x for x in self.s.originals() if x['owner'] == self.ids['Maya']][0]['source_sha256']
        self.s.set_main_source(self.ids['Maya'], sha)
        self.assertTrue(self.s.originals()[0]['main'])
        p = self.s.plan('Maya smiles'); st = self.s.state()
        mine = [r for r in p['refs'] if st['refs'][r]['owner'] == self.ids['Maya']]
        self.assertEqual(st['refs'][mine[0]]['source_sha256'], sha)
        self.assertEqual(st['refs'][p['videos'][0]]['source_sha256'], sha)

class CaptionsIgnored(Base):
    """Captions / watermarks burned into an uploaded video never reach the references; clothing text stays."""
    def captioned(self, dst):
        import cv2
        fr = m.read_frames(EV / 'TEST_take.mp4')[:100]; d = self.t / 'capf'; d.mkdir()
        for k, im in enumerate(fr):
            o = im.copy(); h, w = o.shape[:2]
            if k % 40 < 25:
                txt = ['when grandpa', 'tells you', 'the real story'][min(2, k // 34)]
                (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_DUPLEX, 1.6, 3); x = (w - tw) // 2; y = int(h * .74)
                cv2.putText(o, txt, (x, y), cv2.FONT_HERSHEY_DUPLEX, 1.6, (0, 0, 0), 10, cv2.LINE_AA); cv2.putText(o, txt, (x, y), cv2.FONT_HERSHEY_DUPLEX, 1.6, (255, 255, 255), 3, cv2.LINE_AA)
            cv2.putText(o, '@my_channel', (w - 290, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (245, 245, 245), 3, cv2.LINE_AA)
            cv2.imwrite(str(d / f'{k:04d}.png'), o)
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-framerate', '24', '-i', str(d / '%04d.png'), '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', str(dst)], check=True)
        return dst
    def test_captions_and_watermark_removed_jersey_kept(self):
        import cv2, studio_text_v090 as tx
        lid = self.s.add_character('Lena', pronoun='she')
        self.s.add_media(lid, self.captioned(self.t / 'phone.mp4'), attest_original=True)
        self.assertTrue(any('Removed captions' in w for w in self.s.last_warnings), self.s.last_warnings)
        st = self.s.state(); raws = [st['refs'][r] for r in st['characters'][lid]['refs'] if st['refs'][r].get('variant') == 'raw' and st['refs'][r]['kind'] != 'ref_clip']
        for r in raws:
            im = cv2.imread(str(self.s.input_dir / r['input_name'])); h, w = im.shape[:2]
            corner = [b for b in tx.detect(im) if b[1] < 0.1 * h and b[0] > 0.5 * w]
            self.assertEqual(corner, [], f"watermark left in {r['kind']}")
        full = next(r for r in raws if r['kind'] == 'full')
        self.assertTrue(tx.detect(cv2.imread(str(self.s.input_dir / full['input_name']))), 'the jersey lettering must still be there')
        clip = next(st['refs'][r] for r in st['characters'][lid]['refs'] if st['refs'][r]['kind'] == 'ref_clip')
        mid = m.read_frames(self.s.input_dir / clip['input_name'])[40]; h, w = mid.shape[:2]
        self.assertEqual([b for b in tx.detect(mid) if b[1] < 0.1 * h and b[0] > 0.5 * w], [], 'watermark left in the reference clip')
    def test_can_be_turned_off(self):
        self.s.setting(ignore_text=False); lid = self.s.add_character('Lena', pronoun='she')
        self.s.add_media(lid, self.captioned(self.t / 'phone.mp4'), attest_original=True)
        self.assertFalse(any('Removed captions' in w for w in self.s.last_warnings))

class DialogueScript(Base):
    SCRIPT = '''Maya: How was the war, Grandpa?
(Grandpa looks away.)
Grandpa: Long. Longer than anyone tells you. We were young, we thought it would all be over by Christmas, and then it just kept going.
Maya (softly): I didn't know that.'''
    def test_script_becomes_speakable_shots(self):
        self.s.setting(prompt_format='official')
        r = self.s.plan_script(self.SCRIPT)
        lines = [re.findall(r'<d>\[English\] ([^<]*)</d>', p['prompt']) for p in r['plans']]
        self.assertEqual(len(r['plans']), 5)
        self.assertTrue(all(len(l) == 1 for l in lines), lines)
        self.assertTrue(all(len(re.findall(r"[\w']+", l[0])) <= 10 for l in lines), lines)
        self.assertEqual(' '.join(l[0] for l in lines[1:4]).count('Christmas'), 1, 'the long answer is split, not repeated')
        frames = [p['spec'].get('framing') for p in r['plans']]
        self.assertNotEqual(frames[1], frames[2], 'consecutive shots of the same speaker change angle')
        self.assertIn('looks away', r['plans'][1]['prompt'])
        speakers = [p['spec']['dialogue'][-1]['speaker'] for p in r['plans']]
        self.assertEqual(speakers, [self.ids['Maya'], self.ids['Grandpa'], self.ids['Grandpa'], self.ids['Grandpa'], self.ids['Maya']])
    def test_unknown_name_is_reported(self):
        with self.assertRaisesRegex(sv.StudioError, 'not one of your people'): self.s.plan_script('Bob: hi there\nMaya: hello')

class EditPrompt(Base):
    def test_edit_makes_a_new_take_and_keeps_clean_chain(self):
        p = self.s.plan('Maya walks in')
        q = self.s.edit_prompt(1, 1, p['prompt'] + ' She glances at the camera once.')
        self.assertEqual((q['shot'], q['take'], q['mode']), (1, 2, 'edited')); self.assertEqual(q['refs'], p['refs'])
        g, api = self.s.api_prompt(1, 2)
        self.assertTrue(next(v for v in api.values() if v['class_type'] == 'MiniMaxH3ReferenceToVideo')['inputs']['prompt'].endswith('once.'))
        deliver_take(self.s, q, 'Duo01_take.mp4'); self.s.sync()
        self.assertEqual(self.s.state()['shots'][1]['takes'][0]['take'], 2, 'the edited wording is what was generated')
        with self.assertRaisesRegex(sv.StudioError, 'CLEAN_CHAIN_REFUSED'): self.s.edit_prompt(1, 1, 'use the last frame of shot 1 as the start')
        with self.assertRaisesRegex(sv.StudioError, f'PROMPT_OVER_{sv.MAX_PROMPT}'): self.s.edit_prompt(1, 1, 'x' * (sv.MAX_PROMPT + 1))   # V0.9.109 6950
        self.assertTrue(self.s.edit_prompt(1, 1, 'Maya waves at Grandpa. ' + 'x' * 6400), 'V0.9.31: up to 6800 now')

class RetryAfterFailure(Base):
    def test_retry_options(self):
        p = self.s.plan('Maya and Grandpa look at each other')
        self.assertEqual(self.s.retry_plan(1, 1, 'same'), (1, 1))
        sh, tk = self.s.retry_plan(1, 1, 'fewer_refs'); q = self.s.plan_record(self.s.state(), sh, tk)
        self.assertEqual(tk, 2); self.assertLessEqual(len(q['refs']), 6); self.assertGreater(len(p['refs']), 6)
        sh, tk = self.s.retry_plan(1, 1, 'no_clips'); r = self.s.plan_record(self.s.state(), sh, tk)
        self.assertEqual(r['videos'], []); self.assertTrue(p['videos'])

class Angles(Base):
    def test_three_angles_same_shot_same_line(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya and Grandpa sit together; Maya says "how was the war?"')
        pairs = self.s.angles(1, 1); self.assertEqual([t for _, t in pairs], [1, 2, 3])
        st = self.s.state(); plans = [self.s.plan_record(st, 1, t) for _, t in pairs]
        self.assertEqual(len({q['spec'].get('framing') for q in plans}), 3)
        self.assertTrue(all(q['prompt'].count('<d>[English] how was the war?</d>') == 1 for q in plans))

class AddingPeople(Base):
    def test_same_name_again_is_a_clear_message_and_ids_never_collide(self):
        with self.assertRaisesRegex(sv.StudioError, 'already have someone called Maya'): self.s.add_character('maya ')
        a, b = self.s.add_character('李娜'), self.s.add_character('王芳'); self.assertNotEqual(a, b)
        c, d = self.s.add_character('Ann-Marie'), self.s.add_character('Ann Marie'); self.assertNotEqual(c, d)
        with self.assertRaisesRegex(sv.StudioError, 'NAME_NEEDS_LETTERS'): self.s.add_character('!!!')
    def test_removed_person_comes_back_with_the_same_name(self):
        cid = self.s.add_character('Leo', pronoun='he'); self.s.retire(cid, True)
        self.assertEqual(self.s.add_character('Leo', pronoun='he'), cid)
        self.assertFalse(self.s.state()['characters'][cid].get('retired'))
    def test_sideways_photo_is_turned_upright(self):
        src = self.t / 'side.jpg'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(self.t / 'maya_phone.mp4'), '-frames:v', '1', '-vf', 'transpose=1', str(src)], check=True)
        out = Path(tempfile.mkdtemp())
        try: m.person_refs_from_image(src, out, 'x')
        except ValueError as e:                    # V0.9.49: a sideways face on a body across the frame may be someone lying down: it asks
            self.assertIn('LYING_OR_SIDEWAYS', str(e)); m.person_refs_from_image(src, out, 'x', orient='turn')
        import cv2
        shapes = [cv2.imread(str(f)).shape[:2] for f in out.glob('*.png')]
        self.assertTrue(shapes and all(h > w for h, w in shapes))

class SeveralPeoplePicked(Base):
    def test_who_row_picks_exactly_these_people_first_is_focus(self):
        self.s.add_character('Leo', pronoun='he')
        p = self.s.plan('they walk down the hall. Maya says "look at this"', people=['Maya', 'Grandpa'])
        self.assertEqual(p['action'], 'PLANNED'); self.assertEqual(p['cast'], [self.ids['Maya'], self.ids['Grandpa']])
        p = self.s.plan('make Grandpa look sad', people=['Grandpa', 'Maya'])
        self.assertEqual(set(p['cast']), {self.ids['Maya'], self.ids['Grandpa']})
        with self.assertRaisesRegex(sv.StudioError, 'UNKNOWN_PERSON'): self.s.plan('hi', people=['Nobody'])
    def test_line_never_left_dangling_in_the_action(self):
        self.assertEqual(sv.action_without_lines('they walk. Maya says "Look at this!"'), 'they walk.')
        self.assertEqual(sv.action_without_lines('Maya says "Hi" and laughs'), 'Maya laughs')
        self.assertEqual(sv.action_without_lines('Maya hugs Grandpa and Leo'), 'Maya hugs Grandpa and Leo')

class EmotionPerPerson(Base):
    def test_each_person_in_the_shot_has_their_own_emotion(self):
        for fmt in ('official', 'classic'):
            self.s.setting(prompt_format=fmt)
            p = self.s.plan('they sit together', mode='revise' if fmt == 'classic' else 'auto', people=['Maya', 'Grandpa'],
                            emotions={'Maya': ('laugh', 'normal'), 'Grandpa': ('sad', 'strong')})
            self.assertEqual(p['action'], 'PLANNED', p)
            import studio_acting_v0935 as ac                     # V0.9.35: played as visible acting by default
            self.assertIn(ac.phrase('laugh', 'normal'), p['prompt']); self.assertIn(ac.phrase('sad', 'strong'), p['prompt'])
            self.s.setting(acting='understated')
            q = self.s.plan('they sit together', mode='revise', people=['Maya', 'Grandpa'], emotions={'Maya': ('laugh', 'normal'), 'Grandpa': ('sad', 'strong')})
            import director_v0739 as dv_
            self.assertIn(dv_.emotion_phrase('laugh', 'normal'), q['prompt']); self.assertIn(dv_.emotion_phrase('sad', 'strong'), q['prompt'])
            self.s.setting(acting='expressive')
        with self.assertRaisesRegex(sv.StudioError, 'UNKNOWN_EMOTION'): self.s.plan('x', people=['Maya'], emotions={'Maya': ('zzz', 'normal')})

class MissedTakes(Base):
    def test_keep_most_recent_wins_and_attach_by_hand(self):
        p = self.shoot('Maya waves'); sh = p['shot']
        t2, t3 = self.s.more_takes(sh, 1, 3)
        # take 2 arrives normally; take 3 is "generated but not registered": pick it from ComfyUI/output by hand
        deliver_take(self.s, self.s.plan_record(self.s.state(), sh, t2), 'Duo01_take.mp4'); self.s.sync()
        f3 = deliver_take(self.s, self.s.plan_record(self.s.state(), sh, t3), 'Duo01_take.mp4', counter=7)
        self.s.analyze_pending()
        cands = self.s.output_candidates(sh, t3)
        self.assertTrue(any(c['file'] == f3.name and c['matches'] for c in cands), cands)
        r = self.s.attach_take(sh, t3, file=f3.name); self.assertTrue(r['verified'])
        self.s.analyze_pending()
        self.assertEqual(len(self.s.state()['shots'][sh]['takes']), 3)
        self.s.review(sh, 3, 'ACCEPTED'); self.s.review(sh, 1, 'ACCEPTED')
        self.assertEqual(next(c for c in self.s.timeline() if c['shot'] == sh)['take'], 1)       # the one kept last
        self.s.exclude(sh, True); self.s.review(sh, 2, 'ACCEPTED')
        self.assertEqual(next(c for c in self.s.timeline() if c['shot'] == sh)['take'], 2)       # keeping puts the shot back
    def test_uploaded_copy_without_metadata_needs_confirmation(self):
        p = self.s.plan('Maya waves'); sh = p['shot']
        bare = self.t / 'downloaded.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / 'Duo01_take.mp4'), '-map_metadata', '-1', '-c', 'copy', str(bare)], check=True)
        with self.assertRaisesRegex(sv.StudioError, 'TAKE_NEEDS_CONFIRMATION'): self.s.attach_take(sh, 1, upload=bare)
        r = self.s.attach_take(sh, 1, upload=bare, confirm=True); self.assertFalse(r['verified'])
        t = self.s.state()['shots'][sh]['takes'][0]; self.assertEqual(t['provenance'], 'CONFIRMED_BY_YOU_METADATA_DID_NOT_MATCH')
        with self.assertRaisesRegex(sv.StudioError, 'ALREADY_IN'): self.s.attach_take(sh, 1, upload=bare, confirm=True)

class ModelsAreThreadSafe(unittest.TestCase):
    def test_upload_and_background_measuring_at_the_same_time(self):
        """The user's "occasional error when I add another character": a photo processed while a take is being measured."""
        import threading, cv2
        a = cv2.resize(cv2.imread(str(ROOT / 'originals' / 'grandpa_original_full.png')), (768, 1344)); b = cv2.imread(str(ROOT / 'originals' / 'grandpa_original_upper.png'))
        c = cv2.rotate(a, cv2.ROTATE_90_CLOCKWISE); errs = []
        def work(ims):
            for _ in range(6):
                for im in ims:
                    try: m.faces(im); idn.embed(im); m.person_mask(im)
                    except Exception as e: errs.append(str(e)[:120])
        ts = [threading.Thread(target=work, args=(x,)) for x in ([a, b], [c, b], [b, a])]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(errs, [])

class ContinuityFollowThrough(Base):
    def test_next_shot_knows_how_the_previous_one_ends_in_the_movie(self):
        self.shoot('Maya and Grandpa stand together'); self.s.analyze_pending()
        p2 = self.s.plan('they keep talking')
        self.assertIn('The previous shot cuts away', p2['continuity'])
        self.assertIn('same side of the screen', p2['continuity'])
        story = self.s.story(self.s.state(), before=p2['shot'])
        self.assertEqual(story[-1]['at_cut']['method'], 'MEASURED_AT_THE_CUT')
        self.assertEqual(story[-1]['at_cut']['frame'], next(c for c in self.s.timeline() if c['shot'] == 1)['out'])
    def test_pinned_note_is_carried_and_last_frame_refused(self):
        self.shoot('Maya and Grandpa stand together'); self.s.analyze_pending()
        self.s.remember(1, 1, 'Maya is holding a red cup')
        self.assertIn('Keep in mind from the previous shot: Maya is holding a red cup', self.s.plan('they keep talking')['continuity'])
        with self.assertRaisesRegex(sv.StudioError, 'CLEAN_CHAIN'): self.s.remember(1, 1, 'use the last frame of this shot')
    def test_in_order_waits_for_your_keep(self):
        from test_studio_v081 import fake_comfy
        sent = []; self.s.storyboard(['Maya and Grandpa stand together', 'they keep talking'])
        self.s.start_chain(review=True)
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'sent')
        deliver_take(self.s, self.s.plan_record(self.s.state(), 1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'waiting_for_you')   # back, but not kept yet
        self.s.review(1, 1, 'REJECTED')
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'waiting')            # rejected: still waiting
        p = self.s.plan('they stand together again', mode='retake', target_shot=1); self.assertEqual(p['shot'], 1)
        deliver_take(self.s, p, 'Duo01_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'waiting_for_you')
        self.s.review(1, p['take'], 'ACCEPTED')
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'sent')               # your OK: shot 2 goes
        self.assertEqual(len(sent), 2)
    def deliver_black(self, plan):
        g = json.loads((self.s.root / 'plans' / plan['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        out = self.s.output_dir / f"{plan['prefix']}_00001-audio.mp4"
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / 'Duo01_take.mp4'), '-map_metadata', '-1', '-vf', 'lutrgb=r=0:g=0:b=0',
                        '-c:v', 'libx264', '-c:a', 'copy', '-metadata', 'prompt=' + json.dumps(api), '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
        settle(out)
    def test_overnight_takes_retry_and_moves_on(self):
        from test_studio_v081 import fake_comfy
        sent = []; op = fake_comfy(sent=sent); self.s.storyboard(['Maya and Grandpa stand together', 'they keep talking', 'Maya waves goodbye'])
        self.s.start_chain(takes=2, overnight=True); ch = self.s.state()['chain']
        self.assertTrue(ch['overnight']); self.assertFalse(ch['review']); self.assertEqual(ch['takes'], 2)
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent'); self.assertEqual(len(sent), 2, 'two takes of shot 1')
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting')
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        self.deliver_black(P(1, 1)); self.deliver_black(P(1, 2)); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent'); self.assertEqual(len(sent), 3, 'every take failed: one retry')
        retry = self.s.state()['chain']['log'][-1]; self.assertEqual(retry['shot'], 1)
        self.deliver_black(P(1, retry['take'])); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent'); self.assertEqual(len(sent), 5, 'still broken: the night moves on to shot 2')
        self.assertEqual(self.s.state()['chain']['skipped'], [1])
        deliver_take(self.s, P(2, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting', 'shot 2 has a take still on its way')
        deliver_take(self.s, P(2, 2), 'Shot02_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent'); self.assertEqual(len(sent), 7)
        for t in (1, 2): deliver_take(self.s, P(3, t), 'TEST_take.mp4', counter=t)
        self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=op), 'done')
        self.assertFalse(any(t['status'] == 'ACCEPTED' for sh in self.s.state()['shots'].values() for t in sh['takes']), 'overnight never approves')
    def test_a_broken_take_from_h3_is_named_and_pauses_the_chain(self):
        from test_studio_v081 import fake_comfy
        sent = []; self.s.storyboard(['Maya and Grandpa stand together', 'they keep talking'])
        self.s.start_chain()
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'sent')
        plan = self.s.plan_record(self.s.state(), 1, 1)
        g = json.loads((self.s.root / 'plans' / plan['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        out = self.s.output_dir / f"{plan['prefix']}_00001-audio.mp4"      # what H3 sends back when its output is NaN: a black video
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / 'Duo01_take.mp4'), '-map_metadata', '-1', '-vf', 'lutrgb=r=0:g=0:b=0',
                        '-c:v', 'libx264', '-c:a', 'copy', '-metadata', 'prompt=' + json.dumps(api), '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
        settle(out); notes = self.s.sync(); self.s.analyze_pending()
        t = self.s.state()['shots'][1]['takes'][0]
        self.assertEqual(t['analysis_error'], 'BROKEN_TAKE'); self.assertIsNone(t['analysis'])
        self.assertTrue(any('broken video' in n for n in notes), notes)
        n_events = len(self.s.events()) if hasattr(self.s, 'events') else None
        again = self.s.analyze_pending(); self.assertFalse(again[0] if isinstance(again, tuple) else again)   # not retried over and over
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'waiting_for_you')
        self.assertEqual(len(sent), 1)
        self.assertFalse(any(c['shot'] == 1 for c in self.s.timeline()))                  # never cut into the movie
    def test_storyboard_in_order_rewrites_each_shot_from_the_one_before(self):
        from test_studio_v081 import fake_comfy
        sent = []
        board = self.s.storyboard(['Maya and Grandpa stand together', 'they keep talking'])
        before = board[1]['continuity']
        self.s.start_chain()
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'sent')        # shot 1 goes
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'waiting')     # shot 2 waits for shot 1
        deliver_take(self.s, self.s.plan_record(self.s.state(), 1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'sent')
        p2 = self.s.plan_record(self.s.state(), 2, 1)
        self.assertNotEqual(p2['continuity'], before); self.assertIn('The previous shot cuts away', p2['continuity'])
        self.assertTrue(p2['continuity_from']['measured_at_cut'])
        # what was sent is exactly the refreshed plan (and its take still verifies against it)
        self.assertIn('The previous shot cuts away', json.dumps(sent[-1]))
        deliver_take(self.s, p2, 'Duo01_take.mp4'); self.s.sync()
        self.assertEqual(len(self.s.state()['shots'][2]['takes']), 1)
        self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'done')
        with self.assertRaisesRegex(sv.StudioError, 'ALREADY_SENT'): self.s.refresh_continuity(2, 1)


class UploadsRunInAHelper(Base):
    """The user's uploads 'disappeared': ComfyUI died while processing a video. Uploads now run in a helper process."""
    def routes(self):
        import studio_routes_v080 as R; return R
    def test_photo_is_added_through_the_helper(self):
        R = self.routes(); src = self.t / 'g.png'; shutil.copyfile(ROOT / 'originals' / 'grandpa_original_upper.png', src)
        cid = self.s.add_character('Leo', pronoun='he')
        r = R.ingest_in_helper(self.s, cid, src, True, None, None, False, comfy_root=self.t / 'ComfyUI')
        self.assertTrue(r['refs']); self.assertTrue(all(x in sv.Studio(self.s.root, self.t / 'ComfyUI').state()['refs'] for x in r['refs']))
    def test_a_crash_in_the_helper_is_reported_and_adds_nothing(self):
        R = self.routes(); src = self.t / 'g.png'; shutil.copyfile(ROOT / 'originals' / 'grandpa_original_upper.png', src)
        cid = self.s.add_character('Leo', pronoun='he'); before = len(self.s.state()['refs'])
        with self.assertRaisesRegex(sv.StudioError, 'PROCESSING_CRASHED.*segmentation fault'):
            R.ingest_in_helper(self.s, cid, src, True, None, None, False, comfy_root=self.t / 'ComfyUI', env={**os.environ, 'DIRECTOR_HELPER_TEST_CRASH': 'segv'})
        self.assertEqual(len(self.s.state()['refs']), before)
    def test_studio_errors_come_back_in_plain_words(self):
        R = self.routes(); src = self.t / 'g.png'; shutil.copyfile(ROOT / 'originals' / 'grandpa_original_upper.png', src)
        cid = self.s.add_character('Leo', pronoun='he')
        with self.assertRaisesRegex(sv.StudioError, 'CONFIRM_THIS_IS_YOUR_ORIGINAL_MEDIA'):
            R.ingest_in_helper(self.s, cid, src, False, None, None, False, comfy_root=self.t / 'ComfyUI')
    def test_a_crash_in_an_optional_step_is_skipped_and_the_upload_still_works(self):
        R = self.routes(); cid = self.s.add_character('Leo', pronoun='he')
        r = R.ingest_in_helper(self.s, cid, self.t / 'maya_phone.mp4', True, None, None, False, comfy_root=self.t / 'ComfyUI',
                               env={**os.environ, 'DIRECTOR_HELPER_TEST_CRASH': 'text'})
        self.assertTrue(r['refs']); self.assertTrue(any('caption/text removal was skipped' in w and 'clean_frames' in w for w in r['warnings']), r['warnings'])

class CleanChainCheckCannotCrash(Base):
    """V0.9.2.2 on Vast: OpenCV's ORB crashed (SIGSEGV) inside the Clean-Chain fingerprint of a generated take."""
    def setUp(self):
        super().setUp()
        p = self.s.plan('Maya waves'); self.take = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        import studio_cleanchain_v081 as cc; self.cc = cc
        self.frame = m.sample_frames(self.take, 3)[-1][1]                    # a frame of the generated take
    def test_normal_run_still_refuses_a_generated_frame(self):
        hit, note = self.cc.check_pictures_isolated([self.frame], [self.take], self.t / 'fp')
        self.assertIsNotNone(hit); self.assertIsNone(note)
    def test_a_crash_is_retried_with_safe_cpu_and_still_refuses(self):
        hit, note = self.cc.check_pictures_isolated([self.frame], [self.take], self.t / 'fp', env={**os.environ, 'DIRECTOR_CC_TEST_CRASH': 'orb'})
        self.assertIsNotNone(hit); self.assertIn('fast CPU paths off', note)
    def test_if_orb_always_crashes_the_whole_frame_check_still_refuses(self):
        hit, note = self.cc.check_pictures_isolated([self.frame], [self.take], self.t / 'fp', env={**os.environ, 'DIRECTOR_CC_TEST_CRASH': 'orb_always'})
        self.assertIsNotNone(hit); self.assertIn('detailed crop check of Clean-Chain was skipped', note)
    def test_an_original_still_passes_and_gets_added(self):
        cid = self.s.add_character('Leo', pronoun='he')
        self.assertTrue(self.s.add_media(cid, ROOT / 'originals' / 'grandpa_original_upper.png', attest_original=True))

class OriginalThatATakeWasMadeFrom(Base):
    """User: 'Its the clean first ref, not a generated one' - H3 copies its reference into frame 1 of a take."""
    def test_reference_file_matching_frame_1_is_recognised_as_yours(self):
        p = self.s.plan('Maya waves'); take = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        ref_file = self.s.input_dir / self.s.state()['refs'][p['refs'][0]]['input_name']
        self.assertIn(media_sha := m.sha256(ref_file), self.s.known_originals())
        # a NEW project on the same machine: the same reference file is still recognised as an original
        s2 = sv.Studio.create(self.t / 'proj2', 'Redone', comfy_root=self.t / 'ComfyUI')
        cid = s2.add_character('Girl', pronoun='she')
        copy = self.t / 'my_ref.png'; shutil.copyfile(ref_file, copy)
        s2._clean_chain_pixels(copy, media_sha)                       # no refusal
    def test_a_real_generated_frame_is_still_refused_in_a_new_project(self):
        p = self.s.plan('Maya waves'); take = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        import cv2
        fr = self.t / 'saved_last_frame.png'; cv2.imwrite(str(fr), m.sample_frames(take, 4)[-1][1])
        s2 = sv.Studio.create(self.t / 'proj2', 'Redone', comfy_root=self.t / 'ComfyUI')
        with self.assertRaisesRegex(sv.StudioError, 'REFUSED_PIXELS_COME_FROM_A_GENERATED_TAKE'):
            s2._clean_chain_pixels(fr, m.sha256(fr))

class StartFrameAndLength(Base):
    """V0.9.12: open a shot on one of YOUR original stills (pinned frame 0); a longer shot is generated longer;
    a long direction goes in whole (it used to be cut at 400 characters, mid-word)."""
    def test_start_frame_from_an_original_still(self):
        self.s.setting(prompt_format='official', fit_pictures=False)    # V0.9.69: the picture as it is (fitting: test_v0969)
        opts = self.s.start_frames(); self.assertTrue(opts)
        st = self.s.state(); R = st['refs']
        self.assertTrue(all(R[x['id']].get('variant', 'raw') == 'raw' and not R[x['id']].get('matched_from') for x in opts), 'never a cut-out or a matched copy')
        sf = next(x['id'] for x in opts if x['owner'] == self.ids['Maya'] and x['kind'] in ('full', 'upper'))
        p = self.s.plan('Maya walks towards the camera', people=['Maya'], start_frame=sf)
        self.assertEqual(p['anchors'], [sf]); self.assertEqual(p['start_frame'], sf); self.assertIn('first frame is already given', p['prompt'])
        api = cg.to_api_prompt(json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()))
        gi = next(v for v in api.values() if v['class_type'] == 'MiniMaxH3AddGuide')['inputs']
        self.assertEqual(api[gi['image'][0]]['class_type'], 'LoadImage'); self.assertEqual(api[gi['image'][0]]['inputs']['image'], R[sf]['input_name'])
        self.assertNotIn('audio', gi); self.assertEqual(gi['frame_idx'], 0)
        from test_studio_v081 import fake_comfy
        sent = []; self.s.generate(p['shot'], p['take'], url='http://x', opener=fake_comfy(sent=sent)); self.assertEqual(len(sent), 1)
        deliver_take(self.s, p, 'Shot02_take.mp4'); self.s.sync(); self.assertEqual(len(self.s.state()['shots'][p['shot']]['takes']), 1)
        rt = self.s.plan('again, slower', mode='retake', target_shot=p['shot']); self.assertEqual(rt['start_frame'], sf, 'a retake opens on the same picture')
        clean = next(r for r in R if R[r].get('variant') == 'clean')
        with self.assertRaisesRegex(sv.StudioError, 'START_FRAME_MUST_BE_ONE_OF_YOUR_ORIGINAL_STILLS'): self.s.plan('Maya waves', people=['Maya'], start_frame=clean)
        o = next(x for x in self.s.originals() if x['owner'] == self.ids['Maya'])
        with self.assertRaisesRegex(sv.StudioError, 'ALREADY_STARTS_ON_YOUR_VIDEO'): self.s.plan('she keeps walking', extend={'clip': 'x', 'owner': self.ids['Maya'], 'source_sha256': o['source_sha256']}, start_frame=sf)
    def test_end_on_a_position_from_an_original_still(self):
        self.s.setting(prompt_format='official', fit_pictures=False)    # V0.9.69: the picture as it is (fitting: test_v0969)
        opts = [x['id'] for x in self.s.start_frames() if x['owner'] == self.ids['Maya']]; a, b = opts[0], opts[1]
        p = self.s.plan('Maya walks to the left of the hallway', people=['Maya'], start_frame=a, end_frame=b)
        self.assertEqual(p['anchors'], [a, b]); self.assertEqual(p['anchor_at'], {a: 0, b: -1}); self.assertIn('last frame is already given as well', p['prompt'])
        api = cg.to_api_prompt(json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()))
        guides = {v['inputs']['frame_idx']: v['inputs'] for v in api.values() if v['class_type'] == 'MiniMaxH3AddGuide'}
        self.assertEqual(sorted(guides), [-1, 0]); R = self.s.state()['refs']
        self.assertEqual(api[guides[-1]['image'][0]]['inputs']['image'], R[b]['input_name'])
        chain = [api[guides[0]['positive'][0]]['class_type'], api[guides[-1]['positive'][0]]['class_type']]
        self.assertEqual(sorted(chain), ['MiniMaxH3AddGuide', 'MiniMaxH3ReferenceToVideo'], 'the two guides are chained')
        from test_studio_v081 import fake_comfy
        sent = []; self.s.generate(p['shot'], p['take'], url='http://x', opener=fake_comfy(sent=sent)); self.assertEqual(len(sent), 1)
        self.assertEqual(self.s.plan('again', mode='retake', target_shot=p['shot'])['end_frame'], b)
        with self.assertRaisesRegex(sv.StudioError, 'START_AND_END_FRAME_MUST_DIFFER'): self.s.plan('Maya waves', people=['Maya'], start_frame=a, end_frame=a)
        q = self.s.plan('Maya smiles', people=['Maya'], end_frame=b, mode='next'); self.assertIn('last frame is already given:', q['prompt']); self.assertIsNone(q['start_frame'])
    def test_a_longer_shot_is_generated_longer(self):
        p = self.s.plan('Maya walks slowly down the hallway, about 8 seconds', people=['Maya'])
        self.assertEqual(p['frames'], 209); self.assertTrue(any('generated 8.7 s long' in x for x in p['ref_choice']), p['ref_choice'])
        api = cg.to_api_prompt(json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()))
        self.assertEqual(next(v for v in api.values() if v['class_type'] == 'MiniMaxH3ReferenceToVideo')['inputs']['length'], 209)
        self.assertEqual(self.s.plan('Maya smiles, about 3 seconds', people=['Maya'])['frames'], 124)
    def test_a_long_direction_goes_in_whole(self):
        self.s.setting(prompt_format='official')
        T = ('Maya stands in the hallway holding her phone. She looks down at the screen and reads a message, her expression slowly changing from '
             'curiosity to worry. She glances over her shoulder towards the end of the hallway, then back at the phone, types a quick reply with her '
             'thumb, and slips the phone into her back pocket. Grandpa walks in from the far end of the hallway carrying a small cardboard box, stops '
             'a few steps away from her and holds it out. Maya takes the box and smiles.')
        p = self.s.plan(T, people=['Maya', 'Grandpa']); self.assertIn('holds it out', p['prompt']); self.assertIn('takes the box and smiles', p['prompt'])

class PromptRewriter(Base):
    """V0.9.13: Qwen rewrites your notes; a suggestion you keep, edit or discard. Checked like your own words."""
    def test_request_carries_people_place_and_state(self):
        req, names = self.s.rewrite_request('she fixes her hair while he walks in', people=['Maya', 'Grandpa'], mode='scene')
        self.assertEqual(sorted(names), ['Grandpa', 'Maya']); self.assertIn('Maya (she)', req['user']); self.assertIn('Grandpa (he)', req['user'])
        self.assertIn('"shots"', req['user']); self.assertIn('never mention reference photos', req['system'].lower())
    def test_shot_suggestion_checked(self):
        r = self.s.rewrite('Maya says "hi there" and waves', people=['Maya'], mode='shot',
                           reply='```json\n{"direction": "Maya stands on the left, looks at the camera, waves and says \\"hi there\\"."}\n```')
        self.assertIn('waves', r['direction']); self.assertEqual(r['warnings'], []); self.assertEqual(self.s.state()['shots'], {}, 'nothing is planned')
        r = self.s.rewrite('Maya says "hi there"', people=['Maya'], mode='shot', reply='{"direction": "Maya waves and says \\"hello\\"."}')
        self.assertTrue(any('changed or dropped your line' in w for w in r['warnings'])); self.assertTrue(any('added spoken words' in w for w in r['warnings']))
        with self.assertRaisesRegex(sv.StudioError, 'REWRITE_REFUSED_CLEAN_CHAIN'):
            self.s.rewrite('Maya waves', people=['Maya'], mode='shot', reply='{"direction": "Start from the last frame of the previous video and Maya waves."}')
        with self.assertRaisesRegex(sv.StudioError, 'REWRITE_REPLY_NOT_JSON'): self.s.rewrite('Maya waves', people=['Maya'], mode='shot', reply='Sure! Maya waves.')
    def test_qwen_looks_at_originals_and_the_shot_before(self):
        import tempfile as tf, studio_rewrite_v0913 as rw
        st = self.s.state(); C = [c for c in st['characters'].values()]
        items = self.s.rewrite_pictures(st, C)
        self.assertTrue(items and all('ORIGINAL' in x['label'] for x in items), [x['label'] for x in items])
        p = self.s.plan('Maya walks towards the camera', people=['Maya']); deliver_take(self.s, p, 'Shot02_take.mp4'); self.s.sync(); self.s.analyze_pending()
        st = self.s.state(); items = self.s.rewrite_pictures(st, C)
        last = items[-1]; self.assertIn('END OF THE PREVIOUS SHOT (generated)', last['label']); self.assertIn('never describe how anyone looks', last['label'])
        self.assertEqual(last['frame'], self.s.timeline(st)[-1]['out'] - 1)
        with tf.TemporaryDirectory() as d:
            req, names = self.s.rewrite_request('Maya waves', people=['Maya'], pictures_dir=d)
            self.assertTrue(req['images']); self.assertTrue(all(Path(x[1]).is_file() for x in req['images']))
            self.assertIn('NEVER describe anyone', req['system'])
            o = next(x for x in self.s.originals() if x['owner'] == self.ids['Maya'])
            self.s.extend(o['source_sha256'], 'she keeps walking')                      # makes the ending clip of your original
            req, _ = self.s.rewrite_request('Maya keeps walking', people=['Maya'], pictures_dir=d, extend_source=o['source_sha256'])
            self.assertIn("THE END OF THE DIRECTOR'S ORIGINAL VIDEO", req['images'][-1][0]); self.assertNotIn('(generated)', ' '.join(l for l, _ in req['images']))
            sf = next(x['id'] for x in self.s.start_frames() if x['owner'] == self.ids['Maya'])
            req, _ = self.s.rewrite_request('Maya waves', people=['Maya'], pictures_dir=d, start_frame=sf)
            self.assertTrue(any(l.startswith('START PICTURE') for l, _ in req['images'])); self.assertFalse(any('PREVIOUS SHOT' in l for l, _ in req['images']))
        self.assertEqual(self.s.rewrite_request('Maya waves', people=['Maya'])[0]['images'], [], 'no folder: text only')
    def test_qwen_model_choice(self):
        import studio_qwenmodel_v0916 as qm, tempfile as tf
        self.assertEqual(self.s.rewrite_request('Maya waves', people=['Maya'])[0]['model_id'], 'Qwen/Qwen3-VL-8B-Instruct')
        self.s.setting(qwen_model='32b')
        self.assertEqual(self.s.rewrite_request('Maya waves', people=['Maya'])[0]['model_id'], qm.MODELS['32b'])
        self.assertGreater(qm.need_mib(qm.MODELS['32b']), qm.need_mib('Qwen/Qwen3-VL-8B-Instruct'))
        with self.assertRaisesRegex(sv.StudioError, 'QWEN_MODEL_8B_32B_OR_27B'): self.s.setting(qwen_model='70b')
        p = self.s.plan('Maya walks towards the camera, then Maya waves', people=['Maya']); deliver_take(self.s, p, 'Shot02_take.mp4'); self.s.sync(); self.s.analyze_pending()
        with tf.TemporaryDirectory() as d:
            jobs = self.s.check_requests(self.s.pending_checks(), d)
        self.assertEqual(jobs[0]['request']['model_id'], qm.MODELS['32b'])
        os.environ['DIRECTOR_REWRITE_MODEL'] = 'Qwen/Custom'
        try: self.assertEqual(self.s.rewrite_request('Maya waves', people=['Maya'])[0]['model_id'], 'Qwen/Custom', 'an environment override wins')
        finally: del os.environ['DIRECTOR_REWRITE_MODEL']
        self.assertIn(qm.downloaded('8b'), (True, False))
    def test_scene_suggestion_then_you_plan_it(self):
        reply = json.dumps({'shots': [
            {'framing': 'wide', 'people': ['Maya'], 'direction': 'Maya stands alone in the hallway, looking at her phone.'},
            {'framing': 'two_shot', 'people': ['Maya', 'Grandpa'], 'direction': 'Grandpa walks up behind Maya on the right; Maya fixes her hair.'},
            {'framing': 'close_up', 'people': ['Maya'], 'direction': 'Maya turns to Grandpa and says "You scared me!"'}]})
        r = self.s.rewrite('Maya on her phone, then Grandpa sneaks up while she fixes her hair, then she says "You scared me!"', people=['Maya', 'Grandpa'], mode='scene', reply=reply)
        self.assertEqual([x['framing'] for x in r['shots']], ['wide', 'two_shot', 'close_up']); self.assertEqual(r['warnings'], [])
        with self.assertRaisesRegex(sv.StudioError, 'REWRITE_UNKNOWN_PERSON'):
            self.s.rewrite('x', people=['Maya'], mode='scene', reply='{"shots": [{"framing": "wide", "people": ["Bob"], "direction": "Bob walks in slowly."}]}')
        r['shots'][1]['direction'] += ' She smiles.'                                 # you edit it before planning
        res = self.s.plan_written_scene('notes', r['shots'])
        ps = res['plans']; self.assertEqual(len(ps), 3); self.assertTrue(all(p['action'] == 'PLANNED' for p in ps))
        self.assertEqual(ps[0]['cast'], [self.ids['Maya']]); self.assertEqual(sorted(ps[1]['cast']), sorted([self.ids['Maya'], self.ids['Grandpa']]))
        self.assertIn('She smiles', ps[1]['text']); self.assertIn('already happened, not shown again', ps[1]['prompt'])
        self.assertEqual(ps[2]['spec'].get('framing'), 'close_up'); self.assertEqual([l['speaker'] for l in ps[2]['spec']['dialogue']], [self.ids['Maya']])
        self.assertEqual(ps[1]['written_by'], 'you_from_qwen')

class DidItDoWhatIAsked(Base):
    """V0.9.15: Qwen watches a take and answers the direction point by point. A hint on the card, never an approval."""
    def test_points_from_a_direction(self):
        import studio_check_v0915 as ck
        pts = ck.points(['waist-up two-shot of Maya and Grandpa. Grandpa walks in behind Maya, then Maya fixes her hair and says "hi"'], {})
        self.assertEqual(pts, ['Grandpa walks in behind Maya', 'Maya fixes her hair'], pts)
        r = ck.read_reply('```json {"answers": [{"n": 1, "seen": "yes", "at": 1.52, "evidence": "Grandpa steps in behind her"}, {"n": 2, "seen": "maybe"}]} ```', pts)
        self.assertEqual(r, [{'point': pts[0], 'seen': 'yes', 'at': 1.5, 'evidence': 'Grandpa steps in behind her'},
                             {'point': pts[1], 'seen': 'unclear', 'at': None, 'evidence': ''}])
        self.assertEqual([x['seen'] for x in ck.read_reply('no json here', pts)], ['unclear', 'unclear'])
        self.assertAlmostEqual(ck.score({'points': r}), 0.75)
    def test_check_a_take_then_it_shows_and_nudges_the_ranking(self):
        import tempfile as tf
        p = self.s.plan('Maya walks towards the camera, then Maya waves', people=['Maya']); deliver_take(self.s, p, 'Shot02_take.mp4'); self.s.sync(); self.s.analyze_pending()
        q = self.s.plan('again', mode='retake', target_shot=p['shot']); deliver_take(self.s, q, 'Shot02_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
        todo = self.s.pending_checks(); self.assertEqual(len(todo), 2); self.assertEqual(todo[0][2], ['Maya walks towards the camera', 'Maya waves'])
        with tf.TemporaryDirectory() as d:
            jobs = self.s.check_requests(todo, d); self.assertEqual(len(jobs), 2)
            self.assertGreaterEqual(len(jobs[0]['request']['frames']), 3); self.assertIn('2. Maya waves', jobs[0]['request']['prompt'])
            a, b = jobs[0]['times'][1], jobs[0]['times'][-1]
            good = json.dumps({'answers': [{'n': 1, 'seen': 'yes', 'at': a, 'evidence': 'she walks in'}, {'n': 2, 'seen': 'yes', 'at': b, 'evidence': 'her hand is up'}]})
            bad = json.dumps({'answers': [{'n': 1, 'seen': 'yes', 'at': a, 'evidence': 'she walks in'}, {'n': 2, 'seen': 'no'}]})
            n = self.s.record_checks(jobs, {f"{p['shot']}:{q['take']}": good, f"{p['shot']}:{p['take']}": bad})
        self.assertEqual(n, 2); self.assertEqual(self.s.pending_checks(), [], 'checked once')
        st = self.s.state(); T = {t['take']: t for t in st['shots'][p['shot']]['takes']}
        self.assertEqual([x['seen'] for x in T[p['take']]['check']['points']], ['yes', 'no'])
        self.assertGreater(self.s.rank_score(st, T[q['take']], p['shot']) - self.s.rank_score(st, T[p['take']], p['shot']), 0.1, 'did what you asked ranks a little higher')
        self.assertFalse(any(t['status'] == 'ACCEPTED' for t in T.values()), 'never an approval')
        card = next(t for sh in self.s.summary()['shots'] if sh['shot'] == p['shot'] for t in sh['takes'] if t['take'] == p['take'])
        self.assertEqual(card['check']['points'][1]['seen'], 'no')
        self.s.setting(direction_check=False); self.assertEqual(self.s.pending_checks(), [])

class PoseControlTest(Base):
    """tools/pose_test_v0915.py: the plan's own workflow + YOUR original video -> SDPose -> H3 Fun ControlNet (one test take)."""
    def test_the_test_workflow(self):
        sys.path.insert(0, str(Path(sv.__file__).parent / 'tools')); import pose_test_v0915 as pt
        p = self.s.plan('Maya walks towards the camera', people=['Maya'])
        g, api = self.s.api_prompt(p['shot'], p['take'])
        out = pt.build(api, 'director_studio/x/pose_src.mp4', 'PoseTest_x_S01_T01', 1.2)
        cn = out['901']['inputs']; self.assertEqual(out[cn['model'][0]]['class_type'], 'UNETLoader'); self.assertEqual(cn['strength'], 1.2)
        self.assertEqual(out[cn['control_video'][0]]['class_type'], 'SDPoseDrawKeypoints')
        self.assertEqual(out[cn['vae'][0]]['inputs']['vae_name'], 'minimax_h3_video_vae_fp16.safetensors')
        for v in out.values():
            if v['class_type'] in ('BasicScheduler', 'BasicGuider'): self.assertEqual(v['inputs']['model'], ['901', 0])
        h3 = next(v for v in out.values() if v['class_type'] == 'MiniMaxH3ReferenceToVideo')
        self.assertEqual(h3['inputs']['prompt'], p['prompt'], 'the plan\'s own prompt and references')
        self.assertEqual(sorted(v['inputs']['filename_prefix'] for v in out.values() if v['class_type'] == 'VHS_VideoCombine'),
                         ['PoseTest_x_S01_T01', 'PoseTest_x_S01_T01_POSE'])
        self.assertFalse(any(k.startswith('ref_videos.') and isinstance(v2, list) and out[v2[0]]['class_type'] == 'LoadVideo'
                             for v in out.values() for k, v2 in v['inputs'].items()), 'the pose video is never a reference')
        take = deliver_take(self.s, p, 'Duo01_take.mp4')
        pt.COMFY = self.s.comfy
        with self.assertRaisesRegex(SystemExit, 'Clean-Chain'): pt.pose_source(take, 'x', 124)
        with self.assertRaisesRegex(SystemExit, 'Clean-Chain'): pt.pose_source(EV / 'Duo01_take.mp4', 'x', 124)   # an H3 take, wherever it is
        o = next(x for x in self.s.originals() if x['owner'] == self.ids['Maya'])
        rel, sha = pt.pose_source(self.s.root / 'uploads' / o['file'], 'x', 124)   # YOUR original: accepted
        self.assertLessEqual(m.probe(self.s.comfy / 'input' / rel)['frames'], 124); self.assertEqual(m.probe(self.s.comfy / 'input' / rel)['width'], 576)

class ExtendThenThePageStillLoads(Base):
    """V0.9.2.4 on Vast: after Extend, GET /p/<project> failed (KeyError 'understood_as' on the source shot)."""
    def test_extend_generate_and_continue(self):
        o = next(x for x in self.s.originals() if x['owner'] == self.ids['Maya'])
        p = self.s.extend(o['source_sha256'], 'she keeps walking')
        self.assertEqual(p['action'], 'PLANNED'); self.assertTrue(self.s.summary()['shots'])
        self.s.analyze_pending(); deliver_take(self.s, self.s.plan_record(self.s.state(), p['shot'], p['take']), 'TEST_take.mp4')
        self.s.sync(); self.s.analyze_pending()
        sm = self.s.summary(); self.assertEqual(len(sm['timeline']), 2)
        src = next(sh for sh in sm['shots'] if sh['plans'][0]['take'] == 1 and any(t.get('source') for t in sh['takes']))
        self.assertTrue(src['plans'][0]['understood_as'])
        p3 = self.s.plan('she smiles at the camera'); self.assertEqual(p3['action'], 'PLANNED')
        self.s.summary(); self.s.story(self.s.state())

def speech_wav(path, seconds=14, lead=3.0, seed=1):
    """A speech-like test recording: voiced syllables with short gaps and a few pauses, after silence."""
    import wave
    sr = 44100; rng = np.random.default_rng(seed); x = np.zeros(int(sr * (seconds + lead + 2)))
    pos = lead
    while pos < lead + seconds:
        L = rng.uniform(0.12, 0.3); f0 = rng.uniform(110, 220); i0 = int(pos * sr); tt = np.arange(int(L * sr)) / sr
        x[i0:i0 + len(tt)] += np.sin(np.pi * tt / L) ** 2 * (0.15 * np.sin(2 * np.pi * f0 * tt) + 0.09 * np.sin(4 * np.pi * f0 * tt) + 0.03 * rng.standard_normal(len(tt)))
        pos += L + (rng.uniform(0.4, 0.8) if rng.random() < 0.15 else rng.uniform(0.03, 0.1))
    x += 0.003 * rng.standard_normal(len(x))
    w = wave.open(str(path), 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes()); w.close()
    return path

class VoiceReferences(Base):
    def wav(self): return speech_wav(self.t / 'maya_voice.wav')
    def test_common_formats_and_a_video_soundtrack(self):
        src = self.wav()
        for ext, args in (('.mp3', ['-c:a', 'libmp3lame']), ('.m4a', ['-c:a', 'aac']), ('.ogg', ['-c:a', 'libopus']), ('.flac', ['-c:a', 'flac'])):
            f = self.t / ('v' + ext); subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src), *args, str(f)], check=True)
            rid = self.s.add_voice(self.ids['Maya'], f, attest_permission=True)
            r = self.s.state()['refs'][rid]; self.assertEqual(r['kind'], 'voice'); self.assertGreater(r['speech_seconds'], 4)
            self.assertTrue(5 <= r['seconds'] <= 15.5, r['seconds'])
        vid = self.t / 'phone_talk.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=320x568:d=19', '-i', str(src), '-shortest',
                        '-c:v', 'libx264', '-c:a', 'aac', str(vid)], check=True)
        rid = self.s.add_voice(self.ids['Grandpa'], vid, attest_permission=True)
        self.assertEqual(self.s.state()['characters'][self.ids['Grandpa']]['voice_ref'], rid)
    def test_permission_speech_and_clean_chain(self):
        with self.assertRaisesRegex(sv.StudioError, 'PERMISSION'): self.s.add_voice(self.ids['Maya'], self.wav())
        quiet = self.t / 'quiet.wav'; speech_wav(quiet, seconds=1.5)
        with self.assertRaisesRegex(sv.StudioError, 'NOT_ENOUGH_CLEAR_SPEECH'): self.s.add_voice(self.ids['Maya'], quiet, attest_permission=True)
        p = self.s.plan('Maya waves'); take = deliver_take(self.s, p, 'TEST_take.mp4'); self.s.sync()
        ripped = self.t / 'ripped.mp3'                                       # the sound of a generated take, re-encoded and quieter
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(take), '-vn', '-map_metadata', '-1', '-af', 'volume=0.6', '-c:a', 'libmp3lame', str(ripped)], check=True)
        with self.assertRaisesRegex(sv.StudioError, 'REFUSED_SOUND_COMES_FROM_A_GENERATED_TAKE'): self.s.add_voice(self.ids['Maya'], ripped, attest_permission=True)
        with self.assertRaisesRegex(sv.StudioError, 'REFUSED'): self.s.add_voice(self.ids['Maya'], take, attest_permission=True)
    def test_voice_goes_to_h3_as_audio_reference_when_they_speak(self):
        self.s.setting(prompt_format='official')
        rid = self.s.add_voice(self.ids['Maya'], self.wav(), attest_permission=True)
        p = self.s.plan('Maya says "I never told anyone about this" while Grandpa listens')
        self.assertEqual(p['audios'], [rid])
        pr = p['prompt']
        self.assertIn('<Audio 1> is the voice-timbre reference for <Subject 2> (S1)', pr)
        self.assertIn('[reference generation + audio reference]', pr); self.assertIn('<Audio 1>: reference', pr)
        self.assertIn('speaking in the same voice referenced from <Audio 1>', pr)
        self.assertIn('Do not carry the original dialogue from the reference audio', pr)
        self.assertIn('Maya speaks while Grandpa listens', pr)
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        la = [v for v in api.values() if v['class_type'] == 'LoadAudio']; self.assertEqual(len(la), 1)
        h3 = next(v for v in api.values() if v['class_type'] == 'MiniMaxH3ReferenceToVideo')
        self.assertIn('ref_audios.ref_audio_0', h3['inputs']); self.assertNotIn('ref_video_audios.ref_video_audio_0', h3['inputs'])
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        self.assertEqual(len(self.s.state()['shots'][p['shot']]['takes']), 1)              # its embedded workflow matches, voice included
        self.assertEqual(self.s.plan('Grandpa nods quietly')['audios'], [])               # nobody speaks: no voice reference
        self.s.setting(voice_audio=False); self.assertEqual(self.s.plan('Maya says "hello"')['audios'], [])
        self.s.setting(voice_audio=True); self.s.set_voice(self.ids['Maya'], None); self.assertEqual(self.s.plan('Maya says "hello"')['audios'], [])
    def test_an_undeclared_audio_in_a_workflow_is_refused(self):
        rid = self.s.add_voice(self.ids['Maya'], self.wav(), attest_permission=True)
        p = self.s.plan('Maya says "hello there"')
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text())
        with self.assertRaisesRegex(cg.GraphError, 'FORBIDDEN|DECLARED'):
            cg.validate_director_graph(g, {self.s.state()['refs'][r]['input_name']: self.s.state()['refs'][r]['sha256'] for r in p['refs']}, require_capture=False)
    def test_classic_wording(self):
        rid = self.s.add_voice(self.ids['Maya'], self.wav(), attest_permission=True)
        p = self.s.plan('Maya says "hello there"')
        self.assertIn("Maya's voice: the same voice as reference audio 1 (its sound only, never its words).", p['prompt'])

class PromptEnhancer(Base):
    def test_any_sentence_works_and_nothing_is_invented(self):
        import studio_enhance_v093 as en, random
        rng = random.Random(3); words = ['Maya', 'walks', 'then', 'hug', 'the', 'cinematic', '"hi there"', 'sits', 'down', ',', ';', '李娜', '', 'x' * 300]
        for _ in range(300):
            t = ' '.join(rng.choice(words) for _ in range(rng.randint(0, 25)))
            r = en.enhance(t, move=rng.choice([None, 'push_in', 'static', 'nonsense']))
            out = ' '.join(r['extra'] + r['sound'] + r['style'])
            self.assertNotIn('"', out); self.assertNotIn('Maya', out); self.assertNotIn('hi there', out)
            self.assertNotRegex(out.lower(), r'last frame|previous take|generated')
    def test_spoken_words_are_never_read_as_actions(self):
        import studio_enhance_v093 as en
        self.assertNotIn('running', en.enhance('Maya says "we should run"')['changes'])
    def test_plan_gets_physical_detail_and_sound(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya walks towards Grandpa, then they hug', mode='next')
        self.assertIn('walking', p['enhanced']); self.assertIn('hugging', p['enhanced'])
        self.assertIn('Maya walks towards Grandpa, then they hug.', p['prompt'])            # your words, unchanged
        self.assertIn('weight shifts from foot to foot', p['prompt']); self.assertIn('fabric rustling', p['prompt'])
        self.assertEqual(p['prompt'].count('"'), 0)
        self.s.setting(enhance=False)
        q = self.s.plan('Maya walks towards Grandpa, then they hug', mode='next')
        self.assertNotIn('weight shifts from foot to foot', q['prompt']); self.assertEqual(q['enhanced'], [])
    def test_long_direction_stays_inside_h3_limits(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya walks in, sits down, drinks her coffee, looks at Grandpa, smiles, laughs, stands up, waves and leaves ' * 4, mode='next')
        self.assertEqual(p['action'], 'PLANNED'); self.assertLess(len(p['prompt']), 6000)

class ColourMatching(Base):
    def test_references_are_matched_to_the_place_and_originals_untouched(self):
        import cv2
        before = {r: m.sha256(self.s.input_dir / x['input_name']) for r, x in self.s.state()['refs'].items() if x['kind'] in ('face', 'upper', 'full')}
        self.s.setting(match_refs=True)
        p = self.s.plan('Maya and Grandpa stand together', mode='next')
        st = self.s.state(); R = st['refs']
        matched = [r for r in p['refs'] if R[r].get('matched_from')]
        self.assertTrue(matched); self.assertTrue(any('colour-matched' in w for w in p['ref_choice']))
        plate = next(r for r in p['refs'] if R[r]['kind'] == 'location'); self.assertNotIn(plate, matched)
        for r in matched:
            sh = R[r]['shift']; self.assertTrue(abs(sh['da']) <= 8 and abs(sh['db']) <= 8 and abs(sh['dL']) <= 12)
            self.assertTrue((self.s.input_dir / R[r]['input_name']).is_file())
            if R[r].get('variant') == 'clean':                                 # the grey backdrop stays exactly grey
                im = cv2.imread(str(self.s.input_dir / R[r]['input_name'])); self.assertEqual(im[2, 2].tolist(), [128, 128, 128])
        self.assertEqual(before, {r: m.sha256(self.s.input_dir / R[r]['input_name']) for r in before})   # originals' stills unchanged
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        self.assertEqual(len(self.s.state()['shots'][p['shot']]['takes']), 1)
        q = self.s.plan('Maya and Grandpa stand together', mode='next')                # matched copies are reused, never re-matched
        self.assertEqual(sorted(x for x in q['refs'] if R.get(x, {}).get('matched_from')), sorted(matched))
        self.s.setting(match_refs=False)
        self.assertFalse(any(self.s.state()['refs'][r].get('matched_from') for r in self.s.plan('Maya waves', mode='next')['refs']))
    def test_an_extension_is_graded_to_the_end_of_your_original(self):
        o = next(x for x in self.s.originals() if x['owner'] == self.ids['Maya'])
        p = self.s.extend(o['source_sha256'], 'she keeps walking'); self.s.analyze_pending()
        bright = self.t / 'bright.mp4'
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / 'TEST_take.mp4'), '-vf', 'eq=brightness=0.12:saturation=1.4',
                        '-c:v', 'libx264', '-c:a', 'copy', '-map_metadata', '-1', '-metadata', 'prompt=' + json.dumps(api),
                        '-movflags', '+faststart+use_metadata_tags', str(self.s.output_dir / f"{p['prefix']}_00001-audio.mp4")], check=True)
        settle(self.s.output_dir / f"{p['prefix']}_00001-audio.mp4"); self.s.sync(); self.s.analyze_pending()
        self.assertEqual(len(self.s.timeline()), 2)
        r = self.s.render()
        seg = next(e for e in reversed(self.s.state()['events']) if e['kind'] == 'RENDERED')['payload']['segments']
        self.assertNotIn('grade', seg[0]); self.assertNotIn('color', seg[0])         # your original is never graded
        self.assertEqual(seg[1]['color']['target'], 'the end of your original video')      # V0.9.33: frame by frame, in Lab
        self.s.setting(steady_color=False, match_originals=False)                         # the older one-step grade is still there
        self.s.render()
        seg = next(e for e in reversed(self.s.state()['events']) if e['kind'] == 'RENDERED')['payload']['segments']
        self.assertEqual(seg[1].get('grade', {}).get('method'), 'BOUNDED_MEAN_STD_MATCH_TO_THE_END_OF_YOUR_ORIGINAL_VIDEO')

class NewABOptions(Base):
    def test_enhancer_and_colour_match_ab(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya walks towards Grandpa', mode='next')
        r = self.s.ab_test(p['shot'], 'enhance'); st = self.s.state()
        a, b = self.s.plan_record(st, p['shot'], r['a']['take']), self.s.plan_record(st, p['shot'], r['b']['take'])
        self.assertIn('weight shifts from foot to foot', a['prompt']); self.assertNotIn('weight shifts from foot to foot', b['prompt']); self.assertEqual(a['seed'], b['seed'])   # (the 🏃 lively closing line also says 'weight shifts': that is not the enhancer)
        r = self.s.ab_test(p['shot'], 'match_refs'); st = self.s.state()
        a, b = self.s.plan_record(st, p['shot'], r['a']['take']), self.s.plan_record(st, p['shot'], r['b']['take'])
        self.assertTrue(any(st['refs'][x].get('matched_from') for x in a['refs'])); self.assertFalse(any(st['refs'][x].get('matched_from') for x in b['refs']))

class TakesMeasuredInAHelper(Base):
    def measure(self, crash=None):
        p = self.s.plan('Maya waves', mode='next'); deliver_take(self.s, p, 'Duo01_take.mp4')
        s = sv.Studio(self.s.root, self.t / 'ComfyUI'); s.isolate = True
        if crash: os.environ['DIRECTOR_HELPER_TEST_CRASH'] = crash
        try: s.sync(); s.analyze_pending()
        finally: os.environ.pop('DIRECTOR_HELPER_TEST_CRASH', None)
        t = s.state()['shots'][p['shot']]['takes'][0]; return s, p, t
    def test_normal(self):
        s, p, t = self.measure()
        self.assertTrue(t['analysis']); self.assertTrue(any(c['shot'] == p['shot'] for c in s.timeline()))
        self.assertFalse(any('MEASURED_' in c for c in t['analysis'].get('checks', [])))
    def test_crash_then_safe_cpu(self):
        s, p, t = self.measure('measure')
        self.assertTrue(any('MEASURED_SAFELY' in c for c in t['analysis']['checks']), t['analysis']['checks'])
    def test_crash_every_time_still_gets_into_the_movie(self):
        s, p, t = self.measure('measure_always')
        self.assertTrue(any('MEASURED_REDUCED' in c for c in t['analysis']['checks']))
        self.assertTrue(any(c['shot'] == p['shot'] for c in s.timeline()))

class ReportAProblem(Base):
    def test_report_has_what_is_needed_and_no_media(self):
        import studio_report_v094 as rep
        p = self.s.plan('Maya waves', mode='next'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        rep.note('internal_error', 'KeyError: understood_as at studio_v080.py:1931 summary')
        z = self.t / 'r.zip'
        names = rep.build(z, package_root=ROOT, comfy_root=self.t / 'ComfyUI', studio=self.s, health={'ok': True}, client={'errors': [{'msg': 'x'}]})
        self.assertIn('project.json', names); self.assertIn('recent_errors.json', names); self.assertIn('versions.json', names)
        zz = zipfile.ZipFile(z); proj = json.loads(zz.read('project.json'))
        self.assertTrue(proj['summary_ok']); self.assertEqual(proj['counts']['takes'], 1)
        self.assertIn('KeyError', zz.read('recent_errors.json').decode())
        self.assertFalse(any(Path(n).suffix.lower() in rep.MEDIA_EXT for n in names))
        self.assertLess(z.stat().st_size, 2_000_000)
    def test_a_broken_summary_is_reported_with_its_traceback(self):
        import studio_report_v094 as rep
        self.s.summary = lambda: (_ for _ in ()).throw(KeyError('understood_as'))
        proj = rep.project_part(self.s)
        self.assertIn("KeyError: 'understood_as'", proj['summary_error'])

class SelfCheck(Base):
    def test_good_and_broken_projects(self):
        import studio_routes_v080 as R
        self.assertEqual(R.check_project(self.s), {'ok': True})
        import studio_v080 as sv_
        orig = sv_.Studio.summary
        try:
            sv_.Studio.summary = lambda self: {}['understood_as']
            r = R.check_project(sv.Studio(self.s.root, self.t / 'ComfyUI'))
        finally: sv_.Studio.summary = orig
        self.assertFalse(r['ok']); self.assertIn("KeyError: 'understood_as'", r['error']); self.assertTrue(r['where'])

class ClipSoundNumbering(Base):
    """H3 labels only clips WITH sound as <Audio N>, in clip order (ComfyUI nodes_minimax_h3)."""
    def test_silent_clip_gets_no_audio_label_and_a_clip_with_sound_does(self):
        self.s.setting(prompt_format='official', voice_refs=True)
        p = self.s.plan('Maya says "hello there"', people=[self.ids['Maya']])
        self.assertTrue(p.get('videos')); self.assertNotIn('from <Video 1>', p['prompt'])           # her phone clip has no sound
        self.assertNotIn('+ audio reference]', p['prompt'])
        r = self.s.state()['refs'][p['videos'][0]]; sv.Studio._SOUND_CACHE[r['sha256']] = True       # the same clip, with sound
        try:
            q = self.s.plan('Maya says "hello again"', people=[self.ids['Maya']], mode='next')
            self.assertIn('<Audio 1> is the voice-timbre reference for', q['prompt']); self.assertIn('from <Video 1>', q['prompt'])
            self.assertIn('speaking in the same voice referenced from <Audio 1>', q['prompt'])
        finally: sv.Studio._SOUND_CACHE.pop(r['sha256'], None)
    def test_numbering_follows_the_clips_with_sound(self):
        import studio_prompts_v094 as pv
        st = self.s.state(); m = self.ids['Maya']
        p = self.s.plan('Maya says "hello"', people=[m]); clip = p['videos'][0]
        st = self.s.state(); st['settings']['voice_refs'] = True; st['settings']['prompt_format'] = 'official'
        st['refs']['place_clip'] = {**st['refs'][clip], 'owner': next(iter(st['locations'])), 'audio': True}
        st['refs']['silent_clip'] = {**st['refs'][clip], 'audio': False}
        st['refs'][clip] = {**st['refs'][clip], 'audio': True}
        rec = self.s.plan_record(st, p['shot'], p['take'])
        pr = pv.compose_official(st, rec['spec'], rec['cast'], rec.get('location'), rec['refs'], None, videos=['place_clip', 'silent_clip', clip], frames=124)
        self.assertIn('<Audio 1> is the original sound of <Video 1>', pr)                           # place clip first
        self.assertIn('<Audio 2> is the voice-timbre reference for', pr); self.assertIn('from <Video 3>', pr)   # the silent <Video 2> has no audio
        self.assertNotIn('<Audio 3>', pr)

class ShortReferenceClips(Base):
    """Reference clips are 73 frames (H3's 17k+5 grid, about 3 s): half the memory of the old 5 s clips."""
    def test_new_clips_are_73_frames(self):
        st = self.s.state(); clip = next(r for r in st['refs'].values() if r['kind'] == 'ref_clip')
        self.assertLessEqual(m.probe(self.s.input_dir / clip['input_name'])['frames'], m.REF_CLIP_FRAMES)
    def test_an_older_5_second_clip_gets_a_73_frame_copy(self):
        st = self.s.state(); old = next(k for k, r in st['refs'].items() if r['kind'] == 'ref_clip')
        f = self.s.input_dir / st['refs'][old]['input_name']; long_f = f.with_name('long_' + f.name)
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-stream_loop', '2', '-i', str(f), '-t', '5', '-c:v', 'libx264', '-an', str(long_f)], check=True)
        r = dict(st['refs'][old]); r.pop('seq', None)
        self.s._append('REF_ADDED', {**r, 'id': 'ref_old5s', 'file': long_f.name, 'input_name': str(Path(r['input_name']).with_name(long_f.name)),
                                     'sha256': m.sha256(long_f), 'seconds': 5.0})
        self.s._append('REF_REMOVED', {'id': old, 'owner': r['owner']})
        p = self.s.plan('Maya waves', people=[self.ids['Maya']])
        st = self.s.state(); v = st['refs'][p['videos'][0]]
        self.assertEqual(v['capped_from'], 'ref_old5s'); self.assertLessEqual(m.probe(self.s.input_dir / v['input_name'])['frames'], m.REF_CLIP_FRAMES)
        self.assertTrue(v['provenance'].startswith('USER_ATTESTED')); self.assertTrue(long_f.is_file())          # the old clip is untouched
        q = self.s.plan('Maya smiles', people=[self.ids['Maya']], mode='next')
        self.assertEqual(q['videos'], p['videos'])                                                              # made once, then reused
        self.s.api_prompt(p['shot'], p['take'])                                                                 # the workflow verifies the new file

class EarlierActionsAreNotRepeated(Base):
    """Shot 2's "she fixes her hair" must not be in shot 5's prompt: H3 would do it again. The Director still remembers it."""
    def test_earlier_actions_stay_out_of_later_prompts(self):
        self.s.setting(prompt_format='official')
        for t in ['Maya walks towards the camera', 'Maya fixes her hair', 'Maya smiles at the camera', 'Maya looks around the hallway', 'Maya waves goodbye']:
            p = self.s.plan(t, people=['Maya'], mode='next')
        self.assertNotIn('fixes her hair', p['prompt'].lower()); self.assertNotIn('walks towards', p['prompt'])
        self.assertIn('Maya fixes her hair', [e['text'] for e in self.s.story(self.s.state(), before=p['shot'])])
        self.assertIn('wav', p['prompt'].lower())                                                   # this shot's own action is there
    def test_abandoned_plans_are_not_remembered(self):
        self.s.setting(prompt_format='official')
        self.shoot('Maya walks towards the camera', people=['Maya'])
        left = self.s.plan('Maya puts on the red hat', people=['Maya'], mode='next')            # planned, never generated
        p3 = self.s.plan('Maya waves', people=['Maya'], mode='next')                            # (while planning: still counts)
        self.assertIn('red hat', p3['prompt'])
        deliver_take(self.s, p3, 'Duo01_take.mp4', counter=3); self.s.sync()                    # the film moves past the leftover
        p4 = self.s.plan('Maya smiles', people=['Maya'], mode='next')
        self.assertNotIn('red hat', p4['prompt'])
        self.assertNotIn(left['shot'], [e['shot'] for e in self.s.story(self.s.state(), before=p4['shot'])])
    def test_lasting_changes_carry_over_as_state(self):
        self.s.setting(prompt_format='official')
        for t in ['Maya walks towards the camera', 'Maya puts on the red hat', 'Maya fixes her hair', 'Maya waves']:
            p = self.s.plan(t, people=['Maya'], mode='next')
        self.assertIn('Maya is wearing the red hat', p['prompt']); self.assertIn('not an action to perform', p['prompt'])
        self.assertNotIn('puts on', p['prompt']); self.assertNotIn('fixes her hair', p['prompt'].lower())
        q = self.s.plan('Maya takes off the red hat', people=['Maya'], mode='next')
        r = self.s.plan('Maya smiles', people=['Maya'], mode='next'); self.assertNotIn('red hat', r['prompt'])

    def test_putting_things_down_lets_go(self):
        import studio_prompts_v094 as pv
        n = {'Maya': 'Maya'}
        for seq in [['Maya holds the microphone', 'Maya puts her microphone down'], ['Maya picks up her phone, looks at it, frowns, puts it down'],
                    ['Maya grabs the rope', 'Maya lets go of the rope'], ['Maya holds a cup', 'Maya hands the cup to Grandpa'], ['Maya holds a cup', 'her hands are empty']]:
            self.assertEqual(pv.lasting_state([(t, ['Maya']) for t in seq], n), [], seq)
        self.assertEqual(pv.lasting_state([('Maya holds the microphone', ['Maya']), ('Maya smiles', ['Maya'])], n), ['Maya is holding the microphone'])
    def test_gestures_and_body_are_not_lasting_state(self):
        import studio_prompts_v094 as pv
        n = {'Maya': 'Maya'}
        for t in ['Maya takes a deep breath', 'Maya wears a smile', 'Maya takes a step back', 'Maya holds her hand', 'Maya sits up straight']:
            self.assertEqual(pv.lasting_state([(t, ['Maya'])], n), [], t)
        self.assertEqual(pv.lasting_state([('Maya picks up a coffee cup', ['Maya'])], n), ['Maya is holding a coffee cup'])

class StartPointsLearnedPerLength(Base):
    """Where you start a clip is learned per take length (a 7 s take isn't a 5 s take), searched far enough in,
    and the movie's first clip learns from your trims too."""
    def test_pace_is_learned_per_length(self):
        for off, fr in ((70, 250), (74, 250), (8, 124), (10, 124)):
            self.s._append('TRIM_SET', {'shot': 1, 'take': 1, 'in': off, 'out': fr, 'basis': 'HUMAN',
                                        'learn': {'auto': {k: 0.5 for k in sv.FEATURES}, 'human': {k: 0.5 for k in sv.FEATURES}, 'auto_in': 0, 'human_in': off, 'offset': off, 'frames': fr}})
        t = self.s.taste()
        self.assertGreater(self.s.pace_for(t, 250), 55); self.assertLess(self.s.pace_for(t, 124), 20)
        self.assertNotIn('_prefs', json.dumps({k: v for k, v in self.s.summary()['taste'].items()}))
    def test_long_takes_can_start_late_and_first_clips_learn(self):
        p1 = self.shoot('The woman walks towards the camera', 'Duo01_take.mp4')
        a = self.s._analysis(self.s._take(self.s.state(), 1, 1)); lo, hi = sv.clean_range(a)
        for k in range(2):                                     # you start the first clip ~50 frames in, twice
            self.s.set_trim(1, 1, lo + 50 + k, hi)
        st = self.s.state(); firsts = [x for x in st.get('prefs', []) if x.get('first')]
        self.assertEqual(len(firsts), 2)
        t = self.s.taste(); learned = self.s.pace_for(t, a['frames'], first=True)
        self.assertIsNotNone(learned); self.assertGreater(learned, 30)
        import studio_edit_v094 as ed
        tin, _, why = ed.first_clip_cut(a, lo, hi, learned=learned); self.assertGreaterEqual(tin, lo + 30); self.assertIn('usually start', why)
        q = self.s.plan('Grandpa answers her', mode='next'); deliver_take(self.s, q, 'Duo01_take.mp4', counter=2); self.s.sync()
        b = self.s._analysis(self.s._take(self.s.state(), 2, 1)); lo2, hi2 = sv.clean_range(b)
        _, f, _, dec = ed.choose_cut(a, lo, hi, b, lo2, hi2, pace_target=80)
        self.assertGreater(max(int(x) for x in dec['features']), lo2 + 60)       # searched past the old 2.5 s limit

class EveryTakeLengthCuts(Base):
    """Every length H3 makes (73 to 175 frames) cuts into the movie with valid in/out points."""
    def deliver_frames(self, plan, n, source='Duo01_take.mp4'):
        g = json.loads((self.s.root / 'plans' / plan['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        out = self.s.output_dir / f"{plan['prefix']}_00001-audio.mp4"
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / source), '-frames:v', str(n), '-t', f'{n / 24:.3f}', '-map_metadata', '-1',
                        '-c:v', 'libx264', '-crf', '18', '-c:a', 'aac', '-metadata', 'prompt=' + json.dumps(api), '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
        settle(out)
    def test_short_and_long_takes(self):
        for n, text in ((73, 'Maya walks towards the camera'), (175, 'Grandpa answers her'), (73, 'they both laugh')):
            self.s.setting(gen_length=n); p = self.s.plan(text, mode='next'); self.assertEqual(p['frames'], n)
            self.deliver_frames(p, n); self.s.sync()
        tl = self.s.timeline()
        self.assertEqual(len(tl), 3)
        for c, n in zip(tl, (73, 175, 73)):
            self.assertTrue(0 <= c['in'] < c['out'] <= n and c['out'] - c['in'] >= 12, c)
        r = self.s.render(); self.assertEqual(r['frames'], sum(c['out'] - c['in'] for c in r['timeline']))

class LearnedTakeRanking(Base):
    """Which takes you keep is learned from your Keep / Reject decisions; it ranks, explains, never approves."""
    def test_the_learning(self):
        import studio_rank_v0911 as rk
        base = {k: 0.5 for k in rk.NAMES}
        pairs = [({**base, 'tight': 0.9}, {**base, 'tight': 0.2}) for _ in range(12)]
        w = rk.learn(pairs); self.assertGreater(w['tight'], 0.5)
        self.assertEqual(rk.trust(3), 0.0); self.assertGreater(rk.trust(12), 0); self.assertEqual(rk.trust(40), 1.0)
        self.assertTrue(any('tighter framing' in h for h in rk.habits(w)))
        # a rejected take is stronger evidence than an unreviewed one; older choices fade
        ps = rk.pairs_from([(1, base, [(base, 'REJECTED'), (base, 'CAPTURED')])] + [(i, base, []) for i in range(80)])
        self.assertAlmostEqual(ps[0][2] / ps[1][2], rk.REJECTED_W / rk.UNREVIEWED_W); self.assertLess(ps[0][2], 0.5)
        # talk is judged against the shot
        talky = {'frames': 124, 'segments': [{'frames': [0, 124]}], 'motion': [0.0] * 124, 'faces': {}, 'audio_rms': [0.2] * 124}
        self.assertGreater(rk.features(talky, dialogue=True)['talk'], rk.features(talky, dialogue=False)['talk'])
        # the honesty check: consistent choices -> the ranking agrees with them
        dec = [(i, {**base, 'tight': 0.9}, [({**base, 'tight': 0.2}, 'REJECTED')]) for i in range(12)]
        agreed, out_of = rk.agreement(dec); self.assertEqual(out_of, 10); self.assertGreaterEqual(agreed, 9)
        self.assertIsNone(rk.agreement(dec[:3]))
    def test_your_choices_shape_the_ranking(self):
        n = 0
        for i in range(10):                             # two takes of each shot; you always keep the one made from Shot02
            p = self.s.plan(f'Maya walks, beat {i}', people=['Maya'], mode='next'); n += 1
            deliver_take(self.s, p, 'Duo01_take.mp4', counter=1)
            q = self.s.plan(f'Maya walks, beat {i}', mode='retake', target_shot=p['shot'])
            deliver_take(self.s, q, 'Shot02_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
            self.s.review(p['shot'], q['take'], 'ACCEPTED'); self.s.review(p['shot'], p['take'], 'REJECTED')
        m = self.s.rank_model(self.s.state()); self.assertEqual(m['pairs'], 10); self.assertGreater(m['trust'], 0.4)
        p = self.s.plan('Maya walks, the last beat', people=['Maya'], mode='next')
        deliver_take(self.s, p, 'Duo01_take.mp4', counter=1)
        q = self.s.plan('Maya walks, the last beat', mode='retake', target_shot=p['shot'])
        deliver_take(self.s, q, 'Shot02_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
        st = self.s.state(); rank = {r['take']: r['score'] for r in self.s.rank_takes(st, p['shot'])}
        t1, t2 = (next(t for t in st['shots'][p['shot']]['takes'] if t['take'] == k) for k in (p['take'], q['take']))
        built_in = sv.take_score(t1['analysis'])[0] - sv.take_score(t2['analysis'])[0]
        learned = rank[p['take']] - rank[q['take']]
        self.assertLess(learned, 0.5 * built_in, (built_in, learned))                   # your 10 choices close most of the measured gap
        self.assertTrue(any('movement' in h for h in m['habits']), m['habits'])          # and it says what it noticed
        clip = next(c for c in self.s.timeline(st) if c['shot'] == p['shot'])
        self.assertEqual(clip['status'], 'CAPTURED')                                     # whichever stands in, it is never kept for you
        h = self.s.summary()['take_habits']; self.assertEqual(h['pairs'], 10)
        self.assertTrue(json.loads((self.s.root.parent / '_taste' / f'{self.s.slug}.json').read_text())['rank_pairs'] >= 10)

class WhoSaysTheLine(unittest.TestCase):
    """The name after "tells / asks / walks to / smiles at" is who is spoken to, not the speaker."""
    def test_speakers(self):
        import studio_intent_v080 as si
        ch = [{'id': 'm', 'name': 'Maya', 'pronoun': 'she', 'descriptors': ['the woman']}, {'id': 'g', 'name': 'Grandpa', 'pronoun': 'he', 'descriptors': ['old man']}]
        cases = {'Maya tells Grandpa "I got the job!" then they hug': ['m'], 'Grandpa asks Maya "How was it?"': ['g'],
                 'Maya says "Hi" and Grandpa answers "Hello there"': ['m', 'g'], 'Maya walks to Grandpa and says "Hi"': ['m'],
                 'Grandpa smiles at Maya: "You made it."': ['g'], 'the woman whispers to the old man "Quiet."': ['m'],
                 'Maya hugs Grandpa and says "Missed you"': ['m'], 'Maya looks at Grandpa. He says "Well?"': ['g'], 'Grandpa: "Sit down."': ['g']}
        for text, want in cases.items():
            self.assertEqual([x['speaker'] for x in si.interpret(text, ch)['dialogue']], want, text)

class PlanAsAScene(Base):
    """Coverage: one direction -> consecutive shots that cut like a filmed scene."""
    def test_a_moment_becomes_wide_speaker_reaction_two_shot(self):
        r = self.s.cover('Maya walks in, then Maya tells Grandpa "I got the job!", then they hug',
                         people=['Maya', 'Grandpa'], emotions={'Maya': ('moved', 'normal')})
        ps = r['plans']; self.assertEqual([x['role'] for x in r['shots']], ['wide', 'speaker', 'reaction', 'two_shot'])
        self.assertTrue(all(p['action'] == 'PLANNED' for p in ps)); self.assertEqual([p['shot'] for p in ps], [1, 2, 3, 4])
        m, g = self.ids['Maya'], self.ids['Grandpa']
        self.assertEqual(ps[0]['spec'].get('framing'), 'wider'); self.assertEqual(sorted(ps[0]['cast']), sorted([m, g]))
        self.assertEqual([l['speaker'] for l in ps[1]['spec']['dialogue']], [m]); self.assertEqual(ps[1]['spec'].get('framing'), 'over_shoulder')
        self.assertEqual(ps[2]['cast'], [g]); self.assertFalse(ps[2]['spec'].get('dialogue')); self.assertEqual(ps[2]['spec'].get('framing'), 'close_up')
        self.assertEqual(sorted(ps[3]['cast']), sorted([m, g]))
        self.assertTrue(all(p['coverage'] == r['coverage'] for p in ps))
        for p in ps[2:]: self.assertNotIn('I got the job', p['prompt'], 'an earlier line must never be in a later shot\'s prompt')
        self.assertNotIn(m, ps[2]['spec'].get('emotions') or {}); self.assertNotIn(m, ps[2]['cast'])   # an emotion only goes to shots its person is in
    def test_generate_this_scene_sends_only_its_shots(self):
        old = self.s.plan('Maya walks towards the camera', people=['Maya'])                    # a leftover planned shot
        r = self.s.cover('Maya walks in, then Maya says "Hi"', people=['Maya', 'Grandpa'])
        mine = [p['shot'] for p in r['plans'] if p['action'] == 'PLANNED']
        self.assertEqual([n for n, _ in self.s.start_chain(mine, preview=True)], mine)
        self.assertIn(old['shot'], [n for n, _ in self.s.start_chain(preview=True)])            # everything, when you ask for everything
        self.assertEqual(self.s.state().get('chain'), None)                                      # a preview sends nothing
    def test_scene_shots_name_people_keep_context_and_late_arrivals_out(self):
        """Vast 2026-10-22: 'the old man walks in behind her, then she fixes her hair' -> the hair shot was a bare
        'waist-up shot. she fixes her hair' (no one named, the old man gone, nothing about what had happened)."""
        self.s.setting(prompt_format='official')
        m, g = self.ids['Maya'], self.ids['Grandpa']
        r = self.s.cover('Maya looks at the camera, then Grandpa walks in behind her, then she fixes her hair', people=['Maya', 'Grandpa'])
        ps = r['plans']; self.assertEqual(len(ps), 3)
        self.assertEqual(ps[0]['cast'], [m], 'Grandpa only walks in on the second beat: not in the wide shot before it')
        self.assertEqual(sorted(ps[2]['cast']), sorted([m, g])); self.assertIn('Maya fixes her hair', r['shots'][2]['text'])
        self.assertIn('already happened, not shown again', ps[2]['prompt']); self.assertIn('Grandpa walks in behind her', ps[2]['continuity'])
        self.assertNotIn('Grandpa walks in', ps[2]['spec']['actions'][0])
        sh, tk = ps[2]['shot'], ps[2]['take']
        q = self.s.edit_prompt(sh, tk, ps[2]['prompt'].replace('fixes her hair', 'ties her hair back'))
        self.s.start_chain([x['shot'] for x in ps])
        from test_studio_v081 import fake_comfy
        sent = []; self.assertEqual(self.s.chain_step('http://x', opener=fake_comfy(sent=sent)), 'sent')
        for x in ps[:2]:
            deliver_take(self.s, self.s.plan_record(self.s.state(), x['shot'], x['take']), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.s.chain_step('http://x', opener=fake_comfy(sent=sent))
        self.assertEqual(len(sent), 3); self.assertIn('ties her hair back', json.dumps(sent[-1]), 'in order sends your newest wording of the shot')
    def test_pronoun_from_the_name(self):
        pron = lambda cid: self.s.state()['characters'][cid]['pronoun']
        self.assertEqual(pron(self.s.add_character('Old man', pronoun='auto')), 'he')
        self.assertEqual(pron(self.s.add_character('Nana', pronoun='auto', descriptors=['the old woman'])), 'she')
        self.assertEqual(pron(self.s.add_character('Sam', pronoun='auto')), 'they')
        c = self.s.add_character('Mr Jones', pronoun='she')
        p = self.s.plan('Mr Jones waves', people=['Mr Jones'])
        self.assertTrue(any('Mr Jones is set to she/her' in a for a in p['assumptions']), p['assumptions'])
    def test_one_beat_is_not_a_scene(self):
        with self.assertRaisesRegex(sv.StudioError, 'COVERAGE_NEEDS_TWO_BEATS'): self.s.cover('Maya smiles', people=['Maya'])
    def test_each_scene_shot_is_undoable(self):
        r = self.s.cover('Maya walks in, then Maya says "Hi"', people=['Maya', 'Grandpa'])
        n = len([p for p in r['plans'] if p['action'] == 'PLANNED'])
        for _ in range(n): self.assertTrue(self.s.undo())
        self.assertEqual(self.s.state()['shots'], {})

class LookAcrossTheCut(Base):
    """The look check: how a take begins next to how the previous shot ends, measured, after render's own colour match."""
    def deliver_filtered(self, plan, vf, source='Shot02_take.mp4'):
        g = json.loads((self.s.root / 'plans' / plan['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        out = self.s.output_dir / f"{plan['prefix']}_00001-audio.mp4"
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / source), '-map_metadata', '-1', '-vf', vf, '-c:v', 'libx264',
                        '-crf', '18', '-c:a', 'copy', '-metadata', 'prompt=' + json.dumps(api), '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
        settle(out); return out
    def test_the_comparison(self):
        import studio_edit_v094 as ed
        grey = [[120, 120, 120, 40, 40, 40]] * 30
        self.assertIsNone(ed.look_jump(grey, 30, grey, 0))
        warm_dark = [[60, 90, 120, 40, 40, 40]] * 30                     # BGR: less blue, more red, darker
        j = ed.look_jump(grey, 30, warm_dark, 0)
        self.assertIn('warmer', j['raw']); self.assertTrue(any('darker' in w for w in j['raw'])); self.assertFalse(j['fixed'])
        self.assertTrue(ed.look_text(j, 'shot 1').startswith('LOOK_JUMP'))
        fix = {'gain': [1, 1, 1], 'offset': [60, 30, 0]}                 # a grade that undoes it
        self.assertTrue(ed.look_jump(grey, 30, warm_dark, 0, None, fix)['fixed'])
    def test_a_much_darker_warmer_take_is_flagged(self):
        self.s.setting(match_color=False)
        p1 = self.s.plan('Maya walks towards the camera', people=[self.ids['Maya']]); deliver_take(self.s, p1, 'Shot02_take.mp4'); self.s.sync()
        p2 = self.s.plan('Maya smiles', people=[self.ids['Maya']], mode='next')
        self.deliver_filtered(p2, 'eq=brightness=-0.22,colorbalance=rs=0.35:bs=-0.35:rm=0.3:bm=-0.3'); self.s.sync()
        tl = self.s.timeline(); self.assertEqual([c['shot'] for c in tl], [1, 2])
        self.assertTrue(any(w.startswith('LOOK_JUMP') and 'warmer' in w and 'darker' in w for w in tl[1]['warnings']), tl[1]['warnings'])
        card = next(t for sh in self.s.summary()['shots'] if sh['shot'] == 2 for t in sh['takes'])
        self.assertIn('warmer', card['look']['raw']); self.assertEqual(card['look']['vs_shot'], 1)
    def test_the_same_footage_matches(self):
        p1 = self.s.plan('Maya walks towards the camera', people=[self.ids['Maya']]); deliver_take(self.s, p1, 'Shot02_take.mp4'); self.s.sync()
        p2 = self.s.plan('Maya smiles', people=[self.ids['Maya']], mode='next'); deliver_take(self.s, p2, 'Shot02_take.mp4'); self.s.sync()
        tl = self.s.timeline()
        self.assertFalse(any(w.startswith('LOOK_JUMP') for w in tl[1]['warnings']), tl[1]['warnings'])

class PreflightAndDisk(Base):
    def test_workflow_preflight_against_a_comfyui(self):
        import studio_graph_v094 as gr
        full = {'MiniMaxH3ReferenceToVideo': {'input': {'required': {k: [] for k in ('prompt', 'width', 'height', 'length', 'clip', 'vae', 'audio_vae')},
                                                         'optional': {k: [] for k in ('ref_images', 'ref_videos', 'ref_video_audios', 'ref_audios', 'ref_image_size')}}},
                'LoadAudio': {'input': {'required': {'audio': [[]]}}}}
        self.assertEqual(gr.preflight(lambda c: full.get(c, {'input': {}}))['problems'], [])
        old = {**full, 'MiniMaxH3ReferenceToVideo': {'input': {'required': full['MiniMaxH3ReferenceToVideo']['input']['required'],
                                                               'optional': {k: [] for k in ('ref_images', 'ref_image_size')}}}}
        pr = gr.preflight(lambda c: None if c in ('LoadAudio', 'LoadVideo') else old.get(c, {'input': {}}))['problems']
        self.assertTrue(pr and all(p['optional'] in ('voice recordings', 'reference clips') for p in pr), pr)
        broken = {**full, 'MiniMaxH3ReferenceToVideo': {'input': {'required': {**full['MiniMaxH3ReferenceToVideo']['input']['required'], 'new_required_thing': []},
                                                                  'optional': full['MiniMaxH3ReferenceToVideo']['input']['optional']}}}
        pr = gr.preflight(lambda c: broken.get(c, {'input': {}}))['problems']
        self.assertTrue(any('new_required_thing' in p['problem'] and not p['optional'] for p in pr))
        vhs = {**full, 'VHS_VideoCombine': {'input': {'required': {k: [] for k in ('images', 'frame_rate', 'loop_count', 'filename_prefix', 'pingpong', 'save_output')}
                 | {'format': [['image/gif', 'video/h264-mp4'], {'formats': {'video/h264-mp4': [['pix_fmt', [['yuv420p', 'yuv420p10le']]], ['crf', 'INT', {}],
                                                                            ['save_metadata', 'BOOLEAN', {}], ['trim_to_audio', 'BOOLEAN', {}]]}}]},
                 'optional': {'audio': ['AUDIO']}}}}                                  # how the real VideoHelperSuite describes itself
        self.assertEqual([p for p in gr.preflight(lambda c: vhs.get(c, {'input': {}}))['problems'] if p['node'] == 'VHS_VideoCombine'], [])
        older = {**full, 'UNETLoader': {'input': {'required': {'unet_name': [[]]}}}}       # a ComfyUI without weight_dtype: ComfyUI ignores it
        pr = gr.preflight(lambda c: older.get(c, {'input': {}}))['problems']
        self.assertTrue(pr and all(p.get('note') and p['optional'] for p in pr), pr)
    def test_full_disk_stops_generate_and_render_clearly(self):
        p = self.s.plan('Maya waves', mode='next'); self.s.MIN_FREE_GB = 10 ** 9
        with self.assertRaisesRegex(sv.StudioError, 'DISK_ALMOST_FULL'): self.s.generate(p['shot'], p['take'], url='http://x', opener=lambda *a, **k: None)
        with self.assertRaisesRegex(sv.StudioError, 'DISK_ALMOST_FULL'): self.s.render()

class StageRecorder(unittest.TestCase):
    """V0.9.18: which node / thread is busy while a take runs, for 'Report a problem' (no ptrace needed)."""
    def test_busy_thread_and_node_are_recorded_and_reported(self):
        import threading, time, zipfile, tempfile, json as _j, studio_report_v094 as r
        r.STAGES.clear(); stop = []
        def burn():
            while not stop: sum(i * i for i in range(5000))
        th = threading.Thread(target=burn, name='Thread-7 (prompt_worker)'); th.start()
        try:
            r.stacks(); time.sleep(0.6)
            r.sample_stage('p1', 'VAEDecode', 'Studio_demo_S01_T01'); r.sample_stage('p1', 'VAEDecode', 'Studio_demo_S01_T01')
        finally: stop.append(1); th.join()
        busy = r.STAGES[-1]['busy_threads']
        self.assertTrue(any(t['thread'] == 'Thread-7 (prompt_worker)' for t in busy))
        self.assertEqual(r.stage_summary(), [{'take': 'Studio_demo_S01_T01', 'node': 'VAEDecode', 'about_seconds': 30}])
        d = Path(tempfile.mkdtemp()); names = r.build(d / 'rep.zip', package_root=Path(sv.__file__).parent, comfy_root=d)
        self.assertIn('stage_recorder.json', names); self.assertIn('threads_now.json', names)
        self.assertEqual(_j.loads(zipfile.ZipFile(d / 'rep.zip').read('stage_recorder.json'))['summary'][0]['node'], 'VAEDecode')

class BusyNotTimedOut(Base):
    """V0.9.18 on Vast: while making references took minutes (slow machine), the page's own requests waited for the project
    and Cloudflare cut them off at 100 s (HTTP 524). Now they answer 'busy' after LOCK_WAIT_S and the page tries again."""
    def test_a_request_answers_busy_instead_of_hanging(self):
        import asyncio, threading, time
        from aiohttp import web
        from aiohttp.test_utils import TestServer, TestClient
        import studio_routes_v080 as R
        old = R.LOCK_WAIT_S; R.LOCK_WAIT_S = 0.5
        async def go():
            routes = web.RouteTableDef()
            R.register(routes, projects_root=self.s.root.parent, comfy_root=self.t / 'ComfyUI', port_fn=lambda: 1)
            app = web.Application(); app.add_routes(routes)
            async with TestClient(TestServer(app)) as c:
                R._LOCK.acquire()
                try:
                    t0 = time.time(); r = await c.get(f'/director/api/p/{self.s.root.name}?sync=0')
                    body = await r.json(); took = time.time() - t0
                finally: R._LOCK.release()
                r2 = await c.get(f'/director/api/p/{self.s.root.name}?sync=0')
                return r.status, body, took, r2.status
        try: status, body, took, after = asyncio.run(go())
        finally: R.LOCK_WAIT_S = old
        self.assertEqual(status, 503); self.assertIn('BUSY_WORKING', body['error']); self.assertLess(took, 5)
        self.assertEqual(after, 200)

class CpuThreadsFollowTheContainer(unittest.TestCase):
    """V0.9.18 on Vast: 384 cores visible, 46 allowed (4608000/100000): every CPU step crawled. Threads follow the share."""
    def cg(self, v2=None, q=None, p=None):
        d = Path(tempfile.mkdtemp())
        if v2: (d / 'cpu.max').write_text(v2 + '\n')
        if q is not None: (d / 'cpu').mkdir(); (d / 'cpu' / 'cpu.cfs_quota_us').write_text(q); (d / 'cpu' / 'cpu.cfs_period_us').write_text(p)
        return d
    def test_quota_is_read_from_both_cgroup_layouts(self):
        import studio_threads_v0918 as thr
        self.assertEqual(thr._quota(self.cg(q='4608000', p='100000')), 46.08)
        self.assertEqual(thr._quota(self.cg(v2='4608000 100000')), 46.08)
        self.assertIsNone(thr._quota(self.cg(v2='max 100000')))
        self.assertIsNone(thr._quota(self.cg(q='-1', p='100000')))
        self.assertEqual(thr.threads_for(46), 44); self.assertEqual(thr.threads_for(4), 4)
    def test_apply_caps_threads_and_respects_your_own_setting(self):
        import studio_threads_v0918 as thr, cv2
        keep = {k: os.environ.get(k) for k in thr.ENV_VARS + ('DIRECTOR_CPU_THREADS',)}; n0 = cv2.getNumThreads()
        from unittest import mock
        aff = mock.patch.object(os, 'sched_getaffinity', lambda pid: set(range(384))); aff.start()   # a Vast host: 384 visible
        try:
            for k in keep: os.environ.pop(k, None)
            real, seen = thr.cores(self.cg(v2='200000 100000')); self.assertEqual((real, seen), (2, 384))
            a = thr.apply(self.cg(v2='200000 100000'))
            if seen > 2:
                self.assertEqual(a['state'], 'capped'); self.assertEqual(a['threads'], 2); self.assertEqual(os.environ['OMP_NUM_THREADS'], '2')
                self.assertLessEqual(cv2.getNumThreads(), 2)
            os.environ['DIRECTOR_CPU_THREADS'] = '0'; thr.APPLIED.clear()
            self.assertTrue(thr.apply(self.cg(v2='200000 100000'))['state'].startswith('off'))
            os.environ.pop('DIRECTOR_CPU_THREADS'); os.environ['OMP_NUM_THREADS'] = '3'; thr.APPLIED.clear()
            if seen > 2: self.assertEqual(thr.apply(self.cg(v2='200000 100000'))['threads'], 3)
        finally:
            for k, v in keep.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v
            cv2.setNumThreads(n0); thr.APPLIED.clear(); aff.stop()

class QwenFoundWhereverItWasDownloaded(unittest.TestCase):
    """V0.9.18 on Vast: the installer put the 32B in /workspace/.cache/huggingface, but ComfyUI runs with Vast's own
    HF_HOME, so Settings said 'not downloaded' (and the rewriter would have fetched 66 GB again)."""
    def snap(self, home, repo, shards=2, missing=0):
        s = Path(home) / 'hub' / f"models--{repo.replace('/', '--')}" / 'snapshots' / 'abc123'; s.mkdir(parents=True)
        files = [f'model-{i:05d}-of-{shards:05d}.safetensors' for i in range(1, shards + 1)]
        (s / 'model.safetensors.index.json').write_text(json.dumps({'weight_map': {f'w{i}': f for i, f in enumerate(files)}}))
        for f in files[:len(files) - missing]: (s / f).write_bytes(b'x' * 10)
        return s
    def test_found_outside_hf_home_and_used_by_the_rewriter(self):
        import studio_qwenmodel_v0916 as qm
        from unittest import mock
        installer, vast = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        self.snap(installer, qm.MODELS['32b'])
        real = qm._candidates
        with mock.patch.dict(os.environ, {'HF_HOME': str(vast)}), \
             mock.patch.object(qm, '_candidates', lambda: [vast, installer]):
            self.assertTrue(qm.downloaded('32b')); self.assertFalse(qm.downloaded('8b'))
            self.assertEqual(qm.where(qm.MODELS['32b']), installer)
            self.assertEqual(qm.hf_home(qm.MODELS['32b']), installer, 'the worker is pointed at the cache that has it')
        self.assertIn(Path('/workspace/.cache/huggingface'), real())
    def test_a_half_finished_download_does_not_count(self):
        import studio_qwenmodel_v0916 as qm
        from unittest import mock
        h = Path(tempfile.mkdtemp()); self.snap(h, qm.MODELS['32b'], shards=14, missing=3)
        with mock.patch.object(qm, '_candidates', lambda: [h]): self.assertFalse(qm.downloaded('32b'))

class DialogueBoxPerPerson(Base):
    """V0.9.20: one line box per person in the shot, in the speaking order you set (the page sends 'lines')."""
    def R(self):
        import studio_routes_v080 as R; return R
    def test_lines_come_in_your_order_and_each_speaker_says_their_own(self):
        R = self.R()
        f = {'text': 'Maya and Grandpa sit together', 'who': ['Maya', 'Grandpa'],
             'lines': [{'who': 'Grandpa', 'line': 'you look tired'}, {'who': 'Maya', 'line': 'long "day" at work'}]}
        text = R.compose_direction(f, ['Maya', 'Grandpa'])
        self.assertIn('Grandpa says "you look tired", then Maya says "long \'day\' at work"', text)
        self.s.setting(prompt_format='official')                    # what you use: never a quotation mark in the prompt
        pr = self.s.plan(text, people=['Maya', 'Grandpa'])['prompt']
        a, b = pr.find('<d>[English] you look tired'), pr.find('<d>[English] long')
        self.assertTrue(0 <= a < b, 'Grandpa speaks first'); self.assertNotIn('"', pr)
        self.assertEqual(pr.count('<d>'), 2)
    def test_empty_boxes_are_silent_and_strangers_are_refused(self):
        R = self.R()
        self.assertEqual(R.spoken_lines({'who': ['Maya', 'Grandpa'], 'lines': [{'who': 'Maya', 'line': '  '}, {'who': 'Grandpa', 'line': 'hi'}]}),
                         ['Grandpa says "hi"'])
        with self.assertRaisesRegex(ValueError, 'LINE_FOR_SOMEONE_NOT_IN_THE_SHOT'):
            R.spoken_lines({'who': ['Maya'], 'lines': [{'who': 'Leo', 'line': 'hi'}]})
        with self.assertRaisesRegex(ValueError, 'TOO_MANY_LINES'):
            R.spoken_lines({'who': ['Maya'], 'lines': [{'who': 'Maya', 'line': 'x'}] * 7})
        self.assertEqual(R.spoken_lines({'line': 'so what was she like?'}, 'Maya'), ['Maya says "so what was she like?"'], 'the single box still works')

class DiscardPlannedShots(Base):
    """V0.9.20 nitpicks: discard a planned-but-never-generated shot (frees its number) or a planned / queued take."""
    def test_discarding_the_newest_shot_frees_its_number(self):
        self.s.plan('Maya waves', mode='next'); p2 = self.s.plan('Grandpa answers her', mode='next')
        self.assertEqual(p2['shot'], 2)
        r = self.s.discard(2); self.assertTrue(r['whole_shot']); self.assertNotIn(2, self.s.state()['shots'])
        self.assertEqual(self.s.plan('Grandpa smiles at her', mode='next')['shot'], 2, 'the number is free again')
    def test_a_generated_take_is_never_discarded_but_a_planned_one_is(self):
        p = self.s.plan('Maya waves'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        self.s.plan('Maya waves', mode='retake')
        sh = self.s.state()['shots'][1]; self.assertEqual(sorted(q['take'] for q in sh['plans']), [1, 2])
        with self.assertRaisesRegex(sv.StudioError, 'ALREADY_GENERATED'): self.s.discard(1, 1)
        self.assertEqual(self.s.discard(1, 2)['takes'], [2])
        sh = self.s.state()['shots'][1]; self.assertEqual([q['take'] for q in sh['plans']], [1]); self.assertEqual(len(sh['takes']), 1)
        with self.assertRaisesRegex(sv.StudioError, 'NOTHING_TO_DISCARD'): self.s.discard(1)
    def test_a_queued_take_comes_out_of_comfyui_and_is_no_longer_waited_for(self):
        from test_studio_v081 import fake_comfy
        p = self.s.plan('Maya waves'); self.s.generate(p['shot'], p['take'], url='http://x', opener=fake_comfy())
        st = self.s.state(); self.assertEqual(len(st['submissions']), 1)
        self.s.discard(1); self.assertEqual(self.s.last_cancel, ['p1'])
        self.assertEqual(self.s.state()['submissions'], [])
    def test_not_while_the_storyboard_run_uses_it(self):
        self.s.plan('Maya waves', mode='next'); self.s.plan('Grandpa answers her', mode='next'); self.s.start_chain()
        with self.assertRaisesRegex(sv.StudioError, 'STOP_THE_STORYBOARD_RUN_FIRST'): self.s.discard(2)
        self.s.stop_chain(); self.s.discard(2)


class HowEachLineIsSaid(Base):
    """V0.9.20 (your idea): an emotion and intensity for each spoken line, carried into H3's voice line."""
    def test_every_choice_reaches_the_voice_line_and_never_the_action(self):
        import studio_routes_v080 as R, studio_prompts_v094 as pv, studio_intent_v080 as si
        for how in R.HOW_KINDS:
            for st in ('subtle', 'normal', 'strong'):
                said = R.said_how(how, st)
                self.assertIsNotNone(si.delivery_of(said), (how, st))
                self.assertEqual(pv.action_without_lines(f'Maya smiles, then Grandpa {said} "you look tired", then Maya says "hi"'), 'Maya smiles', (how, st))
        with self.assertRaisesRegex(ValueError, 'UNKNOWN_DELIVERY'): R.said_how('bored')
    def test_the_prompt_says_how(self):
        import studio_routes_v080 as R
        self.s.setting(prompt_format='official')
        text = R.compose_direction({'text': 'Maya and Grandpa sit together', 'who': ['Maya', 'Grandpa'],
                                    'lines': [{'who': 'Grandpa', 'line': 'you look tired', 'how': 'angry', 'strength': 'strong'},
                                              {'who': 'Maya', 'line': 'long day', 'how': 'whisper'}]}, ['Maya', 'Grandpa'])
        pr = self.s.plan(text, people=['Maya', 'Grandpa'])['prompt']
        self.assertIn('says very angrily: <d>[English] you look tired.</d>', pr)
        self.assertIn('says in a whisper: <d>[English] long day.</d>', pr)
        self.assertNotIn('angrily Maya', pr); self.assertNotIn('Grandpa very angrily', pr.split('<d>')[0][-400:].replace('says very angrily', ''))
    def test_typed_words_far_from_the_line_are_not_its_tone(self):
        import studio_intent_v080 as si
        self.s.setting(prompt_format='official')
        pr = self.s.plan('Maya, holding a warm coffee and smiling sadly at the window, says "hi"', people=['Maya'])['prompt']
        self.assertIn(', says: <d>[English] hi.</d>', pr)
        self.assertEqual(si.delivery_of('says, laughing very hard,'), 'laughing hard')

class RewriterKnowsLengthAndTone(Base):
    """V0.9.21: the rewriter fills the shot's real length (chips / your notes) and keeps how each line is said."""
    def test_length_comes_from_the_chip_or_your_notes(self):
        req, _ = self.s.rewrite_request('Maya walks to the window', people=['Maya'], length='8')
        self.assertIn('about 8 seconds', req['system'])
        req, _ = self.s.rewrite_request('Maya walks to the window, about 10 seconds long', people=['Maya'])
        self.assertIn('about 10 seconds', req['system'])
        req, _ = self.s.rewrite_request('Maya walks to the window', people=['Maya'])
        self.assertIn('about 5 seconds', req['system'])
        self.assertIn('Keep HOW each line is said', req['system'])
    def test_a_dropped_tone_is_flagged(self):
        import studio_rewrite_v0913 as rw
        mine = 'Grandpa very angrily says "you look tired", then Maya whispers "long day"'
        ok = rw.check(json.dumps({'direction': 'Grandpa, on the right, very angrily says "you look tired"; Maya, on the left, whispers "long day".'}),
                      mode='shot', original=mine, names=['Maya', 'Grandpa'])
        self.assertEqual(ok['warnings'], [])
        bad = rw.check(json.dumps({'direction': 'Grandpa, on the right, says "you look tired"; Maya, on the left, whispers "long day".'}),
                       mode='shot', original=mine, names=['Maya', 'Grandpa'])
        self.assertTrue(any('changed how a line is said' in w and 'very angrily' in w for w in bad['warnings']), bad['warnings'])

class OvernightCheckRetry(Base):
    """V0.9.21 (opt-in): overnight, Qwen checks a shot before the next goes; if no take shows what you asked, ONE more take."""
    def no(self, n=1):
        return json.dumps({'answers': [{'n': i + 1, 'seen': 'no'} for i in range(n)]})
    def check_all(self, reply):
        import tempfile as tf
        with tf.TemporaryDirectory() as d:
            jobs = self.s.check_requests(self.s.pending_checks(), d)
            return self.s.record_checks(jobs, {j['key']: reply(j) for j in jobs})
    def test_one_more_take_when_it_was_not_done_then_the_night_goes_on(self):
        from test_studio_v081 import fake_comfy
        from unittest import mock
        fake = self.t / 'ck.json'; fake.write_text('{}')
        sent = []; op = fake_comfy(sent=sent)
        self.s.setting(night_check_retry=True)
        self.s.storyboard(['Maya waves at Grandpa, then Maya sits down', 'Grandpa walks to the door'])
        self.s.start_chain(overnight=True)
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        with mock.patch.dict(os.environ, {'DIRECTOR_CHECK_FAKE': str(fake)}):
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            deliver_take(self.s, P(1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check', 'Qwen looks before shot 2 goes')
            self.assertEqual(len(sent), 1)
            self.assertEqual(self.check_all(lambda j: self.no(len(j['points']))), 1)
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent'); self.assertEqual(len(sent), 2)
            retry = self.s.state()['chain']['log'][-1]; self.assertEqual(retry['shot'], 1); self.assertIn("didn't see what you asked", retry['why'])
            deliver_take(self.s, P(1, retry['take']), 'Shot02_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check')
            self.check_all(lambda j: self.no(len(j['points'])))
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent', 'only one extra take: shot 2 goes')
            self.assertEqual(sent[-1]['prompt'] is not None, True); self.assertEqual(len(sent), 3)
        self.assertFalse(any(t['status'] == 'ACCEPTED' for sh in self.s.state()['shots'].values() for t in sh['takes']), 'never approves')
    def test_off_by_default_and_a_good_take_goes_straight_on(self):
        from test_studio_v081 import fake_comfy
        from unittest import mock
        fake = self.t / 'ck.json'; fake.write_text('{}')
        sent = []; op = fake_comfy(sent=sent)
        self.s.storyboard(['Maya waves at Grandpa', 'Grandpa walks to the door']); self.s.start_chain(overnight=True)
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        with mock.patch.dict(os.environ, {'DIRECTOR_CHECK_FAKE': str(fake)}):
            self.s.chain_step('http://x', opener=op); deliver_take(self.s, P(1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent', 'setting off: no check in between')
            self.s.setting(night_check_retry=True)
            deliver_take(self.s, P(2, 1), 'Shot02_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check')
            self.check_all(lambda j: json.dumps({'answers': [{'n': i + 1, 'seen': 'yes', 'at': j['times'][1], 'evidence': 'seen there'} for i in range(len(j['points']))]}))
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'done')

class WhosTalking(Base):
    """V0.9.21: a measured hint when the person whose mouth moves during speech isn't the one with the line."""
    def test_the_rules(self):
        import studio_talking_v0921 as tk
        names = {'a': 'Maya', 'b': 'Grandpa'}
        per = lambda sa, qa, sb, qb: {'speech_s': 2.5, 'per': {'a': {'speech': sa, 'quiet': qa, 'n_speech': 20, 'n_quiet': 20},
                                                              'b': {'speech': sb, 'quiet': qb, 'n_speech': 20, 'n_quiet': 20}}}
        self.assertEqual(tk.warnings(per(0.30, 0.15, 0.20, 0.20), names, ['a']), [], 'Maya has the line and talks')
        w = tk.warnings(per(0.15, 0.15, 0.35, 0.15), names, ['a'])
        self.assertTrue(w and w[0].startswith('TALKING: Grandpa seems to be the one talking') and "Maya's" in w[0], w)
        self.assertEqual(tk.warnings(per(0.20, 0.18, 0.22, 0.18), names, ['a']), [], 'too close to call: no warning')
        self.assertEqual(tk.warnings({'speech_s': 0.3, 'per': {}}, names, ['a']), [], 'no speech: nothing to judge')
        self.assertEqual(tk.shares(per(0.30, 0.15, 0.20, 0.20), names), {'Maya': 67, 'Grandpa': 33})
    def test_measured_on_a_real_two_person_take(self):
        p = self.s.plan('Maya and Grandpa stand together; Maya says "so what was she like?"', people=['Maya', 'Grandpa'])
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        t = self.s.state()['shots'][p['shot']]['takes'][0]
        talk = t['analysis']['identity'].get('talking')
        self.assertIsNotNone(talk); self.assertEqual(talk['method'], 'YUNET_MOUTH_MOTION_VS_SPEECH_UNCALIBRATED')
        self.assertGreater(talk['speech_s'], 0.8)
        self.assertTrue(all(v['n_speech'] >= 6 for v in talk['per'].values()), talk)
        shown = next(x for x in self.s.summary()['shots'] if x['shot'] == p['shot'])['takes'][0]['talking']
        self.assertEqual(set(shown), {'Maya', 'Grandpa'})
    def test_a_shot_without_lines_is_not_measured(self):
        p = self.s.plan('Maya and Grandpa stand together', people=['Maya', 'Grandpa'])
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        t = self.s.state()['shots'][p['shot']]['takes'][0]
        self.assertNotIn('talking', t['analysis']['identity'] or {})

class MovementFromYourVideo(Base):
    """V0.9.21 🎭: people in a shot move like the person in one of YOUR videos (SDPose stick figures -> H3 Fun ControlNet)."""
    def comfy_with_pose(self, sent, ready=True):
        from test_studio_v081 import fake_comfy, Resp
        import studio_pose_v0921 as ps
        base = fake_comfy(sent=sent)
        def op(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if '/object_info/' in url:
                node = url.rsplit('/', 1)[1]
                files = {'ModelPatchLoader': ('name', 'controlnet'), 'CheckpointLoaderSimple': ('ckpt_name', 'sdpose'), 'UNETLoader': ('unet_name', 'detector')}
                if ready and (node in ps.NODE_INPUTS or node in files):
                    req = {k: [['x']] for k in ps.NODE_INPUTS.get(node, [])}
                    if node in files: req[files[node][0]] = [[ps.MODELS[files[node][1]][1], 'minimax_h3_ref2va_bf16.safetensors']]
                    return Resp(json.dumps({node: {'input': {'required': req}}}).encode())
            return base(req, timeout)
        return op
    def test_plan_send_retake_and_remove(self):
        src = self.s.pose_sources(); self.assertTrue(src and src[0]['kind'] == 'original')
        p = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': src[0]['id'], 'strength': 0.7})
        self.assertEqual(p['pose']['strength'], 0.7); self.assertTrue(any('🎭' in w for w in p['ref_choice']))
        clip = self.s.input_dir / p['pose']['name']
        n = int(subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries', 'stream=nb_read_frames,width,height',
                                '-of', 'csv=p=0', str(clip)], capture_output=True, text=True).stdout.strip().split(',')[-1])
        self.assertEqual(n, p['frames'], 'the stick-figure source is exactly the take long')
        sent = []
        with self.assertRaisesRegex(sv.StudioError, 'POSE_NOT_READY_IN_COMFYUI'):
            self.s.generate(p['shot'], p['take'], url='http://x', opener=self.comfy_with_pose(sent, ready=False))
        self.s.generate(p['shot'], p['take'], url='http://x', opener=self.comfy_with_pose(sent))
        api = sent[-1]['prompt']; types = {v['class_type'] for v in api.values()}
        self.assertTrue({'MiniMaxH3FunControlNetApply', 'SDPoseDrawKeypoints', 'RTDETR_detect'} <= types)
        cn = next(v for v in api.values() if v['class_type'] == 'MiniMaxH3FunControlNetApply')
        guider = next(v for v in api.values() if v['class_type'] == 'BasicGuider')
        self.assertEqual(api[guider['inputs']['model'][0]]['class_type'], 'MiniMaxH3FunControlNetApply', 'H3 samples with the movement')
        lv = api[api[api[cn['inputs']['control_video'][0]]['inputs']['keypoints'][0]]['inputs']['image'][0]]
        self.assertEqual(api[lv['inputs']['video'][0]]['inputs']['file'], p['pose']['name'])
        r = self.s.plan('Maya walks to the window', mode='retake', target_shot=p['shot'])
        self.assertEqual(r['pose']['source'], src[0]['id'], 'a new take keeps its movement')
        r2 = self.s.plan('Maya walks to the window', mode='retake', target_shot=p['shot'], pose='none')
        self.assertNotIn('pose', r2)
    def test_only_your_own_videos(self):
        with self.assertRaisesRegex(sv.StudioError, 'POSE_ONLY_FROM_YOUR_OWN_VIDEOS'):
            self.s.plan('Maya walks', people=['Maya'], pose={'source': 'orig:0000000000000000'})
        p = self.s.plan('Maya waves', people=['Maya']); take = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync()
        with self.assertRaisesRegex(sv.StudioError, 'REFUSED'): self.s.add_motion(take, name='a take', attest=True)
        with self.assertRaisesRegex(sv.StudioError, 'CONFIRM_THIS_IS_YOUR_ORIGINAL'): self.s.add_motion(self.t / 'maya_phone.mp4', name='me')
        mid = self.s.add_motion(self.t / 'maya_phone.mp4', name='me walking', attest=True)
        self.assertIn('mot:' + mid, [x['id'] for x in self.s.pose_sources()])
        self.s.remove_motion(mid); self.assertNotIn('mot:' + mid, [x['id'] for x in self.s.pose_sources()])
        with self.assertRaisesRegex(sv.StudioError, 'POSE_STRENGTH'):
            self.s.plan('Maya walks', people=['Maya'], pose={'source': self.s.pose_sources()[0]['id'], 'strength': 3})
    def test_the_checker_refuses_any_other_video_or_model(self):
        import studio_graph_v094 as sg
        g = sg.build_graph(['a.png'], 'Maya walks to the window and waves at Grandpa in the hallway, slowly.', 7, 'Studio_x_S01_T01',
                           pose={'name': 'director_studio/x/pose_a.mp4', 'strength': 0.8})
        ok = cg.validate_director_graph(g, {'a.png': '1'}, require_capture=False, pose={'director_studio/x/pose_a.mp4': 's'})
        self.assertEqual(ok['images'], ['a.png'])
        for bad in (None, {'something_else.mp4': 's'}):
            with self.assertRaises(cg.GraphError): cg.validate_director_graph(g, {'a.png': '1'}, require_capture=False, pose=bad)
        det = next(n for n in g['nodes'] if n['type'] == 'UNETLoader' and n['widgets_values'][0].startswith('rt_detr'))
        det['widgets_values'][0] = 'minimax_h3_turbo_fp8.safetensors'
        with self.assertRaises(cg.GraphError): cg.validate_director_graph(g, {'a.png': '1'}, require_capture=False, pose={'director_studio/x/pose_a.mp4': 's'})
    def test_a_scene_carries_the_movement_through_its_shots(self):
        src = self.s.pose_sources()[0]['id']
        r = self.s.cover('Maya walks in, then tells Grandpa "I got the job!", then they hug', people=['Maya', 'Grandpa'],
                         pose={'source': src, 'start': 0})
        planned = [p for p in r['plans'] if p.get('action') == 'PLANNED']
        with_pose = [p for p in planned if p.get('pose')]
        self.assertTrue(with_pose); self.assertEqual(with_pose[0]['pose']['start'], 0.0)
        if len(with_pose) > 1: self.assertAlmostEqual(with_pose[1]['pose']['start'], round(with_pose[0]['frames'] / 24, 2), places=1)
    def test_readiness_names_what_is_missing(self):
        import studio_pose_v0921 as ps
        r = ps.readiness(lambda node: None)
        self.assertFalse(r['ready']); self.assertTrue(any('SDPoseDrawKeypoints' in x for x in r['problems']))
        r = ps.readiness(lambda node: {'input': {'required': {'something': [['x']]}}})
        self.assertTrue(any('has no input' in x for x in r['problems'])); self.assertEqual(set(r['missing_models']), {'controlnet', 'sdpose', 'detector'})
    def test_a_preview_is_never_a_take(self):
        import studio_pose_v0921 as ps, studio_routes_v080 as R  # noqa
        api, out = ps.pose_api('director_studio/x/pose_a.mp4', prefix='PosePreview_x_abcd1234')
        vhs = next(v for v in api.values() if v['class_type'] == 'VHS_VideoCombine')
        self.assertTrue(vhs['inputs']['filename_prefix'].startswith('PosePreview_'))
        self.assertIsNone(re.match(r'^Studio_(.+)_S\d+_T\d+', vhs['inputs']['filename_prefix']), 'the Director only picks up Studio_ takes')
        self.assertNotIn('MiniMaxH3ReferenceToVideo', {v['class_type'] for v in api.values()}, 'no H3 in a preview')

class NoStickFiguresInThePicture(Base):
    """V0.9.21: the stick figures steer movement but must never show in a take."""
    def with_lines(self):
        out = self.t / 'with_lines.mp4'
        boxes = ','.join(f"drawbox=x={x}:y={y}:w=4:h=230:color={c}:t=fill" for x, y, c in
                         ((300, 420, 'red'), (340, 420, 'lime'), (380, 650, 'blue'), (420, 650, 'yellow'), (460, 420, 'magenta'), (250, 650, 'cyan')))
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / 'Duo01_take.mp4'), '-vf', boxes, '-c:a', 'copy', str(out)], check=True)
        return out
    def test_the_take_is_flagged_and_never_stands_in(self):
        src = self.s.pose_sources()[0]['id']
        p = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': src})
        self.assertEqual(p['pose']['strength'], 0.6, 'a gentle default')
        self.assertIn('no stick figures', p['prompt'])
        self.s.setting(prompt_format='official'); q = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': src}, mode='revise')
        self.assertIn('no stick figures, skeleton lines, dots or drawn lines', q['prompt']); p = q
        deliver_take(self.s, p, self.with_lines()); self.s.sync(); self.s.analyze_pending()
        t = next(x for x in self.s.state()['shots'][p['shot']]['takes'] if x['take'] == p['take'])
        self.assertTrue(any(c.startswith('SKELETON_LINES: lines like the stick figures') for c in t['analysis']['checks']), t['analysis']['checks'])
        self.assertFalse(any(c['shot'] == p['shot'] for c in self.s.timeline()), 'never stands in on its own')
        self.s.review(p['shot'], p['take'], 'ACCEPTED')
        self.assertTrue(any(c['shot'] == p['shot'] for c in self.s.timeline()), 'unless you keep it')
    def test_a_clean_take_is_not_flagged(self):
        src = self.s.pose_sources()[0]['id']
        p = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': src})
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        t = self.s.state()['shots'][p['shot']]['takes'][0]
        self.assertFalse(any(c.startswith('SKELETON_LINES') for c in t['analysis']['checks']), t['analysis']['checks'])
        self.assertEqual(t['analysis']['pose_lines']['frames_with_lines'], 0)
    def test_control_lets_go_before_the_last_steps(self):
        import studio_graph_v094 as sg
        g = sg.build_graph(['a.png'], 'Maya walks to the window and waves at Grandpa in the hallway, slowly.', 7, 'Studio_x_S01_T01',
                           pose={'name': 'p.mp4', 'strength': 0.6})
        cn = next(n for n in g['nodes'] if n['type'] == 'MiniMaxH3FunControlNetApply')
        self.assertEqual(cn['widgets_values'], [0.6, 0.0, 0.6])
        cg.validate_director_graph(g, {'a.png': '1'}, require_capture=False, pose={'p.mp4': 's'})
        cn['widgets_values'][2] = 1.0
        with self.assertRaisesRegex(cg.GraphError, 'POSE_MUST_LET_GO'): cg.validate_director_graph(g, {'a.png': '1'}, require_capture=False, pose={'p.mp4': 's'})
        cn['widgets_values'] = [1.2, 0.0, 0.6]
        with self.assertRaisesRegex(cg.GraphError, 'POSE_STRENGTH_RANGE'): cg.validate_director_graph(g, {'a.png': '1'}, require_capture=False, pose={'p.mp4': 's'})

class ActionPhotoForTheRewrite(Base):
    """V0.9.22 📷: one of YOUR original stills showing the action; Qwen copies only the body action into the rewrite
    (never to H3). Only attested originals, never anything generated."""
    def test_qwen_sees_it_first_with_body_only_rules(self):
        import tempfile as tf
        src = self.t / 'me_kneeling.png'; shutil.copyfile(ROOT / 'originals' / 'grandpa_original_full.png', src)
        with self.assertRaisesRegex(sv.StudioError, 'CONFIRM_THIS_IS_YOUR_ORIGINAL'): self.s.add_action_photo(src, name='kneeling')
        aid = self.s.add_action_photo(src, name='kneeling', attest=True)
        self.assertIn(aid, [a['id'] for a in self.s.summary()['action_photos']])
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya at the window', people=['Maya'], pictures_dir=d, action_photo=aid)
        self.assertTrue(req['images'][0][0].startswith('ACTION PHOTO (an ORIGINAL still'), req['images'][0][0])
        self.assertIn('NEVER describe this person', req['images'][0][0])
        self.assertIn('take the pose described here (read from the ACTION PHOTO)', req['user'])
        self.assertIn('copy ONLY the body action', req['system'])
        p = self.s.plan('Maya at the window', people=['Maya'])
        self.assertNotIn(aid, json.dumps(self.s.api_prompt(p['shot'], p['take'])[1]), 'never to H3')
        self.s.remove_action_photo(aid)
        with self.assertRaisesRegex(sv.StudioError, 'NO_SUCH_ACTION_PHOTO'): self.s.rewrite_request('x walks', people=['Maya'], action_photo=aid)
    def test_never_anything_generated(self):
        p = self.s.plan('Maya waves', people=['Maya']); take = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        frame = self.t / 'take_frame.png'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', '2', '-i', str(take), '-frames:v', '1', str(frame)], check=True)
        with self.assertRaisesRegex(sv.StudioError, 'REFUSED|CLEAN_CHAIN|GENERATED'): self.s.add_action_photo(frame, attest=True)
        inside = self.s.output_dir / 'x.png'; shutil.copyfile(frame, inside)
        with self.assertRaisesRegex(sv.StudioError, 'COMFYUI_OUTPUT'): self.s.add_action_photo(inside, attest=True)

class ActionPhotoForTheRewrite(Base):
    """V0.9.22 📷: the action you want for the rewrite, from one of YOUR original stills (attested) or a moment of one of
    your takes (generated: positions and body action only). Qwen describes it in words; the picture never reaches H3."""
    def test_your_original_still(self):
        import tempfile as tf
        src = self.t / 'me_kneeling.png'; shutil.copyfile(ROOT / 'originals' / 'grandpa_original_full.png', src)
        with self.assertRaisesRegex(sv.StudioError, 'CONFIRM_THIS_IS_YOUR_ORIGINAL'): self.s.add_action_photo(src, name='kneeling')
        aid = self.s.add_action_photo(src, name='kneeling', attest=True)
        self.assertIn(aid, [a['id'] for a in self.s.summary()['action_photos']])
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya at the window', people=['Maya'], pictures_dir=d, action_photo=aid)
        self.assertTrue(req['images'][0][0].startswith('ACTION PHOTO (an ORIGINAL still'), req['images'][0][0])
        self.assertIn('NEVER describe this person', req['images'][0][0])
        self.assertIn('take the pose described here (read from the ACTION PHOTO)', req['user']); self.assertIn('copy ONLY the body action', req['system'])
        p = self.s.plan('Maya at the window', people=['Maya'])
        self.assertNotIn(aid, json.dumps(self.s.api_prompt(p['shot'], p['take'])[1]), 'never to H3')
        self.s.remove_action_photo(aid)
        with self.assertRaisesRegex(sv.StudioError, 'NO_SUCH_ACTION_PHOTO'): self.s.rewrite_request('x walks', people=['Maya'], action_photo=aid)
    def test_a_moment_of_a_take_is_for_the_pose_only(self):
        import tempfile as tf
        p = self.s.plan('Maya waves', people=['Maya']); take = deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya at the window', people=['Maya'], pictures_dir=d, action_photo=f"take:{p['shot']}:{p['take']}:60")
        self.assertTrue(req['images'][0][0].startswith('ACTION PHOTO (generated'), req['images'][0][0])
        self.assertIn('ONLY for the position and the body action', req['images'][0][0])
        for bad in (f"take:{p['shot']}:9:10", f"take:{p['shot']}:{p['take']}:99999", 'take:x'):
            with self.assertRaises(sv.StudioError): self.s.rewrite_request('Maya at the window', people=['Maya'], action_photo=bad)
        # a generated frame can't become an "original" action photo
        frame = self.t / 'take_frame.png'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', '2', '-i', str(take), '-frames:v', '1', str(frame)], check=True)
        with self.assertRaisesRegex(sv.StudioError, 'REFUSED|CLEAN_CHAIN|GENERATED'): self.s.add_action_photo(frame, attest=True)

class PoseDescribedFirstThenRewritten(Base):
    """V0.9.22b: Qwen nailed describing the final frame, but its rewrite lost the details most of the time. Now step 1
    describes the pose from that one picture, step 2 rewrites with it as fixed text, and if the rewrite still drops it,
    the Director puts Qwen's own description in where your notes say."""
    POSE = ('Maya stands on the right of the frame facing left, leaning on the windowsill with her left forearm, right hand on her '
            'hip, weight on her right leg, head turned over her shoulder towards the camera.')
    def setUp(self):
        super().setUp()
        src = self.t / 'me.png'; shutil.copyfile(ROOT / 'originals' / 'grandpa_original_full.png', src)
        self.aid = self.s.add_action_photo(src, attest=True)
    def test_step_one_sees_only_the_photo(self):
        import tempfile as tf
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya ends up in this pose', people=['Maya'], pictures_dir=d, action_photo=self.aid)
            self.assertTrue(Path(req['pre_steps'][0]['image']).is_file())
        self.assertEqual(req['pre_steps'][0]['key'], 'POSE'); self.assertIn('written about Maya', req['pre_steps'][0]['prompt']); self.assertIn('Do NOT describe faces', req['pre_steps'][0]['prompt'])
        self.assertIn('{POSE}', req['user'], 'the worker puts the pose text in before the rewrite')
    def test_a_dropped_pose_is_put_back_where_your_notes_say(self):
        thin = json.dumps({'direction': 'Maya walks to the window and stops there.'})
        r = self.s.rewrite('Maya walks to the window and ends up in this pose', people=['Maya'], reply=thin, steps={'POSE': self.POSE}, action_photo=self.aid)
        self.assertTrue(r['pose_inserted']); self.assertEqual(r['pose_where'], 'end')
        self.assertTrue(r['direction'].endswith('By the end of the shot: ' + self.POSE.rstrip('.') + '.'), r['direction'])
        r = self.s.rewrite('Maya starts like this, then walks away', people=['Maya'], reply=thin, steps={'POSE': self.POSE}, action_photo=self.aid)
        self.assertTrue(r['direction'].startswith('At the start of the shot: '), r['direction'])
        full = json.dumps({'direction': 'Maya walks to the window and ends on the right of the frame facing left, leaning on the windowsill '
                                        'with her left forearm, right hand on her hip, weight on her right leg, head turned over her shoulder towards the camera.'})
        r = self.s.rewrite('Maya walks to the window and ends up in this pose', people=['Maya'], reply=full, steps={'POSE': self.POSE}, action_photo=self.aid)
        self.assertFalse(r['pose_inserted']); self.assertEqual(r['pose'], self.POSE)
    def test_a_scene_gets_it_in_the_right_shot(self):
        reply = json.dumps({'shots': [{'framing': 'wide', 'people': ['Maya'], 'direction': 'Maya enters the hallway.'},
                                      {'framing': 'medium', 'people': ['Maya'], 'direction': 'Maya reaches the window.'}]})
        r = self.s.rewrite('Maya enters, walks to the window and ends up in this pose', people=['Maya'], mode='scene', reply=reply, steps={'POSE': self.POSE}, action_photo=self.aid)
        self.assertIn('By the end of the shot', r['shots'][-1]['direction']); self.assertNotIn('By the end', r['shots'][0]['direction'])
    def test_clean_chain_words_in_the_pose_are_refused(self):
        thin = json.dumps({'direction': 'Maya walks to the window and stops there.'})
        with self.assertRaisesRegex(sv.StudioError, 'REFUSED_CLEAN_CHAIN'):
            self.s.rewrite('Maya ends up in this pose', people=['Maya'], reply=thin, steps={'POSE': 'Use the last frame of the previous video as the start.'}, action_photo=self.aid)
    def test_where_everyone_is_comes_first_too(self):
        import tempfile as tf
        p = self.s.plan('Maya waves', people=['Maya']); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya turns to the window', people=['Maya'], pictures_dir=d)
        st_ = next(x for x in req['pre_steps'] if x['key'] == 'STAND'); self.assertIn('last moment of the previous shot', st_['prompt'])
        self.assertIn('WHERE EVERYONE IS AT THE START OF THIS SHOT', req['user']); self.assertIn('{STAND}', req['user'])
        self.assertLess(req['user'].index('WHERE EVERYONE IS'), req['user'].index("DIRECTOR'S NOTES"))
        r = self.s.rewrite('Maya turns to the window', people=['Maya'], reply=json.dumps({'direction': 'Maya, still on the left, turns to the window.'}),
                           steps={'STAND': 'Maya stands on the left of the frame facing right, both hands at her sides.'})
        self.assertEqual(r['stand'], 'Maya stands on the left of the frame facing right, both hands at her sides.'); self.assertNotIn('pose_inserted', r)
    def test_a_start_picture_is_described_alone_and_the_shot_starts_from_it(self):
        import tempfile as tf
        sf = self.s.start_frames()[0]['id']
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Grandpa walks in behind Maya', people=['Maya'], pictures_dir=d, start_frame=sf)
        st_ = next(x for x in req['pre_steps'] if x['key'] == 'STAND')
        self.assertIn('the first frame of the new shot', st_['prompt']); self.assertTrue(st_['label'].startswith('START PICTURE'))
        self.assertIn('read from the START PICTURE the shot opens on', req['user'])
    def test_an_end_picture_must_be_reached(self):
        import tempfile as tf
        ef = self.s.start_frames()[0]['id']
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya walks to the window', people=['Maya'], pictures_dir=d, end_frame=ef)
        self.assertTrue(any(x['key'] == 'END' for x in req['pre_steps'])); self.assertIn('WHERE EVERYONE MUST BE AT THE VERY END', req['user'])
        END = 'Maya stands in the centre of the frame facing the camera, arms folded, head tilted slightly to her left.'
        r = self.s.rewrite('Maya walks to the window', people=['Maya'], reply=json.dumps({'direction': 'Maya walks to the window.'}),
                           steps={'END': END}, end_frame=ef)
        self.assertTrue(r['end_inserted']); self.assertTrue(r['direction'].endswith('By the end of the shot: ' + END.rstrip('.') + '.'))
    def test_a_start_picture_is_described_alone_and_the_shot_starts_from_it(self):
        import tempfile as tf
        sf = self.s.start_frames()[0]['id']
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Grandpa walks in behind Maya', people=['Maya'], pictures_dir=d, start_frame=sf)
        st_ = next(x for x in req['pre_steps'] if x['key'] == 'STAND')
        self.assertIn('the first frame of the new shot', st_['prompt']); self.assertTrue(st_['label'].startswith('START PICTURE'))
        self.assertIn('read from the START PICTURE the shot opens on', req['user'])
    def test_an_end_picture_must_be_reached(self):
        import tempfile as tf
        ef = self.s.start_frames()[0]['id']
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya walks to the window', people=['Maya'], pictures_dir=d, end_frame=ef)
        self.assertTrue(any(x['key'] == 'END' for x in req['pre_steps'])); self.assertIn('WHERE EVERYONE MUST BE AT THE VERY END', req['user'])
        END = 'Maya stands in the centre of the frame facing the camera, arms folded, head tilted slightly to her left.'
        r = self.s.rewrite('Maya walks to the window', people=['Maya'], reply=json.dumps({'direction': 'Maya walks to the window.'}),
                           steps={'END': END}, end_frame=ef)
        self.assertTrue(r['end_inserted']); self.assertTrue(r['direction'].endswith('By the end of the shot: ' + END.rstrip('.') + '.'))

class RewriteNeverDescribesLooks(Base):
    """V0.9.23: the 32B kept writing people's looks into the rewrite (they were sent to it, and nothing forbade it). Looks belong
    to the reference photos; a rewrite never says them, unless your own notes ask for a change."""
    def test_looks_are_not_sent_and_the_rules_forbid_them(self):
        req, _ = self.s.rewrite_request('Maya walks to the window', people=['Maya', 'Grandpa'])
        self.assertNotIn('NEW YORK 88', req['user']); self.assertNotIn('hoodie', req['user'])
        self.assertIn('NEVER describe how anyone looks', req['system'])
    def test_what_qwen_still_writes_about_looks_is_taken_out(self):
        reply = json.dumps({'direction': 'Maya, wearing her black NEW YORK 88 jersey, walks to the window while the white-haired Grandpa, '
                                         'in his gray hoodie and sweatpants, waits by the door.'})
        r = self.s.rewrite('Maya walks to the window while Grandpa waits', people=['Maya', 'Grandpa'], reply=reply)
        self.assertEqual(r['direction'], 'Maya walks to the window while Grandpa waits by the door.')
        self.assertTrue(any('how people look' in w for w in r['warnings']))
    def test_a_change_you_asked_for_stays(self):
        r = self.s.rewrite('Maya puts on the red hat', people=['Maya'], reply=json.dumps({'direction': 'Maya, on the left, puts on the red hat and smiles.'}))
        self.assertIn('puts on the red hat', r['direction']); self.assertFalse(any('how people look' in w for w in r['warnings']))

class RewriteUsesTheCheck(Base):
    """V0.9.23: the rewrite of the next shot knows what 🔍 found in the previous shot's take: done (not repeated) / not done.
    use_check=False (the tick box next to the Rewrite buttons) bypasses it."""
    def test_done_and_missed_points_reach_the_rewrite(self):
        import tempfile as tf
        p = self.s.plan('Maya waves at Grandpa, then Maya fixes her hair', people=['Maya', 'Grandpa'])
        deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        with tf.TemporaryDirectory() as d:
            jobs = self.s.check_requests(self.s.pending_checks(), d)
            self.s.record_checks(jobs, {j['key']: json.dumps({'answers': [{'n': 1, 'seen': 'yes', 'at': j['times'][1], 'evidence': 'she waves'}, {'n': 2, 'seen': 'no'}]}) for j in jobs})
        req, _ = self.s.rewrite_request('Grandpa answers her', people=['Maya', 'Grandpa'])
        self.assertIn('ALREADY DONE in the previous shot', req['user']); self.assertIn('Maya waves at Grandpa', req['user'])
        self.assertIn("NOT DONE in the previous shot", req['user']); self.assertIn('fixes her hair', req['user'])
        self.assertLess(req['user'].index('ALREADY DONE'), req['user'].index("DIRECTOR'S NOTES"))
        req2, _ = self.s.rewrite_request('Grandpa answers her', people=['Maya', 'Grandpa'], use_check=False)
        self.assertNotIn('ALREADY DONE', req2['user'])
        r = self.s.rewrite('Grandpa answers her', people=['Maya', 'Grandpa'], reply=json.dumps({'direction': 'Grandpa, on the right, answers Maya.'}))
        self.assertEqual(r['carry']['done'], ['Maya waves at Grandpa']); self.assertEqual(r['carry']['missed'], ['Maya fixes her hair'])
        self.assertNotIn('carry', self.s.rewrite('Grandpa answers her', people=['Maya'], reply=json.dumps({'direction': 'Grandpa answers Maya.'}), use_check=False))

class DescribeFromPhotos(Base):
    """V0.9.23 📝: the look is written ONCE from a person's original photos, saved on the card (you check it), and used word
    for word in every shot, so clothes and accessories don't drift (the rewrite itself never describes looks)."""
    def test_qwen_sees_only_their_original_photos_and_the_line_is_a_suggestion(self):
        import tempfile as tf
        cid = self.ids['Maya']
        with tf.TemporaryDirectory() as d:
            req = self.s.describe_request(cid, d)
            self.assertTrue(1 <= len(req['images']) <= 4 and all(Path(j).is_file() for _, j in req['images']))
        self.assertTrue(all(l.startswith('Maya (an ORIGINAL photo)') for l, _ in req['images']))
        self.assertIn('no guesses about age, body, skin, ethnicity', req['system'])
        r = self.s.describe_look(cid, 'Look line: Maya wears black basketball jersey with white "NEW YORK 88" print, black shorts, white sneakers, dark hair in a high ponytail.')
        self.assertEqual(r['description'], 'black basketball jersey with white NEW YORK 88 print, black shorts, white sneakers, dark hair in a high ponytail')
        self.assertEqual(self.s.state()['characters'][cid].get('description'), r['current'], 'nothing is saved until you press Save')
        self.s.update_character(cid, description=r['description'])
        p1 = self.s.plan('Maya walks to the window', people=['Maya'], mode='next'); p2 = self.s.plan('Maya sits down', people=['Maya'], mode='next')
        self.assertIn('white NEW YORK 88 print', p1['prompt']); self.assertIn('white NEW YORK 88 print', p2['prompt'], 'the same words in every shot')
        with self.assertRaises(sv.StudioError): self.s.describe_look(cid, '  ')
    def test_an_empty_look_gets_a_tip(self):
        cid = self.ids['Grandpa']; self.s.update_character(cid, description='')
        p = self.s.plan('Grandpa waits', people=['Grandpa'])
        self.assertTrue(any('📝 Describe from photos' in a for a in p['assumptions']), p['assumptions'])
    def test_one_upload_only_so_two_outfits_never_mix(self):
        import tempfile as tf
        cid = self.ids['Maya']
        src = self.t / 'other_outfit.png'; shutil.copyfile(ROOT / 'originals' / 'grandpa_original_upper.png', src)
        self.s.add_media(cid, src, attest_original=True, kind='upper')
        st = self.s.state(); R = st['refs']
        srcs = {R[r].get('source_sha256') or R[r]['sha256'] for r in st['characters'][cid]['refs'] if R[r]['kind'] in ('full', 'upper', 'face') and R[r].get('variant', 'raw') == 'raw'}
        self.assertGreaterEqual(len(srcs), 2, 'two uploads')
        with tf.TemporaryDirectory() as d: req = self.s.describe_request(cid, d)
        self.assertGreaterEqual(len(req['images']), 2, 'the video (more stills) wins, not the single photo')

class TrimsAlwaysRender(Base):
    """V0.9.23 (found by the stress test): a 13-frame trim was accepted, and rendering the movie then failed with an
    internal error (a clip needs at least 24 frames)."""
    def test_a_too_short_trim_is_refused_and_an_old_one_never_breaks_the_render(self):
        p = self.s.plan('Maya waves', people=['Maya']); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        q = self.s.plan('Grandpa answers her', people=['Grandpa'], mode='next'); deliver_take(self.s, q, 'Shot02_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
        with self.assertRaisesRegex(sv.StudioError, 'TRIM_AT_LEAST_1_SECOND'): self.s.set_trim(q['shot'], 1, 16, 29)
        self.s._append('TRIM_SET', {'shot': q['shot'], 'take': 1, 'in': 16, 'out': 29, 'basis': 'HUMAN', 'learn': None})   # saved by an older version
        tl = self.s.timeline(); c = next(x for x in tl if x['shot'] == q['shot'])
        self.assertGreaterEqual(c['out'] - c['in'], 24)
        self.assertTrue(any('shorter than 1 s' in x for x in getattr(self.s, 'timeline_problems', [])))
        r = self.s.render(); self.assertTrue(Path(r['path']).is_file())
        self.s.set_trim(q['shot'], 1, 30, 100)                                     # a proper trim still wins
        self.assertEqual([(x['in'], x['out']) for x in self.s.timeline() if x['shot'] == q['shot']], [(30, 100)])
    def test_what_is_not_there_is_dropped(self):
        cid = self.ids['Maya']
        r = self.s.describe_look(cid, 'Long wavy blonde hair, dark blue and beige top with white trim, dark lipstick, no visible jewelry or accessories')
        self.assertEqual(r['description'], 'Long wavy blonde hair, dark blue and beige top with white trim, dark lipstick')

class FreshSeeds(Base):
    """V0.9.25: no take ever gets a seed another take had (same seed + same prompt = the same video)."""
    def seeds(self):
        return [e['payload']['seed'] for e in self.s.state()['events'] if e['kind'] == 'SHOT_PLANNED']
    def test_discard_then_plan_again_gets_a_new_seed(self):
        a = self.s.plan('Maya waves', mode='next'); self.s.discard(a['shot'])
        b = self.s.plan('Maya waves', mode='next')
        self.assertEqual((a['shot'], a['take']), (b['shot'], b['take']), 'same number back...')
        self.assertNotEqual(a['seed'], b['seed'], '...but never the same seed')
    def test_undo_then_retake_gets_a_new_seed(self):
        self.s.plan('Maya waves'); r = self.s.plan('Maya waves', mode='retake'); self.s.discard(1, r['take'])
        r2 = self.s.plan('Maya waves', mode='retake'); self.assertEqual(r2['take'], r['take']); self.assertNotEqual(r2['seed'], r['seed'])
    def test_a_scene_planned_again_gets_new_seeds(self):
        shots = [{'framing': 'wide', 'people': ['Maya'], 'direction': 'Maya stands alone in the hallway, looking at her phone.'},
                 {'framing': 'close_up', 'people': ['Maya'], 'direction': 'Maya looks up and smiles at the camera.'}]
        first = [p['seed'] for p in self.s.plan_written_scene('notes', shots)['plans']]
        for sh in sorted(self.s.state()['shots']): self.s.discard(sh)
        again = [p['seed'] for p in self.s.plan_written_scene('notes', shots)['plans']]
        self.assertFalse(set(first) & set(again))
    def test_generate_again_after_it_was_sent_is_a_new_take_with_a_new_seed(self):
        from test_studio_v081 import fake_comfy
        p = self.s.plan('Maya waves'); self.s.generate(1, 1, url='http://x', opener=fake_comfy())
        sh, tk = self.s.retry_plan(1, 1, 'same'); q = self.s.plan_record(self.s.state(), sh, tk)
        self.assertEqual((sh, tk), (1, 2)); self.assertNotEqual(q['seed'], p['seed']); self.assertEqual(q['prompt'], p['prompt'])
    def test_another_take_of_any_shot(self):
        self.s.plan('Maya waves', mode='next'); self.s.plan('Grandpa answers her', mode='next')
        t = self.s.another_take(1); st = self.s.state()
        self.assertEqual(t, 2); self.assertEqual(st['shots'][1]['plans'][-1]['text'], st['shots'][1]['plans'][0]['text'])
        with self.assertRaisesRegex(sv.StudioError, 'NO_SUCH_SHOT'): self.s.another_take(9)
    def test_every_seed_is_unique(self):
        self.s.setting(prompt_format='official'); p = self.s.plan('Maya walks towards Grandpa'); self.s.more_takes(1, 1, 4); self.s.discard(1, 4); self.s.more_takes(1, 1, 3)
        self.s.ab_test(1, 'enhance'); ss = self.seeds()
        self.assertEqual(len(ss) - 1, len(set(ss)), 'only the A/B pair shares a seed (on purpose)')

class OnePersonIsOnePerson(unittest.TestCase):
    """V0.9.26: a hand, a T-shirt print, a phone or a poster is not a second person."""
    @classmethod
    def setUpClass(cls):
        import cv2, studio_media_v080 as m
        cls.cv2, cls.m = cv2, m
        cls.t = tempfile.TemporaryDirectory(); cls.T = Path(cls.t.name)
        im = m.sample_frames(ROOT / 'reference' / 'studio_media' / 'TEST_take.mp4', 4)[1][1]; f = m.faces(im)[0]; x, y, w, h = f['box']
        face = im[y:y + h, x:x + w]; H, W = im.shape[:2]
        def paste(dst, cx, cy, scale):
            d = dst.copy(); s = cv2.resize(face, None, fx=scale, fy=scale); hh, ww = s.shape[:2]
            x0, y0 = int(cx * W - ww / 2), int(cy * H - hh / 2); d[y0:y0 + hh, x0:x0 + ww] = s; return d
        cls.one = im; cls.face = f
        cls.print_ = paste(im, f['cx'], min(0.88, f['cy'] + f['h'] * 1.6), 0.4)
        cls.child = paste(im, f['cx'], min(0.88, f['cy'] + f['h'] * 1.6), 0.85)      # nearly as big: maybe a child in front
        cv2.imwrite(str(cls.T / 'print.png'), cls.print_)
        vw = cv2.VideoWriter(str(cls.T / 'print.mp4'), cv2.VideoWriter_fourcc(*'mp4v'), 24, (W, H))
        for k in range(72): vw.write(cls.print_)
        vw.release()
    @classmethod
    def tearDownClass(cls): cls.t.cleanup()
    def test_a_print_on_the_shirt_is_not_a_second_person(self):
        self.assertEqual(len(self.m.people_faces(self.one)), 1)
        if len(self.m.faces(self.print_)) < 2: self.skipTest('the fast finder did not see the print on this machine')
        self.assertEqual(len(self.m.people_faces(self.print_)), 1)
        refs = self.m.person_refs_from_image(self.T / 'print.png', self.T / 'a', 'p')          # no "choose which" question
        if len(self.m.faces(self.child)) == 2: self.assertEqual(len(self.m.people_faces(self.child)), 2, 'a big face there is asked about')
        self.assertTrue(refs)
        refs = self.m.extract_person_refs(self.T / 'print.mp4', self.T / 'v', 'p'); self.assertTrue(refs)
    def test_an_unsure_extra_face_needs_yunet_to_agree(self):
        f = self.face; wall = {'cx': 0.06, 'cy': 0.08, 'w': f['w'], 'h': f['h'], 'score': 0.8, 'box': [0, 0, 1, 1]}
        self.assertEqual(len(self.m.people_faces(self.one, [f, wall])), 1, 'nothing at that spot for YuNet: not a person')
        self.assertEqual(len(self.m.people_faces(self.one, [f, {**wall, 'score': 0.97}])), 2, 'very sure: still counted')
    def test_two_real_people_are_still_two(self):
        import variants as V
        two = V.two_people_video(self.T / 'two.mp4')
        with self.assertRaisesRegex(ValueError, 'SEVERAL_PEOPLE_CHOOSE_WHICH:2'): self.m.extract_person_refs(two, self.T / 'b', 'p')
    def test_its_just_one_person(self):
        orig = self.m.people_faces
        try:   # as if the finder still saw two: you answer "It's just one person"
            self.m.people_faces = lambda im, fs=None: (lambda r: r + [{**r[0], 'cx': 0.05, 'cy': 0.05, 'h': r[0]['h'] * 0.9, 'score': 0.5}] if r else r)(orig(im, fs))
            with self.assertRaisesRegex(ValueError, 'SEVERAL_PEOPLE_CHOOSE_WHICH'): self.m.person_refs_from_image(self.T / 'print.png', self.T / 'c', 'p')
            self.assertTrue(self.m.person_refs_from_image(self.T / 'print.png', self.T / 'c', 'p', who='only'))
            with self.assertRaisesRegex(ValueError, 'SEVERAL_PEOPLE_CHOOSE_WHICH'): self.m.extract_person_refs(self.T / 'print.mp4', self.T / 'd', 'p')
            self.assertTrue(self.m.extract_person_refs(self.T / 'print.mp4', self.T / 'd', 'p', who='only'))
        finally: self.m.people_faces = orig

def _write_st(path, tensors, meta=None):
    """Minimal safetensors writer for the tests: {name: (dtype, shape, raw bytes)}."""
    import struct as _s
    hdr, off, blobs = {}, 0, []
    for k, (dt, sh, raw) in tensors.items():
        hdr[k] = {'dtype': dt, 'shape': list(sh), 'data_offsets': [off, off + len(raw)]}; off += len(raw); blobs.append(raw)
    if meta: hdr['__metadata__'] = meta
    hj = json.dumps(hdr).encode(); hj += b' ' * (-len(hj) % 8)
    with open(path, 'wb') as f:
        f.write(_s.pack('<Q', len(hj))); f.write(hj); [f.write(b) for b in blobs]

class PoseControlNetForTheFullBase(unittest.TestCase):
    """V0.9.26: Comfy-Org's pruned pose ControlNet (curve-basis AdaLN, 8 wide) + Alibaba's full AdaLN layers (2688)."""
    H, BLOCKS, ROWS = 16, 2, 6 * 3 * 16
    def setUp(self):
        import studio_posebuild_v0926 as pb; self.pb = pb
        self.t = tempfile.TemporaryDirectory(); self.T = Path(self.t.name); rng = np.random.default_rng(3)
        self.bf = lambda a: pb.to_bf16(np.asarray(a, '<f4').tobytes(), 'F32')
        self.after = [rng.standard_normal((self.H, self.H)).astype('<f4') for _ in range(self.BLOCKS)]
        self.full_w = [rng.standard_normal((self.ROWS, pb.FULL_T_DIM)).astype('<f4') for _ in range(self.BLOCKS)]
        self.full_b = [rng.standard_normal(self.ROWS).astype('<f4') for _ in range(self.BLOCKS)]
        self.comfy = self.T / 'comfy.safetensors'; self.ali = self.T / 'ali.safetensors'
        self.make()
    def tearDown(self): self.t.cleanup()
    def make(self, *, ali_blocks=None, after_noise=0.0, curve=True, comfy_t=8):
        c, a = {'control_proj_in.weight': ('BF16', (self.H, 49 * 4), self.bf(np.ones((self.H, 196))))}, {}
        for i in range(self.BLOCKS):
            c[f'control_blocks.{i}.after_proj.weight'] = ('BF16', (self.H, self.H), self.bf(self.after[i]))
            c[f'control_blocks.{i}.attn.qkv_proj.weight'] = ('BF16', (3 * self.H, self.H), self.bf(np.full((3 * self.H, self.H), i)))
            c[f'control_blocks.{i}.adaln_proj.linear.weight'] = ('BF16', (self.ROWS, comfy_t), self.bf(np.zeros((self.ROWS, comfy_t))))
            c[f'control_blocks.{i}.adaln_proj.linear.bias'] = ('BF16', (self.ROWS,), self.bf(np.zeros(self.ROWS)))
        for i in range(self.BLOCKS if ali_blocks is None else ali_blocks):
            a[f'transformer.control_blocks.{i}.after_proj.weight'] = ('F32', (self.H, self.H), (self.after[i] + after_noise).astype('<f4').tobytes())
            a[f'transformer.control_blocks.{i}.adaln_proj.linear.weight'] = ('F32', (self.ROWS, self.pb.FULL_T_DIM), self.full_w[i].tobytes())
            a[f'transformer.control_blocks.{i}.adaln_proj.linear.bias'] = ('F32', (self.ROWS,), self.full_b[i].tobytes())
            a[f'transformer.control_blocks.{i}.ff.net.0.proj.weight'] = ('F32', (8, self.H), np.zeros((8, self.H), '<f4').tobytes())
        meta = {'control_blocks_places': '[0, 25]', **({'minimax_h3_fun_controlnet': 'adaln_basis'} if curve else {})}
        _write_st(self.comfy, c, meta); _write_st(self.ali, a)
    def test_builds_the_full_form(self):
        out = self.T / 'built.safetensors'
        r = self.pb.build(self.comfy, out, ali=str(self.ali), log=lambda *_: None)
        self.assertEqual(r['blocks'], 2)
        b, c = self.pb.Source(out), self.pb.Source(self.comfy)
        self.assertNotIn('minimax_h3_fun_controlnet', b.meta, 'ComfyUI then builds the full form (2688, with SiLU)')
        self.assertEqual(b.meta['control_blocks_places'], '[0, 25]')
        for i in range(2):
            k = f'control_blocks.{i}.adaln_proj.linear.weight'
            self.assertEqual(b.header[k]['shape'], [self.ROWS, 2688]); self.assertEqual(b.header[k]['dtype'], 'BF16')
            self.assertEqual(b.tensor_bytes(k), self.bf(self.full_w[i]), "Alibaba's full layer, rounded to bf16")
            self.assertEqual(b.tensor_bytes(k.replace('weight', 'bias')), self.bf(self.full_b[i]))
            for k2 in (f'control_blocks.{i}.after_proj.weight', f'control_blocks.{i}.attn.qkv_proj.weight'):
                self.assertEqual(b.tensor_bytes(k2), c.tensor_bytes(k2), "everything else is Comfy-Org's, byte for byte")
        self.assertNotIn('transformer.control_blocks.0.ff.net.0.proj.weight', b.header, 'nothing else from Alibaba')
        self.assertFalse(list(self.T.glob('*.partial')))
    def test_only_the_needed_bytes_are_fetched_from_a_url(self):
        got = []
        class R:
            def __init__(s, b): s.b = b
            def __enter__(s): return s
            def __exit__(s, *a): pass
            def read(s): return s.b
        def opener(rq, timeout=None):
            a, b = map(int, rq.headers['Range'].split('=')[1].split('-'))
            with open(self.ali, 'rb') as f: f.seek(a); d = f.read(b - a + 1)
            got.append(len(d)); return R(d)
        self.pb.build(self.comfy, self.T / 'u.safetensors', ali='https://example/ali.safetensors', opener=opener, log=lambda *_: None)
        self.assertLess(sum(got), self.ali.stat().st_size, 'range requests, not the whole file')
    def test_refuses_mismatched_files(self):
        self.make(ali_blocks=1)
        with self.assertRaisesRegex(self.pb.BuildError, 'VERSION_MISMATCH.*2 control blocks.*1'): self.pb.build(self.comfy, self.T / 'x', ali=str(self.ali), log=lambda *_: None)
        self.make(after_noise=1.0)
        with self.assertRaisesRegex(self.pb.BuildError, 'VERSION_MISMATCH: control_blocks.0.after_proj'): self.pb.build(self.comfy, self.T / 'x', ali=str(self.ali), log=lambda *_: None)
        self.make(curve=False, comfy_t=2688)
        with self.assertRaisesRegex(self.pb.BuildError, 'ALREADY_FULL_FORM'): self.pb.build(self.comfy, self.T / 'x', ali=str(self.ali), log=lambda *_: None)
        self.assertFalse((self.T / 'x').exists())
    def test_the_director_asks_for_the_built_file_and_says_what_it_costs(self):
        import studio_pose_v0921 as ps
        self.assertEqual(ps.MODELS['controlnet'][1], self.pb.OUT_NAME)
        import comfy_graph_v0739 as cg
        self.assertEqual({k: v[1] for k, v in ps.MODELS.items()}, cg.POSE_FILES, 'the strict graph check allows exactly these files')
        def fetch(names):
            info = {n: {'input': {'required': {k: ['STRING'] for k in ks}}} for n, ks in ps.NODE_INPUTS.items()}
            info['ModelPatchLoader'] = {'input': {'required': {'name': [names]}}}
            info['CheckpointLoaderSimple'] = {'input': {'required': {'ckpt_name': [[ps.MODELS['sdpose'][1]]]}}}
            info['UNETLoader'] = {'input': {'required': {'unet_name': [[ps.MODELS['detector'][1]]]}}}
            return lambda n: info.get(n)
        r = ps.readiness(fetch([self.pb.COMFY_NAME]))                 # you have Comfy-Org's file (the one that failed)
        self.assertEqual(r['missing_models'], ['controlnet']); self.assertTrue(r['builds_controlnet']); self.assertEqual(r['download_gb'], 5)
        r = ps.readiness(fetch([]))
        self.assertEqual(r['download_gb'], 14)
        self.assertTrue(ps.readiness(fetch([self.pb.OUT_NAME]))['ready'])

class LivelyMovement(Base):
    """V0.9.27 🏃: the prompt and the rewrite ask H3 for continuous motion (MiniMax's prompt guides); 'natural' keeps the old wording."""
    DAMP = ('never theatrical', 'understated', 'unhurried', 'pauses are welcome', 'brief, natural pause', 'without freezing', 'hold still')
    def desc(self, p): return p['prompt'].split('detailed_description:\n')[1].split('\n\noverall_soundscape')[0]
    def test_lively_is_the_default_and_drops_the_damping_words(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya walks towards Grandpa, then they hug and Maya says "I missed you"', mode='next'); d = self.desc(p)
        for w in self.DAMP: self.assertNotIn(w, d)
        self.assertIn('flow into one another without stopping', d); self.assertIn('keeps moving naturally the whole time', d)
        self.assertIn('moves gently with the action', d, 'one gentle camera move in MiniMax wording'); self.assertIn('with small amplitude', d)
        self.assertIn('<d>[English] I missed you.</d>', d)
        self.s.setting(motion='natural'); q = self.s.plan('Maya walks towards Grandpa, then they hug', mode='retake'); e = self.desc(q)
        self.assertIn('brief, natural pause', e); self.assertIn('without freezing', e); self.assertNotIn('moves gently with the action', e)
        with self.assertRaisesRegex(sv.StudioError, 'MOTION_LIVELY_OR_NATURAL'): self.s.setting(motion='wild')
    def test_your_camera_words_are_not_doubled(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('the camera pans left as Maya walks towards Grandpa', mode='next')
        self.assertNotIn('moves gently with the action', self.desc(p))
    def test_classic_format_too(self):
        p = self.s.plan('Maya smiles at Grandpa', mode='next')
        for w in ('never theatrical', 'understated'): self.assertNotIn(w, p['prompt'])
        self.assertIn('moves gently with the action', p['prompt'])
    def test_a_long_rewrite_keeps_the_summary_short(self):
        self.s.setting(prompt_format='official')
        long = ('Maya stands on the left by the window and slowly turns towards Grandpa as he steps in from the right; ' * 4).strip()
        p = self.s.plan(long, mode='next')
        summ = p['prompt'].split('summary:\n')[1].split('\n\nretention_analysis')[0]
        self.assertLess(len(summ.split()), 80); self.assertGreater(self.desc(p).count('slowly turns towards Grandpa'), 2, 'the whole direction is in the description')
    def test_the_rewriter_is_briefed_for_motion(self):
        import studio_rewrite_v0913 as rw
        r = rw.build_request('Maya walks in', mode='shot', cast=[{'name': 'Maya', 'pronoun': 'she'}], seconds=8)
        self.assertIn('CONTINUOUS movement', r['system']); self.assertIn('short beats IN PLAYBACK ORDER that fill all 8 seconds', r['system']); self.assertIn('at most 3 of them', r['system'])   # V0.9.54 big actions: 2-3 s each
        self.assertIn('with small amplitude', r['system']); self.assertNotIn('small natural movements; no rushing', r['system'])
        self.assertIn('NEVER describe how anyone looks', r['system'], 'looks still come only from the photos and the card')
        c = rw.build_request('Maya walks in', mode='shot', cast=[{'name': 'Maya'}], camera_chosen=True)
        self.assertIn('do NOT write any camera movement', c['system'])
        n = rw.build_request('Maya walks in', mode='shot', cast=[{'name': 'Maya'}], motion='natural')
        self.assertIn('small natural movements; no rushing', n['system']); self.assertNotIn('CONTINUOUS', n['system'])
        req, _ = self.s.rewrite_request('Maya walks in', people=['Maya'], camera='push_in')
        self.assertIn('do NOT write any camera movement', req['system']); self.assertEqual(req['motion'], 'lively')
        self.s.setting(motion='natural'); req, _ = self.s.rewrite_request('Maya walks in', people=['Maya'])
        self.assertEqual(req['motion'], 'natural')
    def test_ab_lively_vs_calm_and_loras_on_vs_off(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya walks towards Grandpa, then they hug', mode='next')
        r = self.s.ab_test(p['shot'], 'motion')
        self.assertEqual(r['a']['seed'], r['b']['seed']); self.assertIn('brisk real-time speed', r['a']['prompt']); self.assertNotIn('brisk real-time speed', r['b']['prompt'])
        with self.assertRaisesRegex(sv.StudioError, 'AB_LORAS_ADD_A_LORA_IN_SETTINGS_FIRST'): self.s.ab_test(p['shot'], 'loras')
        self.s.setting(loras=[{'name': 'motion_lora.safetensors', 'strength': 0.5, 'scope': 'all'}])
        r = self.s.ab_test(p['shot'], 'loras')
        self.assertEqual(r['a']['seed'], r['b']['seed']); self.assertEqual([l['name'] for l in r['a']['loras']], ['motion_lora.safetensors'])
        self.assertEqual(r['b']['loras'], []); self.assertEqual(r['a']['prompt'], r['b']['prompt'], 'only the LoRA differs')

class MovementScoreAndExamples(Base):
    """V0.9.27: 🏃 movement measured on every take (for A/B), worked examples for the rewrite, real-time speed."""
    def test_movement_score_bands(self):
        mk = lambda vals: {'method': 'FARNEBACK_DENSE_FLOW', 'local': [0.0] + vals, 'global': [[0.0, 0.0]] * (len(vals) + 1)}
        still = m.movement_score(mk([0.02] * 120)); self.assertEqual(still['level'], 'low'); self.assertGreater(still['longest_still_s'], 4)
        lively = m.movement_score(mk([0.6] * 120)); self.assertEqual(lively['level'], 'high'); self.assertEqual(lively['longest_still_s'], 0)
        self.assertEqual(m.movement_score(mk([0.0] * 12 + [0.25] * 100))['level'], 'medium', 'the still first half second is skipped')
        self.assertIsNone(m.movement_score({'method': 'NOT_MEASURED'})); self.assertIsNone(m.movement_score(mk([0.3] * 10)))
    def test_every_take_card_shows_it(self):
        p = self.s.plan('Maya waves', mode='next'); deliver_take(self.s, p, 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        t = self.s.summary()['shots'][0]['takes'][0]
        self.assertIn(t['movement']['level'], ('low', 'medium', 'high')); self.assertIn('longest_still_s', t['movement'])
        st = self.s.state(); tk = st['shots'][1]['takes'][0]; tk['analysis'].pop('movement')        # an older take: from its file
        self.assertEqual(self.s.take_movement(tk)['mean'], t['movement']['mean'])
    def test_the_rewrite_gets_worked_examples_that_never_leak(self):
        import studio_rewrite_v0913 as rw
        r = rw.build_request('Maya walks in', mode='shot', cast=[{'name': 'Maya'}])
        self.assertIn('TWO EXAMPLES', r['system']); self.assertIn('NEVER reuse the names', r['system']); self.assertIn('brisk, real-time speed', r['system'])
        self.assertNotIn('TWO EXAMPLES', rw.build_request('x y', mode='shot', cast=[], motion='natural')['system'])
        with self.assertRaisesRegex(ValueError, 'REWRITE_COPIED_THE_EXAMPLE'):
            rw.check('{"direction": "Ximena walks over to Maya and waves at her."}', mode='shot', original='Maya waves', names=['Maya'])
        ok = rw.check('{"direction": "Orrin walks over to Maya and waves at her."}', mode='shot', original='Orrin waves', names=['Maya', 'Orrin'])
        self.assertIn('Orrin', ok['direction'], 'one of YOUR people may be called that')
    def test_real_time_speed_in_the_prompt(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya waves', mode='next')['prompt']; self.assertIn('at brisk real-time speed', p); self.assertNotIn('slow motion', p, 'V0.9.35: said positively')
    def test_the_rewrite_knows_the_framing(self):
        req, _ = self.s.rewrite_request('Maya hears the news', people=['Maya'], framing='close')
        self.assertIn('FRAMING: The shot is a CLOSE-UP', req['user']); self.assertIn('nobody walks across the room', req['user'])
        req, _ = self.s.rewrite_request('Maya hears the news', people=['Maya'])
        self.assertNotIn('FRAMING:', req['user'])

class RealLifeLook(Base):
    """V0.9.27 🎥: 'real_life' (default) asks H3 for footage that looks filmed for real; 'cinematic' is the older polished look."""
    def desc(self, p): return p['prompt'].split('detailed_description:\n')[1].split('\n\noverall_soundscape')[0]
    def test_real_life_is_the_default(self):
        self.s.setting(prompt_format='official')
        d = self.desc(self.s.plan('Maya walks towards Grandpa', mode='next'))
        self.assertTrue(d.startswith('Live-action, real-life footage. Tone: Naturalistic, true-to-life, believable human performance.'), d[:120])
        for w in ('looks filmed for real', 'exactly as it is in real life', 'true, ungraded colours', 'Live-action photography of real people', 'handheld'): self.assertIn(w, d)
        for w in ('beauty filter', 'waxy', 'CGI', 'video-game'): self.assertNotIn(w, d, 'V0.9.35: no negative wording (H3 has no negative prompt)')
        for w in ('film-like contrast', 'shallow depth of field', 'cinematic'): self.assertNotIn(w, d)
        self.s.setting(look='cinematic'); c = self.desc(self.s.plan('Maya walks towards Grandpa', mode='retake'))
        self.assertIn('Live-action film. Tone: Naturalistic, cinematic', c); self.assertIn('film-like contrast', c)
        self.assertNotIn('looks filmed for real', c); self.assertIn('pushing in with small amplitude.', c)
        with self.assertRaisesRegex(sv.StudioError, 'LOOK_REAL_LIFE_OR_CINEMATIC'): self.s.setting(look='anime')
    def test_your_own_tone_is_kept(self):
        self.s.setting(prompt_format='official'); st = self.s.state()
        import studio_prompts_v094 as sp
        st['project']['tone'] = 'gritty, tense thriller'; self.assertEqual(sp.tone_of(st), 'gritty, tense thriller')
    def test_classic_format_and_ab(self):
        p = self.s.plan('Maya waves', mode='next')
        self.assertIn('SINGLE UNBROKEN real-life shot', p['prompt']); self.assertIn('looks filmed for real', p['prompt'])
        r = self.s.ab_test(p['shot'], 'look')
        self.assertEqual(r['a']['seed'], r['b']['seed']); self.assertIn('real-life', r['a']['prompt']); self.assertIn('cinematic shot', r['b']['prompt'])

class NobodyTalksWithoutLines(Base):
    """V0.9.27: with no line written nobody talks (H3 filled "any talk is brief, in their own words" with gibberish)."""
    def test_official(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya walks towards Grandpa', mode='next')['prompt']
        self.assertIn('Everyone in this shot stays silent', p); self.assertIn('the only human sounds are breaths', p.split('overall_soundscape:')[1])
        self.assertNotIn('in their own words', p)
        q = self.s.plan('Maya walks towards Grandpa and says "Hi"', mode='next')['prompt']
        self.assertNotIn('Everyone in this shot stays silent', q); self.assertIn('<d>[English] Hi.</d>', q); self.assertIn('stays silent and reacts visibly', q)
    def test_the_rewriter_is_told(self):
        import studio_rewrite_v0913 as rw
        self.assertIn('nobody talks in this shot', rw.build_request('Maya waits', mode='shot', cast=[{'name': 'Maya'}])['system'])
    def test_ad_lib_is_still_there(self):
        self.s.setting(prompt_format='official', speech='natural')
        p = self.s.plan('Maya walks towards Grandpa', mode='next')['prompt']
        self.assertIn('in their own words', p); self.assertNotIn('Everyone in this shot stays silent', p)

class FaithfulToTheReferences(Base):
    """V0.9.27 🪞: exactly as in the photos, nothing beautified (default on)."""
    def test_on_by_default_in_both_formats(self):
        p = self.s.plan('Maya waves', mode='next')['prompt']
        self.assertIn('Every person appears unretouched, exactly as in their references', p); self.assertIn('pores, freckles, moles, wrinkles', p)
        self.s.setting(prompt_format='official'); q = self.s.plan('Maya waves at the beautiful hallway', mode='next')['prompt']
        self.assertIn('Every person appears unretouched', q.split('summary:')[0], 'V0.9.35: in subject_definitions'); self.assertNotIn('unretouched', q.split('detailed_description:')[1]); self.assertNotIn('flattering', q, 'no beautifying light')
        self.s.setting(faithful=False); r = self.s.plan('Maya waves at the beautiful hallway', mode='next')['prompt']
        self.assertNotIn('unretouched', r); self.assertIn('flattering', r)
    def test_ab(self):
        p = self.s.plan('Maya waves', mode='next'); r = self.s.ab_test(p['shot'], 'faithful')
        self.assertEqual(r['a']['seed'], r['b']['seed']); self.assertIn('unretouched', r['a']['prompt']); self.assertNotIn('unretouched', r['b']['prompt'])

class ReferenceClipSeconds(Base):
    """V0.9.27 🎞: the 3 s reference clip comes from the best 3 s of your video (face visible, moving), or the 3 s you pick."""
    def video(self):
        import cv2
        out = self.t / 'late_person.mp4'; tmp = self.t / 'empty.mp4'
        h, w = 1344, 768; im = np.full((h, w, 3), 118, np.uint8)     # an empty, text-free room tone (a sign would count as a caption)
        im[:, :, 0] = 104; im[h // 2:, :, :] = 92
        vw = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*'mp4v'), 24, (w, h))
        for _ in range(24 * 6): vw.write(im)
        vw.release()
        from studio_fixture import person_video
        person = person_video(self.t / 'person.mp4')                 # the clip the fixture's Maya is made from (keeps a clip)
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(tmp), '-i', str(person), '-filter_complex',
                        '[0:v]scale=768:1344,setsar=1,fps=24[a];[1:v]scale=768:1344,setsar=1,fps=24[b];[a][b]concat=n=2:v=1:a=0', '-an',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(out)], check=True)
        return out
    def test_auto_pick_then_your_pick(self):
        v = self.video()
        start, info = m.best_clip_start(v)
        self.assertGreaterEqual(start, 5.5, f'the person only appears after 6 s; the middle would be {(m.probe(v)["duration"] - 3) / 2:.1f} s')
        cid = self.s.add_character('Lia', pronoun='she')
        self.s.add_media(cid, v, attest_original=True)
        st = self.s.state(); clip = next(r for r in st['refs'].values() if r['owner'] == cid and r['kind'] == 'ref_clip')
        self.assertEqual(clip['chosen'], 'auto'); self.assertGreaterEqual(clip['start'], 5.5); self.assertIn('face visible', clip['why'])
        card = next(c for c in self.s.summary()['characters'] if c['id'] == cid)
        info = next(r for r in card['refs'] if r['kind'] == 'ref_clip'); self.assertTrue(info['original']); self.assertAlmostEqual(info['source_seconds'], 10.2, delta=0.6)
        pick = 6.0 if clip['start'] >= 6.75 else 7.0           # V0.9.114: a second other than the auto pick (the same one is the same clip)
        nid = self.s.set_clip_start(clip['id'], pick)
        st = self.s.state(); new = st['refs'][nid]
        self.assertTrue(st['refs'][clip['id']].get('removed')); self.assertEqual((new['start'], new['chosen']), (pick, 'you'))
        self.assertNotEqual(new['sha256'], clip['sha256']); self.assertEqual(new['source_sha256'], clip['source_sha256'])
        self.assertTrue((self.s.input_dir / new['input_name']).is_file())
        self.assertEqual(self.s.set_clip_start(nid, 99)[:0], '', 'clamped to the end, no error')
        with self.assertRaisesRegex(sv.StudioError, 'NOT_A_REFERENCE_CLIP'): self.s.set_clip_start('nope', 1)

class SomeoneNotInTheStartPicture(Base):
    """V0.9.27: a start / end picture that doesn't show everyone in the shot: Qwen is only asked about who is in it, the
    rewrite and H3 are told the others come in during the shot."""
    def start_ref(self):
        st = self.s.state(); g = self.ids['Grandpa']
        return next(r for r in st['characters'][g]['refs'] if st['refs'][r]['kind'] == 'full' and st['refs'][r].get('variant', 'raw') == 'raw')
    def test_who_is_in_the_picture(self):
        st = self.s.state(); r = st['refs'][self.start_ref()]
        seen = self.s.people_in_picture(st, str(self.s.input_dir / r['input_name']), [self.ids['Maya'], self.ids['Grandpa']])
        if seen and seen.get('unsure'): self.skipTest('identity models could not tell on this machine')
        self.assertEqual(seen['present'], ['Grandpa']); self.assertEqual(seen['absent'], ['Maya'])
    def test_the_rewrite_never_asks_about_someone_who_is_not_there(self):
        with tempfile.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya walks in and hugs Grandpa', people=['Maya', 'Grandpa'], start_frame=self.start_ref(), pictures_dir=d)
        seen = req.get('in_pictures', {}).get('start')
        if not seen or seen.get('unsure'): self.skipTest('identity models could not tell on this machine')
        stand = next(x for x in req['pre_steps'] if x['key'] == 'STAND')['prompt']
        self.assertIn('Only Grandpa is in this picture. Maya is NOT in it', stand); self.assertNotIn('Maya on the left', stand)
        self.assertIn('NOT IN THE START PICTURE: Maya', req['user']); self.assertIn('Never place Maya anywhere at the start', req['user'])
    def test_h3_is_told_too(self):
        p = self.s.plan('Maya walks in and hugs Grandpa', mode='next', start_frame=self.start_ref())
        if p.get('action') != 'PLANNED': self.skipTest(str(p.get('question') or p.get('action')))
        if not p.get('frame_note'): self.skipTest('identity models could not tell on this machine')
        self.assertIn('Maya is not in the first frame: she comes into the frame during the shot', p['prompt'])
        q = self.s.plan('Maya walks in and hugs Grandpa', mode='retake')
        self.assertIn('The video opens exactly on the given first frame', q['prompt']); self.assertIn('Maya is not in the first frame', q['prompt'], 'a retake keeps the start picture and the note')
        n = self.s.plan('Maya hugs Grandpa', mode='next'); self.assertNotIn('not in the first frame', n['prompt'], 'only with that picture')

class FaceAssignment(unittest.TestCase):
    """V0.9.27: one face, two people: the face goes to the person it matches, not to whoever is first in the list."""
    def test_fewer_faces_than_people(self):
        e = lambda *v: np.array(v, float) / np.linalg.norm(v)
        people = {'maya': e(1, 0, 0), 'grandpa': e(0, 1, 0)}
        got = idn.assign([{'emb': e(0.1, 1, 0)}], people)
        self.assertEqual(list(got), ['grandpa']); self.assertGreater(got['grandpa'][0], 0.9); self.assertGreater(got['grandpa'][2], 0.5)
        two = idn.assign([{'emb': e(0, 1, 0.1)}, {'emb': e(1, 0.1, 0)}], people)
        self.assertGreater(two['maya'][0], 0.9); self.assertGreater(two['grandpa'][0], 0.9)
        three = idn.assign([{'emb': e(1, 0, 0)}, {'emb': e(0, 1, 0)}, {'emb': e(0, 0, 1)}], people)
        self.assertEqual(sorted(three), ['grandpa', 'maya']); self.assertGreater(three['maya'][0], 0.9)

class StaleModuleAfterUpdate(Base):
    """V0.9.27: an old studio_rewrite still in memory after an update is loaded again from disk (it crashed the rewrite)."""
    def test_old_rewrite_module_in_memory(self):
        import studio_rewrite_v0913 as rw
        real = rw.build_request
        rw.build_request = lambda direction, *, mode, cast, place=None, where_things_stand=None, seconds=5, pictures=None, model=None: {}
        try:
            req, _ = self.s.rewrite_request('Maya walks in', people=['Maya'])
            self.assertEqual(req['motion'], 'lively', 'the module was loaded again from disk')
        finally:
            import studio_rewrite_v0913 as rw2
            if 'motion' not in __import__('inspect').signature(rw2.build_request).parameters: rw2.build_request = real

class WhoFollowsTheMovement(Base):
    """V0.9.30 🎭: one person follows the movement video; anyone else in the shot moves on their own."""
    def src(self): return self.s.pose_sources()[0]['id']          # Maya's own video: one person in it
    def test_the_mover_and_the_free_person(self):
        p = self.s.plan('Maya walks to the window while Grandpa reads', people=['Maya', 'Grandpa'], pose={'source': self.src(), 'who': 'Maya'})
        self.assertEqual(p['pose']['who'], self.ids['Maya']); self.assertEqual(p['pose']['movers'], 1)
        self.assertIn('Maya follows the guiding movement. Grandpa is not part of it and moves on his own, as described.', p['prompt'])
        self.assertIn('no stick figures', p['prompt']); self.assertTrue(any('Grandpa moves on his own' in w for w in p['ref_choice']))
        q = self.s.plan('Maya walks to the window while Grandpa reads', mode='retake')
        self.assertEqual(q['pose']['who'], self.ids['Maya'], 'a new take keeps who moves'); self.assertIn('Maya follows the guiding movement', q['prompt'])
        g = self.s.plan('Grandpa walks to the window while Maya reads', mode='next', people=['Maya', 'Grandpa'], pose={'source': self.src(), 'who': 'Grandpa'})
        self.assertIn('Grandpa follows the guiding movement. Maya is not part of it and moves on her own', g['prompt'])
        with self.assertRaisesRegex(sv.StudioError, 'POSE_WHO_IS_NOT_IN_THIS_SHOT'):
            self.s.plan('Maya walks', mode='next', people=['Maya', 'Grandpa'], pose={'source': self.src(), 'who': 'Bob'})
    def test_one_person_needs_no_note(self):
        p = self.s.plan('Maya walks to the window', people=['Maya'], pose={'source': self.src()})
        self.assertNotIn('follows the guiding movement', p['prompt']); self.assertEqual(p['pose']['who'], self.ids['Maya'])
    def test_a_refreshed_prompt_keeps_both_sentences(self):
        p = self.s.plan('Maya walks to the window while Grandpa reads', people=['Maya', 'Grandpa'], pose={'source': self.src(), 'who': 'Maya'})
        st = self.s.state(); rec = self.s.plan_record(st, p['shot'], p['take'])
        import studio_v080 as _sv
        new = self.s._with_note(self.s._with_note('There is no on-screen text, no subtitles and no watermark.', rec.get('frame_note')), rec.get('pose_note'))
        new = self.s._no_lines(new)
        self.assertIn('no stick figures', new); self.assertIn('Maya follows the guiding movement', new)
        self.assertEqual(self.s._no_lines(new), new, 'adding it twice changes nothing')
    def test_the_rewrite_is_told(self):
        req, _ = self.s.rewrite_request('Maya walks to the window while Grandpa reads', people=['Maya', 'Grandpa'], pose={'source': self.src(), 'who': 'Maya'})
        self.assertIn("MOVEMENT GUIDE: Maya's body movement is steered", req['user']); self.assertIn("write Grandpa's own actions in full", req['user'])
        self.assertEqual(req['pose_who'], {'follows': 'Maya', 'free': 'Grandpa'})
        req, _ = self.s.rewrite_request('Maya walks', people=['Maya'], pose={'source': self.src()})
        self.assertNotIn('MOVEMENT GUIDE', req['user'])

class MeasuredSidesInTheStartPicture(Base):
    """V0.9.32: the start-picture step said "the FIRST name is on the left" (just the order you picked them). Now the
    sides come from recognising the faces; not sure -> no names by side at all."""
    def two_people(self, grandpa_left=True):
        import cv2
        st = self.s.state()
        g = next(st['refs'][r] for r in st['characters'][self.ids['Grandpa']]['refs'] if st['refs'][r]['kind'] == 'full' and st['refs'][r].get('variant', 'raw') == 'raw')
        a = m.load_image(self.s.input_dir / g['input_name'])
        b = m.sample_frames(ROOT / 'reference' / 'studio_media' / 'TEST_take.mp4', 4)[1][1]       # Maya's own video
        h = 600; a = cv2.resize(a, (int(a.shape[1] * h / a.shape[0]), h)); b = cv2.resize(b, (int(b.shape[1] * h / b.shape[0]), h))
        return np.hstack([a, b] if grandpa_left else [b, a])
    def test_sides_are_measured_not_guessed(self):
        import studio_rewrite_v0913 as rw
        st = self.s.state(); cids = [self.ids['Maya'], self.ids['Grandpa']]           # picked Maya first
        for left, want in ((True, ['Grandpa', 'Maya']), (False, ['Maya', 'Grandpa'])):
            seen = self.s.people_in_picture(st, self.two_people(left), cids)
            if not seen.get('left_to_right'): self.skipTest('the identity models could not tell on this machine')
            self.assertEqual(seen['left_to_right'], want)
            stand = rw.stand_step('START PICTURE', 'x.jpg', ['Maya', 'Grandpa'], start_picture=True, seen=seen)['prompt']
            self.assertIn(f'{want[0]} is the one on the left, {want[1]} on the right: recognised from their photos', stand)
    def test_not_sure_means_no_names_by_side(self):
        import studio_rewrite_v0913 as rw
        stand = rw.stand_step('START PICTURE', 'x.jpg', ['Maya', 'Grandpa'], start_picture=True, seen={'present': ['Maya', 'Grandpa'], 'absent': [], 'sides_unsure': True})['prompt']
        self.assertIn('"the person on the left"', stand); self.assertNotIn('Maya is the one on the left', stand)
        self.assertIn('the one on the left is to be Maya', rw.pose_step('ACTION PHOTO', 'x.jpg', ['Maya', 'Grandpa'])['prompt'], 'the action photo keeps its mapping')

class SteadyColourMatchedToOriginals(Base):
    """V0.9.33 🎨: the movie render holds a drifting take steady and matches it to YOUR originals, frame by frame."""
    def drifting_take(self, plan, name):
        import cv2
        g = json.loads((self.s.root / 'plans' / plan['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        base = m.sample_frames(EV / 'TEST_take.mp4', 2)[0][1]; tmp = self.t / (name + '.mp4')
        vw = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*'mp4v'), 24, (base.shape[1], base.shape[0]))
        for i in range(124):
            f = base.astype(np.float32); k = i / 123; f = f * (1 + 0.25 * k); f[..., 2] += 22 * k; f[..., 0] -= 14 * k
            vw.write(np.clip(f, 0, 255).astype(np.uint8))
        vw.release()
        out = self.s.output_dir / f"{plan['prefix']}_00001-audio.mp4"
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(tmp), '-f', 'lavfi', '-i', 'anullsrc=r=32000:cl=stereo', '-shortest',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-map_metadata', '-1', '-metadata', 'prompt=' + json.dumps(api),
                        '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
        settle(out); self.s.sync(); self.s.analyze_pending()
    def test_drift_is_held_and_the_target_is_your_originals(self):
        import studio_color_v0933 as sc
        p = self.s.plan('Maya walks along the hallway', mode='next'); self.drifting_take(p, 'drift1')
        q = self.s.plan('Maya stops and looks around', mode='next'); deliver_take(self.s, q, 'TEST_take.mp4'); self.s.sync(); self.s.analyze_pending()
        tl = self.s.timeline(); self.assertEqual(len(tl), 2)
        self.s.render()
        seg = next(e for e in reversed(self.s.state()['events']) if e['kind'] == 'RENDERED')['payload']['segments']
        self.assertEqual(seg[0]['color']['target'], 'your photo of Hallway'); self.assertTrue(seg[0]['color']['steady'])
        graded = self.s.root / 'renders' / 'graded' / seg[0]['filename']
        self.assertTrue(graded.is_file()); self.assertNotEqual(seg[0]['sha256'], seg[0]['color']['from_sha256'], 'a graded copy')
        take = self.s.take_path(self.s._take(self.s.state(), tl[0]['shot'], tl[0]['take']))
        self.assertEqual(m.sha256(take), seg[0]['color']['from_sha256'], 'the take itself never changes')
        a, b = sc.video_stats(take), sc.video_stats(graded)
        rng = lambda v, lo, hi: max(x['L'] for x in v[lo:hi]) - min(x['L'] for x in v[lo:hi])
        self.assertGreater(rng(a, tl[0]['in'], tl[0]['out']), 12); self.assertLess(rng(b, tl[0]['in'], tl[0]['out']), 4)
        self.assertEqual(len(b), len(a), 'same frames (trims and J/L-cuts still line up)')
    def test_off_switches(self):
        p = self.s.plan('Maya walks along the hallway', mode='next'); self.drifting_take(p, 'drift2')
        q = self.s.plan('Maya stops', mode='next'); deliver_take(self.s, q, 'TEST_take.mp4'); self.s.sync(); self.s.analyze_pending()
        self.s.setting(match_color=False); self.s.render()
        seg = next(e for e in reversed(self.s.state()['events']) if e['kind'] == 'RENDERED')['payload']['segments']
        self.assertFalse(any('color' in x or 'grade' in x for x in seg))
        self.s.setting(match_color=True, match_originals=False); self.s.render()
        seg = next(e for e in reversed(self.s.state()['events']) if e['kind'] == 'RENDERED')['payload']['segments']
        self.assertTrue(seg[0]['color']['steady']); self.assertIsNone(seg[0]['color']['target'], 'steady only: no target')

class LongerDirections(Base):
    """V0.9.34: up to 3500 characters typed for one shot (was 2000) and 2800 kept in the prompt (was 1600, cut silently)."""
    def test_a_long_direction_is_kept_whole(self):
        self.s.setting(prompt_format='official')
        beat = 'Maya steps towards the window, rests one hand on the frame and looks out while Grandpa watches her from the door. '
        text = (beat * 22)[:2600].rsplit(' ', 1)[0] + ' At the very end Maya turns around and smiles.'
        self.assertGreater(len(text), 2000)
        p = self.s.plan(text, mode='next')
        if p.get('action') != 'PLANNED': self.skipTest(str(p.get('question') or p.get('action')))
        self.assertIn('At the very end Maya turns around and smiles', p['prompt'], 'the end of your direction is not cut off')
        self.assertLessEqual(len(p['prompt']), sv.MAX_PROMPT)
    def test_limits(self):
        import director_intent_v0739 as di
        self.assertEqual((di.TEXT_MAX, di.NOTE_MAX), (3500, 2800))
        p = self.s.plan('Maya waves. ' * 320, mode='next')        # ✂ V0.9.91: over 3500 is shortened and said, not refused
        self.assertLessEqual(len(p['prompt']), sv.MAX_PROMPT)
        self.assertTrue(any(a.startswith('✂ Your direction was more than one') for a in p['assumptions']), p['assumptions'])


class ActingAndSampling(Base):
    """V0.9.35 😮 Acting / 🎛 Sampling, from the H3 research: feelings played as visible beats, listeners react, a person's clip
    is a weak reference (it must not lock pose and pace), positive wording only, 25 steps and an optional res_multistep."""
    def desc(self, p): return p['prompt'].split('detailed_description:\n')[1].split('\n\noverall_soundscape')[0]
    def test_every_emotion_has_three_verb_first_steps(self):
        import studio_acting_v0935 as ac, director_intent_v0739 as di
        keys = [e[0] for e in di.EMOTIONS]
        self.assertEqual(sorted(set(keys) - set(ac.PERF)), [], 'every emotion the Director knows is acted')
        for k, v in ac.PERF.items():
            self.assertEqual(len(v), 3, k)
            for ph in v:
                for soft in ('subtle', 'slight', 'a hint of', 'faint', 'slow motion', 'never', ' no '): self.assertNotIn(soft, ph, (k, ph))
        self.assertEqual(ac.phrase('laugh', 'subtle'), ac.PERF['laugh'][0]); self.assertEqual(ac.phrase('laugh', 'strong'), ac.PERF['laugh'][2])
        self.assertIsNone(ac.phrase('zzz'))
    def test_expressive_by_default_and_understated_on_request(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('they sit together', mode='next', people=['Maya', 'Grandpa'], emotions={'Maya': ('surprise', 'strong')})
        self.assertIn('jaw drops, hands fly up', self.desc(p))
        with self.assertRaisesRegex(sv.StudioError, 'ACTING_EXPRESSIVE_OR_UNDERSTATED'): self.s.setting(acting='wild')
        r = self.s.ab_test(p['shot'], 'acting')
        self.assertEqual(r['a']['seed'], r['b']['seed']); self.assertIn('jaw drops', r['a']['prompt']); self.assertNotIn('jaw drops', r['b']['prompt'])
    def test_the_listener_reacts_to_the_speaker(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya and Grandpa sit together; Maya says "I got the job"', mode='next')
        d = self.desc(p); pr = p['prompt']
        m_ = re.search(r'<Subject (\d+)> is Maya', pr).group(1); g = re.search(r'<Subject (\d+)> is Grandpa', pr).group(1)
        self.assertIn(f'<Subject {g}> stays silent and reacts visibly while <Subject {m_}> talks', d)
        self.s.setting(acting='understated'); q = self.s.plan('Maya and Grandpa sit together; Maya says "I got the job"', mode='retake')
        self.assertIn(f'<Subject {g}> does not speak.', q['prompt'])
    def test_positive_wording_only(self):
        self.s.setting(prompt_format='official')
        for txt in ('Maya walks towards Grandpa', 'Maya walks towards Grandpa and says "Hi"'):
            pr = self.s.plan(txt, mode='next')['prompt']; d = pr.split('detailed_description:')[1]
            for w in ('slow motion', 'frozen', 'Nobody', 'beauty filter', 'waxy', 'CGI', 'no voices', 'Nothing is smoothed', 'no other people'):
                self.assertNotIn(w, d, (txt, w))
    def test_identity_lives_in_subject_definitions(self):
        self.s.setting(prompt_format='official')
        pr = self.s.plan('Maya walks towards Grandpa', mode='next')['prompt']
        self.assertEqual(pr.count('Every person appears unretouched'), 1)
        self.assertLess(pr.index('Every person appears unretouched'), pr.index('summary:'))
    def test_a_persons_clip_is_a_weak_reference(self):
        self.s.setting(prompt_format='official')
        p = self.s.plan('Maya waves at the camera', people=[self.ids['Maya']], mode='next')
        self.assertTrue(p.get('videos'))
        ret = p['prompt'].split('retention_analysis:\n')[1].split('\n\n')[0]
        self.assertIn('<Video 1>: weak_reference', ret); self.assertIn('fully_preserved', ret, 'the person is still fully preserved')
        self.assertIn('is for how they look and sound, while their movement in this shot is new', p['prompt'])
        self.s.setting(motion='natural'); q = self.s.plan('Maya waves at the camera', people=[self.ids['Maya']], mode='retake')
        self.assertNotIn('weak_reference', q['prompt'])
    def test_steps_and_sampler_reach_the_graph(self):
        p = self.s.plan('Maya waves', mode='next')
        self.assertEqual(p['sampling'], {'steps': 25, 'sampler': 'euler'})
        wf = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text())
        node = lambda t: next(n for n in wf['nodes'] if n['type'] == t)
        self.assertEqual(node('BasicScheduler')['widgets_values'][:2], ['beta', 25]); self.assertEqual(node('KSamplerSelect')['widgets_values'], ['euler'])
        self.s.setting(steps=30, sampler='res_multistep'); q = self.s.plan('Maya waves', mode='retake')
        wf = json.loads((self.s.root / 'plans' / q['workflow_file']).read_text())
        self.assertEqual(node('BasicScheduler')['widgets_values'][1], 30); self.assertEqual(node('KSamplerSelect')['widgets_values'], ['res_multistep'])
        with self.assertRaisesRegex(sv.StudioError, 'STEPS_12_TO_40'): self.s.setting(steps=100)
        with self.assertRaisesRegex(sv.StudioError, 'SAMPLER_EULER_OR_RES_MULTISTEP'): self.s.setting(sampler='dpmpp')
        self.s.setting(steps=25, sampler='euler')
        r = self.s.ab_test(q['shot'], 'steps')
        self.assertEqual(r['a']['prompt'], r['b']['prompt'], 'only the steps differ'); self.assertEqual((r['a']['sampling']['steps'], r['b']['sampling']['steps']), (25, 20))
        r = self.s.ab_test(q['shot'], 'sampler'); self.assertEqual((r['a']['sampling']['sampler'], r['b']['sampling']['sampler']), ('euler', 'res_multistep'))
    def test_an_old_plan_keeps_the_template_sampling(self):
        import studio_graph_v094 as gr
        g = gr.build_graph(['a.png'], 'x', 1, 'P')
        self.assertEqual(next(n for n in g['nodes'] if n['type'] == 'BasicScheduler')['widgets_values'], ['beta', 20, 1])
        with self.assertRaisesRegex(ValueError, 'UNKNOWN_SAMPLER'): gr.build_graph(['a.png'], 'x', 1, 'P', sampler='bad')
    def test_the_rewriter_asks_for_timed_beats(self):
        import studio_rewrite_v0913 as rw
        r = rw.build_request('Maya hears the news', mode='shot', cast=[{'name': 'Maya'}], seconds=5)
        for w in ('short beats IN PLAYBACK ORDER', 'GIVE BIG ACTIONS THEIR REAL TIME', 'something still changes about every second', 'about 2.5 words a second', 'Whoever listens reacts visibly'):
            self.assertIn(w, r['system'])
        self.assertNotIn('2-3 main actions', r['system'])

class IntenseEmotion(Base):
    """V0.9.35: intense feelings are caught from your words and played at full force, in the face, the voice and the sound."""
    def desc(self, p): return p['prompt'].split('detailed_description:\n')[1].split('\n\noverall_soundscape')[0]
    def test_intense_words_mean_the_strong_step(self):
        import director_intent_v0739 as di
        for t, want in (('Maya is furious at Grandpa', ('angry', 'strong')), ('Maya sobs on the couch', ('heartbroken', 'strong')),
                        ('Grandpa screams and runs', ('scared', 'strong')), ('Maya yells at Grandpa', ('angry', 'strong')),
                        ('Maya laughs hysterically', ('laugh', 'strong')), ('Maya is extremely happy', ('delighted', 'strong')),
                        ('Maya is a little sad', ('sad', 'subtle')), ('Maya smiles', ('smile', 'normal'))):
            r = di.interpret(t); self.assertEqual((r['emotion'], r['intensity']), want, t)
    def test_full_force_in_the_face_voice_and_sound(self):
        import studio_acting_v0935 as ac
        self.s.setting(prompt_format='official')
        p = self.s.plan('they stand together; Maya says "you lied to me"', mode='next', people=['Maya', 'Grandpa'], emotions={'Maya': ('angry', 'strong')})
        d = self.desc(p)
        self.assertIn(ac.PERF['angry'][2] + ', played at full intensity, raw and real, building through the shot.', d)
        self.assertIn('says shouting, the voice raw with anger: <d>', d)
        self.assertIn('raised voices', p['prompt'].split('overall_soundscape:')[1])
        q = self.s.plan('they stand together', mode='next', people=['Maya', 'Grandpa'], emotions={'Maya': ('heartbroken', 'strong')})
        self.assertIn('stays wordless', self.desc(q)); self.assertIn('sobbing', q['prompt'].split('overall_soundscape:')[1])
        self.s.setting(acting='understated')
        r = self.s.plan('they stand together; Maya says "you lied to me"', mode='next', people=['Maya', 'Grandpa'], emotions={'Maya': ('angry', 'strong')})
        self.assertNotIn('full intensity', r['prompt']); self.assertNotIn('shouting, the voice raw', r['prompt'])
    def test_the_rewriter_is_told(self):
        import studio_rewrite_v0913 as rw
        self.assertIn('played at FULL force', rw.build_request('Maya is furious', mode='shot', cast=[{'name': 'Maya'}])['system'])

class MakeAFilm(Base):
    """V0.9.36 🎬: a brief + a total length -> Qwen plans every shot and writes each prompt; shot lengths follow the prompts;
    every take of a film shot is checked for sense before the next one goes (up to 2 more takes)."""
    OUTLINE = {'title': 'The Letter', 'logline': 'Maya tells Grandpa she got in.', 'shots': [
        {'seconds': 5, 'framing': 'wide', 'people': ['Maya', 'Grandpa'], 'place': 'Hallway', 'beat': 'Maya rushes in waving an envelope while Grandpa looks up.', 'lines': []},
        {'seconds': 6, 'framing': 'close up', 'people': ['Maya'], 'place': 'hallway', 'beat': 'Maya stops in front of Grandpa, breathless and grinning.',
         'lines': [{'speaker': 'Maya', 'how': 'laughing', 'text': 'I got in, Grandpa!'}]},
        {'seconds': 4, 'framing': 'close_up', 'people': ['Grandpa', 'Bob'], 'place': '', 'beat': "Grandpa's jaw drops, then his eyes fill with tears.", 'lines': []}]}
    SHOT2 = ('Maya stops in front of Grandpa, breathless. At once she grins and says, laughing, "I got in, Grandpa!" A second later she '
             'bounces on her toes, both hands clutching the envelope. By the end she laughs out loud.')
    def film(self, replies=None):
        req = self.s.film_request('Maya tells Grandpa she got into college; he is speechless, then proud.', 20)
        res = {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'Qwen/Qwen3-VL-8B-Instruct',
               'shot_replies': replies if replies is not None else [
                   json.dumps({'direction': 'Maya rushes in from the left, waving an envelope over her head. At once Grandpa looks up from the bench and straightens. A second later Maya slows, grinning.'}),
                   json.dumps({'direction': self.SHOT2}),
                   json.dumps({'direction': "Grandpa's jaw drops. At once his eyes fill with tears and he presses a hand to his mouth. By the end he laughs, shaking his head."})]}
        return self.s.film_from_reply(req, res)
    def test_shot_count_and_the_outline_is_checked(self):
        import studio_film_v0936 as fm, director_intent_v0739 as di
        self.assertEqual(fm.shot_range(120), (12, 20)); self.assertEqual(fm.shot_range(30), (3, 5))   # V0.9.54 fewer, longer shots
        o = fm.check_outline(json.dumps(self.OUTLINE), names=['Maya', 'Grandpa'], places=['Hallway'], total=20, forbidden=di.FORBIDDEN_VISUAL_SIMPLE)
        self.assertEqual([s['framing'] for s in o['shots']], ['wide', 'close_up', 'close_up'])
        self.assertEqual(o['shots'][1]['place'], 'Hallway'); self.assertEqual(o['shots'][2]['people'], ['Grandpa'], 'someone not in the project is left out')
        self.assertIn('Bob', o['warnings'][0])
        bad = dict(self.OUTLINE, shots=[dict(self.OUTLINE['shots'][0], beat='Maya walks in, matching the last frame of the previous video exactly.')])
        with self.assertRaisesRegex(ValueError, 'FILM_REFUSED_CLEAN_CHAIN'):
            fm.check_outline(json.dumps(bad), names=['Maya'], places=[], total=20, forbidden=di.FORBIDDEN_VISUAL_SIMPLE)
        with self.assertRaisesRegex(ValueError, 'FILM_OUTLINE_HAS_NO_SHOTS'): fm.check_outline('{"shots": []}', names=['Maya'], places=[], total=20)
    def test_lengths_follow_the_prompts(self):
        import studio_film_v0936 as fm
        self.assertEqual(fm.estimate_seconds('Maya waves.'), 3.0)
        long_line = 'Maya says, "' + ' '.join(['word'] * 20) + '"'
        self.assertGreaterEqual(fm.estimate_seconds(long_line), 9.0, '20 words need ~8 s of speech')
        self.assertEqual(fm.estimate_seconds(self.SHOT2), 4.5)
        self.assertLessEqual(fm.estimate_seconds('. '.join(['Maya takes a step forward'] * 30)), 10.0)
    def test_the_request_looks_only_at_originals(self):
        import tempfile as tf
        with tf.TemporaryDirectory() as d:
            req = self.s.film_request('Maya tells Grandpa she got into college.', 120, pictures_dir=d)
            labels = [l for l, _ in req['outline']['images']]
        self.assertTrue(labels and all('ORIGINAL' in l for l in labels), labels)
        self.assertEqual(sorted(req['names']), ['Grandpa', 'Maya']); self.assertIn('12 to 20 shots', req['outline']['system'])
        self.assertIn('NEVER describe how anyone looks', req['outline']['system'])
        with self.assertRaisesRegex(sv.StudioError, 'FILM_LENGTH'): self.s.film_request('Maya tells Grandpa she got in.', 600)
        with self.assertRaisesRegex(sv.StudioError, 'FILM_WRITE_A_BRIEF'): self.s.film_request('hi', 60)
    def test_the_written_film_and_its_draft(self):
        f = self.film()
        self.assertEqual(f['title'], 'The Letter'); self.assertEqual(len(f['shots']), 3)
        self.assertEqual(f['shots'][1]['direction'], self.SHOT2); self.assertTrue(all(s['auto'] for s in f['shots']))
        self.assertEqual(f['total'], sum(s['seconds'] for s in f['shots'])); self.assertIn('short of 0:20', f['fit'])
        self.assertEqual(self.s.last_film()['id'], f['id'])
        g = self.film(replies=['not json'])
        self.assertIn('Maya rushes in waving an envelope', g['shots'][0]['direction'], 'the planned beat stands in')
        self.assertIn('not usable', g['shots'][0]['warnings'][0])
    def test_plan_the_film_in_order_with_its_lengths_and_places(self):
        f = self.film(); f['shots'][0]['seconds'] = 7; f['shots'][0]['auto'] = False
        r = self.s.plan_film(f)
        self.assertIsNone(r['stopped']); self.assertEqual(len(r['plans']), 3)
        st = self.s.state(); pl = [self.s.plan_record(st, p['shot'], p['take']) for p in r['plans']]
        self.assertEqual([p['film_shot'] for p in pl], [1, 2, 3]); self.assertTrue(all(p['film'] == f['id'] for p in pl))
        self.assertEqual(pl[0]['spec']['duration'], 7.0, 'your own length'); self.assertGreater(pl[0]['frames'], 124, 'generated long enough for 7 s')
        self.assertEqual(pl[1]['spec']['duration'], 4.5, 'estimated from the prompt')
        self.assertIn('<d>[English] I got in, Grandpa!</d>', pl[1]['prompt']) if st['settings'].get('prompt_format') == 'official' else self.assertIn('I got in, Grandpa!', pl[1]['prompt'])
        self.assertEqual(st['characters'][pl[1]['cast'][0]]['name'], 'Maya')
        loc = next(i for i, L in st['locations'].items() if L['name'] == 'Hallway'); self.assertEqual(pl[0]['location'], loc)
        self.assertIn('Just before this shot, in the film', pl[1]['continuity'])
        again = self.s.plan_film(r['film'])
        self.assertEqual(again['plans'], [], 'a film shot is never planned twice')
        self.assertEqual(len(r['shots']), 3)
    def test_it_stops_at_a_shot_that_needs_you(self):
        f = self.film(); f['shots'][1]['people'] = ['Zed']
        r = self.s.plan_film(f)
        self.assertEqual(r['stopped']['n'], 2); self.assertIn('UNKNOWN_PERSON', r['stopped']['why']); self.assertEqual(len(r['plans']), 1)
        r['film']['shots'][1]['people'] = ['Maya']
        r2 = self.s.plan_film(r['film'], start_at=2)
        self.assertIsNone(r2['stopped']); self.assertEqual([p['n'] for p in r2['plans']], [2, 3])
    def answers(self, j, sense='yes'):
        k = j.get('sense_from') if j.get('sense_from') is not None else len(j['points'])
        return json.dumps({'answers': [{'n': i + 1, 'seen': 'yes' if i < k else sense, 'at': j['times'][1], 'evidence': 'seen there'} for i in range(len(j['points']))]})
    def check_all(self, reply):
        import tempfile as tf
        with tf.TemporaryDirectory() as d:
            jobs = self.s.check_requests(self.s.pending_checks(), d)
            self.jobs = jobs
            return self.s.record_checks(jobs, {j['key']: reply(j) for j in jobs})
    def test_every_take_is_checked_for_sense_and_retried(self):
        from test_studio_v081 import fake_comfy
        from unittest import mock
        import studio_check_v0915 as ck
        fake = self.t / 'ck.json'; fake.write_text('{}')
        sent = []; op = fake_comfy(sent=sent)
        r = self.s.plan_film(carry(self.film())); shots = r['shots']
        self.s.start_chain(only=shots)
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        s1, s2 = shots[0], shots[1]
        with mock.patch.dict(os.environ, {'DIRECTOR_CHECK_FAKE': str(fake)}):
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check', 'not overnight, still checked before shot 2')
            self.check_all(lambda j: self.answers(j, sense='no'))
            j1 = next(j for j in self.jobs if j['key'] == f'{s1}:1')
            self.assertIn('are the only people in the video', ' '.join(j1['points'])); self.assertIn('It takes place in Hallway', j1['points'])
            t = self.s.state()['shots'][s1]['takes'][0]
            self.assertIs(ck.makes_sense(t['check']), False); self.assertEqual(ck.score(t['check']), 1.0, 'your actions were all seen')
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent'); self.assertEqual(len(sent), 2, 'one more take of shot 1')
            retry = self.s.state()['chain']['log'][-1]; self.assertEqual(retry['shot'], s1); self.assertIn('made sense in the film', retry['why'])
            deliver_take(self.s, P(s1, retry['take']), 'Shot02_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check')
            self.check_all(lambda j: self.answers(j, sense='yes'))
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent'); self.assertEqual(len(sent), 3, 'a take that makes sense: shot 2 goes')
            st = self.s.state(); best = self.s.rank_takes(st, s1)[0]
            self.assertEqual(best['take'], retry['take'], 'the next shot builds on the take that makes sense')
            deliver_take(self.s, P(s2, 1), 'Duo01_take.mp4', counter=3); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check')
            self.check_all(lambda j: self.answers(j, sense='yes'))
            j2 = next(j for j in self.jobs if j['key'] == f'{s2}:1')
            self.assertEqual(j2['request']['frames'][0][0], ck.BEFORE_LABEL, 'Qwen sees how the previous shot ends')
            self.assertIn('carries straight on from the PREVIOUS SHOT', ' '.join(j2['points']))
        self.assertFalse(any(t['status'] == 'ACCEPTED' for sh in self.s.state()['shots'].values() for t in sh['takes']), 'never approves')
    def test_a_shot_that_opens_on_your_picture_is_not_asked_to_carry_on(self):
        """V0.9.38 🎞: no "carries straight on from the PREVIOUS SHOT" point (it is a new start), so no needless retries."""
        from test_studio_v081 import fake_comfy
        from unittest import mock
        import studio_check_v0915 as ck
        fake = self.t / 'ck.json'; fake.write_text('{}')
        sent = []; op = fake_comfy(sent=sent)
        f = self.film(); f['shots'][1]['start_frame'] = next(x['id'] for x in self.s.start_frames() if x['owner'] == self.ids['Maya'])
        f['shots'][0]['direction'] = f['shots'][0]['direction'].replace('rushes in from the left', 'hurries forward')   # 🚪 V0.9.71: the test video can't show her come in
        r = self.s.plan_film(f); shots = r['shots']; self.s.start_chain(only=shots)
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        s1, s2 = shots[0], shots[1]
        with mock.patch.dict(os.environ, {'DIRECTOR_CHECK_FAKE': str(fake)}):
            self.s.chain_step('http://x', opener=op)
            deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.s.chain_step('http://x', opener=op); self.check_all(lambda j: self.answers(j, sense='yes'))
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            deliver_take(self.s, P(s2, 1), 'Duo01_take.mp4', counter=3); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check')
            self.check_all(lambda j: self.answers(j, sense='yes'))
            j2 = next(j for j in self.jobs if j['key'] == f'{s2}:1')
            self.assertNotEqual(j2['request']['frames'][0][0], ck.BEFORE_LABEL, 'no previous-shot picture: it opens on yours')
            self.assertNotIn('carries straight on', ' '.join(j2['points']))
            self.assertIn('are the only people in the video', ' '.join(j2['points']), 'still checked for who and where')
    def test_it_gives_up_after_two_more_takes_and_says_so(self):
        from test_studio_v081 import fake_comfy
        from unittest import mock
        fake = self.t / 'ck.json'; fake.write_text('{}')
        sent = []; op = fake_comfy(sent=sent)
        r = self.s.plan_film(self.film()); s1 = r['shots'][0]
        self.s.start_chain(only=r['shots'])
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        with mock.patch.dict(os.environ, {'DIRECTOR_CHECK_FAKE': str(fake)}):
            self.s.chain_step('http://x', opener=op); take = 1; counter = 1
            for k in range(3):
                deliver_take(self.s, P(s1, take), ('Duo01_take.mp4', 'Shot02_take.mp4', 'TEST_take.mp4')[k], counter=counter); counter += 1
                self.s.sync(); self.s.analyze_pending()
                self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check')
                self.check_all(lambda j: self.answers(j, sense='no'))
                self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
                take = self.s.state()['chain']['log'][-1].get('take', take)
            self.assertEqual(len(sent), 4, 'shot 1 three times (two more takes), then shot 2')
            self.assertTrue(any('stands in' in (x.get('why') or '') for x in self.s.state()['chain']['log']))
    def test_the_check_can_be_turned_off(self):
        self.s.setting(film_check=False)
        r = self.s.plan_film(self.film())
        self.assertFalse(self.s._is_film_shot(self.s.state(), r['shots'][0]))
    def test_qwen_32b_is_the_abliterated_one(self):
        import studio_qwenmodel_v0916 as qm
        self.assertEqual(qm.MODELS['32b'], 'huihui-ai/Huihui-Qwen3-VL-32B-Instruct-abliterated')
        self.assertEqual(qm.need_mib(qm.MODELS['32b']), qm.NEED_GPU_MIB['32b'])


class FilmKeepsWhatQwenWrote(Base):
    """V0.9.37 🎬: Qwen's real output is messier than the tests' — a cut-off outline keeps its complete shots, sloppy JSON and
    loose names are read, a stop part-way keeps the shots already written, ✍ rewrites chosen shots, ⏱ estimates the time."""
    OUTLINE = MakeAFilm.OUTLINE; SHOT2 = MakeAFilm.SHOT2
    film = MakeAFilm.film
    def test_a_cut_off_outline_keeps_its_complete_shots(self):
        import studio_film_v0936 as fm
        whole = json.dumps(self.OUTLINE); cut = '```json\n' + whole[:whole.index("Grandpa's jaw") + 5]
        o = fm.check_outline(cut, names=['Maya', 'Grandpa'], places=['Hallway'], total=20)
        self.assertEqual(len(o['shots']), 2); self.assertIn('cut off after 2 shots', o['warnings'][0])
        self.assertEqual(o['title'], 'The Letter')
        braces = dict(self.OUTLINE, shots=[dict(self.OUTLINE['shots'][1], lines=[{'speaker': 'Maya', 'how': '', 'text': 'Look {here} now'}])] + self.OUTLINE['shots'][2:])
        o2 = fm.check_outline(json.dumps(braces), names=['Maya', 'Grandpa'], places=['Hallway'], total=20)
        self.assertEqual(len(o2['shots']), 2, 'a brace inside a spoken line is not part of the JSON'); self.assertFalse(any('cut off' in w for w in o2['warnings']))
        with self.assertRaisesRegex(ValueError, 'FILM_OUTLINE_NOT_JSON'): fm.check_outline('I cannot plan this film.', names=['Maya'], places=[], total=20)
    def test_sloppy_json_and_loose_names_are_read(self):
        import studio_film_v0936 as fm
        reply = ('<think>plan it</think>{"title": "T", "logline": "L", "shots": [{"seconds": "6s", "framing": "Close-up", "people": "maya and Grandpa", '
                 '"place": "the hallway", "beat": "Maya hands Grandpa the envelope.", "lines": [{"speaker": "Maya.", "how": "softly", "text": "Open it"},],},]}')
        o = fm.check_outline(reply, names=['Maya', 'Grandpa'], places=['Hallway'], total=20)
        s = o['shots'][0]
        self.assertEqual((s['seconds_planned'], s['framing'], s['people'], s['place']), (6.0, 'close_up', ['Maya', 'Grandpa'], 'Hallway'))
        self.assertEqual(s['lines'][0]['speaker'], 'Maya'); self.assertEqual(o['warnings'], [])
        o = fm.check_outline(json.dumps({'shots': [{'beat': 'Maya and her mom wave goodbye.', 'people': ['Maya Lopez', "Maya's mom"]}]}),
                             names=['Maya', 'Grandpa'], places=[], total=20)
        self.assertEqual(o['shots'][0]['people'], ['Maya'], 'a full name matches; somebody new does not')
        self.assertIn("Maya's mom", o['warnings'][0])
    def test_a_stop_part_way_keeps_the_written_shots(self):
        req = self.s.film_request('Maya tells Grandpa she got into college; he is speechless, then proud.', 20)
        f = self.s.film_from_reply(req, {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'm', 'shot_replies': [json.dumps({'direction': self.SHOT2})],
                                         'stopped': 'ComfyUI got work (you pressed Generate), so Qwen stepped aside for H3'})
        self.assertIn('Qwen stopped after writing 1 of 3 shots', f['warnings'][0])
        self.assertEqual([bool(s.get('unwritten')) for s in f['shots']], [False, True, True])
        self.assertIn("didn't get to write this shot", f['shots'][2]['warnings'][0]); self.assertIn("jaw drops", f['shots'][2]['direction'])
    def test_run_returns_what_was_written_when_stopped(self):
        from unittest import mock
        import studio_film_v0936 as fm, stat
        fake = self.t / 'fakeqwen.sh'
        fake.write_text('#!/bin/sh\n' + sys.executable + ' -c "import json,sys,time; r=json.load(open(sys.argv[1])); '
                        "json.dump({'model_id':'m','outline_reply':'{}','shot_replies':['a']}, open(r['partial'],'w')); time.sleep(60)\" \"$3\"\n")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        calls = []
        def busy():
            calls.append(1); return len(calls) > 2
        with mock.patch.dict(os.environ, {'DIRECTOR_FILM_FAKE': ''}):
            os.environ.pop('DIRECTOR_FILM_FAKE', None)
            got = fm.run({'model_id': 'm', 'outline': {}}, qwen_python=str(fake), busy=busy, timeout=40)
        self.assertEqual(got['shot_replies'], ['a']); self.assertEqual(got['stopped_kind'], 'busy'); self.assertIn('stepped aside for H3', got['stopped'])
        nothing = self.t / 'nothing.sh'; nothing.write_text('#!/bin/sh\nsleep 60\n'); nothing.chmod(0o755)
        calls.clear()
        with self.assertRaisesRegex(RuntimeError, 'QWEN_FILM_STOPPED_COMFYUI_GOT_WORK'):
            fm.run({'model_id': 'm', 'outline': {}}, qwen_python=str(nothing), busy=busy, timeout=40)
    def test_qwen_rewrites_chosen_shots(self):
        f = self.film(replies=[json.dumps({'direction': 'Maya rushes in from the left, waving an envelope. At once Grandpa looks up.'})])
        self.assertEqual([bool(s.get('unwritten')) for s in f['shots']], [False, True, True])
        f['shots'][2]['direction'] = 'Grandpa stands up slowly, then hugs Maya tight.'; f['shots'][2]['edited'] = True
        req = self.s.film_rewrite_request(f, [2, 3])
        self.assertEqual(req['numbers'], [2, 3]); self.assertEqual(len(req['shots_only']), 2)
        self.assertIn('Grandpa stands up slowly', req['shots_only'][1]['user'], 'your edit is what Qwen writes out')
        self.assertIn('shot 3 of 3', req['shots_only'][1]['user'])
        new3 = 'Grandpa stands up slowly from the bench. At once he pulls Maya into a tight hug. By the end he laughs, shaking his head.'
        g = self.s.film_rewrite_apply(f, req, {'shot_replies': [json.dumps({'direction': self.SHOT2}), json.dumps({'direction': new3})]})
        self.assertEqual(g['shots'][1]['direction'], self.SHOT2); self.assertEqual(g['shots'][2]['direction'], new3)
        self.assertFalse(any(s.get('unwritten') for s in g['shots'])); self.assertEqual(g['total'], sum(s['seconds'] for s in g['shots']))
        self.assertEqual(f['shots'][1].get('unwritten'), True, "the page's film is not changed in place")
        h = self.s.film_rewrite_apply(g, {**req, 'numbers': [2]}, {'shot_replies': ['not json']})
        self.assertEqual(h['shots'][1]['direction'], self.SHOT2); self.assertIn('not usable', h['shots'][1]['warnings'][0])
        r = self.s.plan_film(h, count=1)
        with self.assertRaisesRegex(sv.StudioError, 'FILM_SHOT_ALREADY_PLANNED'): self.s.film_rewrite_request(r['film'], [1])
        with self.assertRaisesRegex(sv.StudioError, 'FILM_PICK_A_SHOT'): self.s.film_rewrite_request(r['film'], [9])
        bad = dict(h, id='../../evil'); self.s.film_rewrite_apply(bad, {**req, 'numbers': [2]}, {'shot_replies': []})
        self.assertFalse((self.s.root.parent / 'evil.json').exists()); self.assertTrue(all(re.fullmatch(r'[0-9a-f]+\.json|last\.json', x.name) for x in (self.s.root / 'films').iterdir()))
    def test_the_generation_time_estimate(self):
        from test_studio_v081 import fake_comfy, Resp
        f = self.film()
        e = self.s.film_estimate(f, opener=lambda *a, **k: (_ for _ in ()).throw(OSError('no comfy')))
        self.assertIsNone(e['seconds_per_take'], 'no take timed yet: no number'); self.assertEqual(e['shots'], 3)
        p = self.s.plan('Maya walks towards the camera, then Maya waves', people=['Maya'])
        base = fake_comfy()
        hist = []
        def op(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if '/history/' in url:
                hist.append(url)
                return Resp(json.dumps({'p1': {'status': {'completed': True, 'messages': [['execution_start', {'timestamp': 1_000_000}],
                                                                                       ['execution_success', {'timestamp': 1_000_000 + 600_000}]]}}}).encode())
            return base(req, timeout)
        self.s.generate(p['shot'], p['take'], url='http://x', opener=op)
        e = self.s.film_estimate(f, opener=op); self.assertIsNone(e['seconds_per_take'], 'not back yet: not counted')
        deliver_take(self.s, p, 'Shot02_take.mp4'); self.s.sync(analyze=False)
        e = self.s.film_estimate(f, opener=op)
        self.assertEqual(e['samples'], 1)
        per = 600.0 / (p['frames'] * sv.DEFAULT_STEPS)
        self.assertAlmostEqual(e['seconds_per_take'], round(sum(per * fr * sv.DEFAULT_STEPS for fr in e['frames'])), delta=1)
        self.s.film_estimate(f, opener=op); self.assertEqual(len(hist), 1, 'read once, then kept in timing.json')


class StartPositions(Base):
    OUTLINE = MakeAFilm.OUTLINE; SHOT2 = MakeAFilm.SHOT2
    """V0.9.37 📍: a shot's starting positions come from how the shot RIGHT BEFORE it ends in the movie. While that shot isn't
    back, nothing older stands in: Qwen is told they aren't known (and sees no older shot's ending), and the Director fills
    them in just before the shot is sent."""
    def test_never_from_a_shot_two_back(self):
        from test_studio_v081 import fake_comfy
        import tempfile as tf
        op = fake_comfy()
        a = self.s.plan('Maya walks towards the camera, then Maya waves', people=['Maya'])
        deliver_take(self.s, a, 'Shot02_take.mp4'); self.s.sync(); self.s.analyze_pending()
        b = self.s.plan('Maya turns and walks away', people=['Maya'])
        self.s.generate(b['shot'], b['take'], url='http://x', opener=op)                  # sent, not back
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya sits down', people=['Maya'], pictures_dir=d)
        self.assertIn(f"shot {b['shot']}) is not back from generating yet", req['user'])
        self.assertIn('never say where', req['system']); self.assertNotIn('Say where they are', req['system'])
        self.assertFalse(any('END OF THE PREVIOUS SHOT' in l for l, _ in req['images']), "shot A's ending is not shown for shot C")
        c = self.s.plan('Maya sits down', people=['Maya'], mode='next')
        self.assertEqual(c['shot'], b['shot'] + 1)
        self.assertEqual(self.s.plan_record(self.s.state(), c['shot'], c['take'])['continuity_from'], {'pending': b['shot']})
        deliver_take(self.s, b, 'Shot02_take.mp4', counter=2); self.s.sync(); self.s.analyze_pending()
        st = self.s.state()
        self.assertEqual(self.s.positions_from(st, c['shot'])['shot'], b['shot'])
        with tf.TemporaryDirectory() as d:
            req, _ = self.s.rewrite_request('Maya sits down', people=['Maya'], pictures_dir=d, for_shot=c['shot'])
        self.assertTrue(any('END OF THE PREVIOUS SHOT' in l for l, _ in req['images']), "now shot B's real ending is shown")
        self.assertNotIn('is not back from generating', req['user']); self.assertIn('Say where they are', req['system'])
        self.s.refresh_continuity(c['shot'], c['take'])
        cf = self.s.plan_record(self.s.state(), c['shot'], c['take'])['continuity_from']
        self.assertEqual((cf['shot'], cf['take']), (b['shot'], b['take']), 'filled in from the shot right before, once it is back')
        more = self.s.more_takes(b['shot'], b['take'], 2)
        self.s.generate(b['shot'], more[0], url='http://x', opener=op)
        pf = self.s.positions_from(self.s.state(), c['shot'])
        self.assertEqual((pf['pending'], pf['newer_take']), (b['shot'], more[0]), 'a newer take of the shot before is still coming')
    def test_film_shots_after_the_first_never_state_where_people_start(self):
        import studio_film_v0936 as fm
        o = fm.check_outline(json.dumps(MakeAFilm.OUTLINE), names=['Maya', 'Grandpa'], places=['Hallway'], total=20); carry(o)
        rs = fm.shot_requests(o, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}])
        self.assertIn('Say where they are', rs[0]['system']); self.assertIn('never say where', rs[1]['system'])
        self.assertIn('NOT known', rs[2]['user'])
    def test_film_context_is_the_story_beat_not_the_meant_ending(self):
        f = carry(MakeAFilm.film(self))
        r = self.s.plan_film(f, count=2)
        p2 = self.s.plan_record(self.s.state(), r['plans'][1]['shot'], r['plans'][1]['take'])
        self.assertIn('Maya rushes in waving an envelope while Grandpa looks up', p2['scene_context'])
        self.assertNotIn('A second later Maya slows', p2['scene_context'], "the written-out direction's ending is only what was meant")
        self.assertIn('measured where the movie cuts', p2['scene_context'])


class FilmContinuity(Base):
    """V0.9.37 🔗: when the film is generated in order, each shot (after 🔍 passed the one before) is rewritten by Qwen from
    how the shot before REALLY ends (its last frame for positions only, what 🔍 saw done/missed) and its 📷 action photo;
    the run sends that new take. Same people, place, length, seed; nothing is kept or rejected."""
    OUTLINE = MakeAFilm.OUTLINE; SHOT2 = MakeAFilm.SHOT2
    film = MakeAFilm.film
    answers = MakeAFilm.answers; check_all = MakeAFilm.check_all
    NEW2 = ('Maya stops right in front of Grandpa, still on the left of the frame, breathless. At once she grins and says, laughing, '
            '"I got in, Grandpa!" By the end she bounces on her toes.')
    def test_each_shot_carries_on_from_the_real_end_of_the_one_before(self):
        from test_studio_v081 import fake_comfy
        from unittest import mock
        import tempfile as tf
        ck_fake = self.t / 'ck.json'; ck_fake.write_text('{}')
        rw_fake = self.t / 'rw.txt'; rw_fake.write_text(json.dumps({'direction': self.NEW2}))
        sent = []; op = fake_comfy(sent=sent)
        f = carry(self.film()); f['shots'][0]['direction'] = f['shots'][0]['direction'].replace('rushes in from the left', 'hurries forward')   # 🚪 V0.9.71
        r = self.s.plan_film(f); s1, s2 = r['shots'][0], r['shots'][1]
        self.s.start_chain(only=r['shots'])
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        with mock.patch.dict(os.environ, {'DIRECTOR_CHECK_FAKE': str(ck_fake), 'DIRECTOR_REWRITE_FAKE': str(rw_fake)}):
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent', 'shot 1: nothing before it, no 📷: goes as planned')
            deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check')
            self.check_all(lambda j: self.answers(j, sense='yes'))
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_continuity')
            job = self.s.continuity_job()
            self.assertEqual((job['shot'], job['take'], job['prev']), (s2, 1, [s1, 1]))
            with tf.TemporaryDirectory() as d:
                req, _ = self.s.rewrite_request(job['text'], people=job['people'], for_shot=s2, pictures_dir=d)
            prev_pic = [l for l, _ in req['images'] if 'END OF THE PREVIOUS SHOT' in l]
            self.assertTrue(prev_pic and 'never describe how anyone looks' in prev_pic[0], 'the real end of shot 1, for positions only')
            self.assertIn('carry', req, "what 🔍 saw in shot 1 is carried"); self.assertEqual(req['carry']['shot'], s1)
            res = self.s.rewrite(job['text'], people=job['people'], mode='shot', for_shot=s2)
            q = self.s.apply_continuity(job, res)
            self.assertEqual(q['shot'], s2); self.assertEqual(q['take'], 2)
            p1, p2 = P(s2, 1), P(s2, 2)
            self.assertEqual(p2['seed'], p1['seed']); self.assertEqual(p2['spec'].get('duration'), p1['spec'].get('duration'))
            self.assertEqual(p2['continued_from'], [s1, 1]); self.assertEqual(p2['film'], p1['film'])
            self.assertIn('Maya stops right in front of Grandpa', p2['text'])
            st = self.s.state(); self.assertIn([s2, 2], st['chain']['shots']); self.assertIn('Qwen rewrote this shot', st['chain']['log'][-1]['why'])
            self.assertIsNone(self.s.apply_continuity(job, res), 'never twice')
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            self.assertIn('Maya stops right in front of Grandpa', json.dumps(sent[-1]), 'H3 gets the rewritten shot')
        self.assertFalse(any(t['status'] == 'ACCEPTED' for sh in self.s.state()['shots'].values() for t in sh['takes']), 'never approves')
    def test_an_action_photo_and_the_setting(self):
        from test_studio_v081 import fake_comfy
        from unittest import mock
        rw_fake = self.t / 'rw.txt'; rw_fake.write_text(json.dumps({'direction': 'Maya rushes in waving an envelope over her head. At once Grandpa looks up.'}))
        aid = self.s.add_action_photo(ROOT / 'originals' / 'hallway_original_presenter_face.png', attest=True)
        f = self.film(); f['shots'][0]['action_photo'] = aid
        r = self.s.plan_film(f); s1 = r['shots'][0]
        self.assertEqual(self.s.plan_record(self.s.state(), s1, 1)['film_action_photo'], aid)
        self.s.start_chain(only=r['shots']); op = fake_comfy()
        with mock.patch.dict(os.environ, {'DIRECTOR_REWRITE_FAKE': str(rw_fake)}):
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_continuity', 'shot 1 with a 📷 gets the pass too')
            job = self.s.continuity_job(); self.assertEqual((job['action_photo'], job['prev']), (aid, None))
            self.s.continuity_failed(job, 'Qwen was not usable')
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent', 'a failed pass: it goes as planned')
            self.assertIn("couldn't rewrite", self.s.state()['chain']['log'][-1]['why'])
        self.s.stop_chain(); self.s.setting(film_continuity=False)
        self.assertIsNone(self.s._film_continuity_need(self.s.state(), r['shots'][1], 1), 'switched off')


@unittest.skipUnless(idn.available(), 'identity models not shipped')
class SidesAtTheCut(Base):
    """V0.9.37 📍: who is on the left/right when the previous shot ENDS is recognised in its last frames. Before, it was each
    person's average position over the whole take: people who swap sides late in a take came out on the wrong sides."""
    def test_a_late_swap_is_where_the_next_shot_starts(self):
        p = self.s.plan('Maya and Grandpa talk')
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text()); api = cg.to_api_prompt(g)
        out = self.s.output_dir / f"{p['prefix']}_00001-audio.mp4"
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / 'Duo01_take.mp4'), '-map_metadata', '-1', '-vf', "hflip=enable='gte(t,3.2)'",
                        '-c:v', 'libx264', '-crf', '18', '-c:a', 'copy', '-metadata', 'prompt=' + json.dumps(api), '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
        settle(out); self.s.sync()
        st = self.s.state(); t = st['shots'][p['shot']]['takes'][0]
        self.assertEqual(t['analysis']['identity']['left_to_right'], [self.ids['Maya'], self.ids['Grandpa']], 'on average Maya is on the left')
        clip = next(c for c in self.s.timeline(st) if c['shot'] == p['shot'])
        if clip['out'] <= 3.3 * 24: self.skipTest('the movie cuts this take before the swap')
        cut = self.s.story(st, before=p['shot'] + 1)[-1]['at_cut']
        self.assertEqual(cut['left_to_right'], ['Grandpa', 'Maya'], 'where they really are at the cut')
        self.assertEqual(cut.get('sides'), 'RECOGNISED_AT_THE_CUT')
        cast = [self.ids['Maya'], self.ids['Grandpa']]
        self.assertIn('Grandpa on the left and Maya on the right', self.s.continuity_text(st, p['shot'] + 1, cast))
        q = self.s.plan('Maya and Grandpa keep talking', mode='next'); deliver_take(self.s, q, 'Duo01_take.mp4'); self.s.sync()
        chk = self.s.state()['shots'][q['shot']]['takes'][0]['analysis']['checks']
        self.assertTrue(any(c.startswith('SCREEN_SIDES') for c in chk), 'starting the other way round from the real ending is flagged')
    def test_a_film_take_that_starts_swapped_gets_another_take(self):
        from test_studio_v081 import fake_comfy
        from unittest import mock
        o = json.loads(json.dumps(MakeAFilm.OUTLINE))
        for sh in o['shots'][:2]: sh['people'] = ['Maya', 'Grandpa']; sh['lines'] = []
        req = self.s.film_request('Maya tells Grandpa she got into college; he is speechless, then proud.', 20)
        f = self.s.film_from_reply(req, {'outline_reply': json.dumps(o), 'model_id': 'm', 'shot_replies': [
            json.dumps({'direction': 'Maya rushes in waving an envelope. At once Grandpa looks up from the bench and straightens.'}),
            json.dumps({'direction': 'Maya and Grandpa stand face to face. At once Grandpa grins and pulls Maya into a hug.'})]})
        r = self.s.plan_film(carry(f)); s1, s2 = r['shots'][0], r['shots'][1]
        self.s.start_chain(only=r['shots']); sent = []; op = fake_comfy(sent=sent)
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        with mock.patch.object(type(self.s), 'qwen_ready', lambda self_: {'ready': False}):
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent', 'no Qwen here; same sides: shot 2 goes')
            st = self.s.state(); cut = self.s.story(st, before=s2)[-1].get('at_cut') or {}
            if len(cut.get('left_to_right') or []) != 2: self.skipTest('the identity models could not tell the sides at the cut here')
            t2 = max(x['take'] for x in self.s.state()['shots'][s2]['plans'])   # the take sent (🔗 may be a built-frame take 2)
            q = P(s2, t2)
            g = json.loads((self.s.root / 'plans' / q['workflow_file']).read_text()); api = cg.to_api_prompt(g)
            out = self.s.output_dir / f"{q['prefix']}_00001-audio.mp4"
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / 'Duo01_take.mp4'), '-map_metadata', '-1', '-vf', 'hflip', '-c:v', 'libx264',
                            '-crf', '18', '-c:a', 'copy', '-metadata', 'prompt=' + json.dumps(api), '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
            settle(out); self.s.sync(); self.s.analyze_pending()
            chk = self.s.state()['shots'][s2]['takes'][0]['analysis']['checks']
            if not any(c.startswith('SCREEN_SIDES') for c in chk): self.skipTest('the start of the flipped take could not be told here')
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            log = self.s.state()['chain']['log'][-1]
            self.assertEqual(log['shot'], s2); self.assertIn('swapped sides', log['why'])
            rt = self.s.plan_record(self.s.state(), s2, log['take'])
            self.assertIn('everyone starts exactly where the shot before ends, on the same sides of the frame', rt['text'], 'the retry aims at it')
            self.assertEqual(rt['retry_of'], t2); self.assertEqual(rt['film'], q['film'])
            j = [x for x in self.s.join_report() if x['to'][0] == s2]
            self.assertEqual(j[0]['state'], 'swapped'); self.assertEqual(j[0]['end'], cut['left_to_right'])
        self.assertFalse(any(t['status'] == 'ACCEPTED' for sh in self.s.state()['shots'].values() for t in sh['takes']), 'never approves')


class AimedRetry(Base):
    """V0.9.37: a 🎬 retry names what was missed (your direction's own points, who is in it, where) instead of only a new seed."""
    def test_the_retry_names_what_was_missed(self):
        from test_studio_v081 import fake_comfy
        from unittest import mock
        fake = self.t / 'ck.json'; fake.write_text('{}')
        sent = []; op = fake_comfy(sent=sent)
        r = self.s.plan_film(MakeAFilm.film(self)); s1 = r['shots'][0]
        self.s.start_chain(only=r['shots'])
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        with mock.patch.dict(os.environ, {'DIRECTOR_CHECK_FAKE': str(fake)}):
            self.s.chain_step('http://x', opener=op)
            deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'waiting_for_check')
            MakeAFilm.check_all(self, lambda j: json.dumps({'answers': [{'n': i + 1, 'seen': 'no' if i == 0 or i >= (j.get('sense_from') or 99) else 'yes', 'at': j['times'][1], 'evidence': 'seen there'}
                                                                         for i in range(len(j['points']))]}))
            first_point = self.jobs[0]['points'][0].rstrip('.')
            self.assertEqual(self.s.chain_step('http://x', opener=op), 'sent')
            log = self.s.state()['chain']['log'][-1]; rt = P(s1, log['take'])
        self.assertIn('Most important in this shot: ' + first_point, rt['text'])
        self.assertIn('only Maya and Grandpa are in the shot', rt['text']); self.assertIn('it all happens in Hallway', rt['text'])
        self.assertIn('aimed at it', log['why']); self.assertEqual(rt['spec'].get('duration'), P(s1, 1)['spec'].get('duration'))
        self.assertNotEqual(rt['seed'], P(s1, 1)['seed'], 'a new seed as well')
        self.assertEqual(rt['text'].count('Most important in this shot'), 1)
    AnswersFor = None
    OUTLINE = MakeAFilm.OUTLINE; SHOT2 = MakeAFilm.SHOT2


class FilmOpensOnAPicture(Base):
    """V0.9.38 🎞: a film (or any shot of it) opens exactly on one of YOUR original stills. Qwen sees that picture while it
    writes the shot; the shot's starting positions come from the picture, not from where the shot before ends."""
    OUTLINE = MakeAFilm.OUTLINE; SHOT2 = MakeAFilm.SHOT2
    def sf(self, who='Maya'):
        return next(x['id'] for x in self.s.start_frames() if x['owner'] == self.ids[who])
    def test_the_film_request_shows_qwen_the_opening_picture(self):
        import tempfile as tf, studio_film_v0936 as fm
        sf = self.sf()
        with tf.TemporaryDirectory() as d:
            req = self.s.film_request('Maya tells Grandpa she got into college.', 30, pictures_dir=d, opens_on=sf)
            labels = [l for l, _ in req['outline']['images']]
            self.assertEqual(labels[0], fm.OPENING_LABEL, 'the opening picture is shown first, so it is never the one left out')
            self.assertTrue(Path(req['outline']['images'][0][1]).is_file())
            self.assertTrue(req['opening_picture'][0].startswith('START PICTURE') and Path(req['opening_picture'][1]).is_file())
        self.assertIn(fm.OPENING_NOTE, req['outline']['user']); self.assertEqual(req['opens_on'], sf)
        plain = self.s.film_request('Maya tells Grandpa she got into college.', 30)
        self.assertNotIn(fm.OPENING_NOTE, plain['outline']['user']); self.assertIsNone(plain['opens_on'])
        with self.assertRaisesRegex(sv.StudioError, 'START_FRAME_MUST_BE_ONE_OF_YOUR_ORIGINAL_STILLS'):
            self.s.film_request('Maya tells Grandpa she got into college.', 30, opens_on='not-a-still')
        f = self.s.film_from_reply(req, {'outline_reply': json.dumps(self.OUTLINE), 'model_id': 'Qwen/Qwen3-VL-8B-Instruct',
                                         'shot_replies': [json.dumps({'direction': 'Maya waves an envelope. At once Grandpa looks up.'})] * 3})
        self.assertEqual(f['shots'][0]['start_frame'], sf); self.assertIsNone(f['shots'][1]['start_frame'])
    def test_a_shot_that_opens_on_a_picture_knows_where_people_start(self):
        import studio_film_v0936 as fm
        o = fm.check_outline(json.dumps(self.OUTLINE), names=['Maya', 'Grandpa'], places=['Hallway'], total=20); carry(o)
        rs = fm.shot_requests(o, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}], opens_on={1: ['START PICTURE (an ORIGINAL photo)', '/x/p.jpg']})
        self.assertIn('Say where they are', rs[1]['system'], 'positions come from the picture'); self.assertIn('START PICTURE', rs[1]['user'])
        self.assertEqual(rs[1]['images'], [['START PICTURE (an ORIGINAL photo)', '/x/p.jpg']]); self.assertNotIn('NOT known', rs[1]['user'])
        self.assertIn('never say where', rs[2]['system'], 'the shot after it still waits for how it really ends')
        self.assertEqual(rs[0]['images'], [])
    def test_planned_shot_opens_on_the_picture_with_no_carry_over(self):
        from test_studio_v081 import fake_comfy
        sf = self.sf()
        f = MakeAFilm.film(self); f['shots'][1]['start_frame'] = sf
        r = self.s.plan_film(f, count=2)
        self.assertIsNone(r['stopped']); self.assertEqual(r['film']['shots'][1]['start_frame'], sf)
        P = lambda n, t: self.s.plan_record(self.s.state(), n, t)
        s1, s2 = r['plans'][0]['shot'], r['plans'][1]['shot']
        p2 = P(s2, 1)
        self.assertEqual(p2['start_frame'], sf); self.assertIn('opens_on', p2['continuity_from'])
        self.assertIn("opens on the director's picture", p2['scene_context'])
        self.assertIsNone(self.s._film_continuity_need(self.s.state(), s2, 1), 'no 🔗 pass: nothing to carry on from')
        deliver_take(self.s, P(s1, 1), 'Duo01_take.mp4'); self.s.sync(); self.s.analyze_pending()
        self.s.refresh_continuity(s2, 1)
        p2 = P(s2, 1)
        self.assertIn('opens_on', p2['continuity_from']); self.assertNotIn('previous shot cuts away', p2['continuity'])
        bad = MakeAFilm.film(self); bad['shots'][0]['start_frame'] = 'not-a-still'
        r2 = self.s.plan_film(bad)
        self.assertIn('START_FRAME_MUST_BE_ONE_OF_YOUR_ORIGINAL_STILLS', r2['stopped']['why']); self.assertEqual(r2['plans'], [])
    def test_the_place_you_pick_is_the_background(self):
        st = self.s.state(); hall = next(L['id'] for L in st['locations'].values() if L['name'] == 'Hallway')
        f = MakeAFilm.film(self); f['shots'][2]['place'] = 'Hallway'          # Qwen left it empty; you picked the hallway
        r = self.s.plan_film(f)
        self.assertEqual(r['film']['shots'][2]['place'], 'Hallway')
        p = self.s.plan_record(self.s.state(), r['plans'][2]['shot'], 1)
        self.assertEqual(p.get('location'), hall)
        f2 = MakeAFilm.film(self); f2['shots'][0]['place'] = 'Nowhere'
        self.assertIn('UNKNOWN_PLACE', self.s.plan_film(f2)['stopped']['why'])

class StartPictureFileGone(Base):
    """V0.9.38: a start picture whose file left ComfyUI/input: a plain stop, never an empty picture path for Qwen."""
    OUTLINE = MakeAFilm.OUTLINE; SHOT2 = MakeAFilm.SHOT2; sf = FilmOpensOnAPicture.sf
    def test_no_empty_picture_path_and_a_plain_stop(self):
        import tempfile as tf, studio_film_v0936 as fm
        o = fm.check_outline(json.dumps(self.OUTLINE), names=['Maya', 'Grandpa'], places=['Hallway'], total=20)
        rs = fm.shot_requests(o, cast=[{'name': 'Maya'}, {'name': 'Grandpa'}], opens_on={1: ['START PICTURE', '']})
        self.assertEqual(rs[1]['images'], []); self.assertIn('START PICTURE', rs[1]['user'])
        sf = self.sf(); st = self.s.state(); (self.s.input_dir / st['refs'][sf]['input_name']).unlink()
        with tf.TemporaryDirectory() as d:
            with self.assertRaisesRegex(sv.StudioError, 'START_PICTURE_FILE_MISSING'):
                self.s.film_request('Maya tells Grandpa she got into college.', 30, pictures_dir=d, opens_on=sf)
            f = MakeAFilm.film(self); f['shots'][1]['start_frame'] = sf
            with self.assertRaisesRegex(sv.StudioError, 'START_PICTURE_FILE_MISSING: the picture shot 2'):
                self.s.film_rewrite_request(f, [2], pictures_dir=d)
        self.assertEqual(self.s.film_rewrite_request(f, [2])['numbers'], [2], 'the quick check before the job still passes')

class QwenCrashReports(Base):
    """V0.9.38: a Qwen worker that dies says how (crash, kill, Python error), and its whole output is kept."""
    def test_how_it_ended(self):
        import studio_qwenmodel_v0916 as qm
        out = 'Loading checkpoint shards: 100%\nThe following generation flags are not valid and may be ignored\n'
        w = qm.why_failed(-11, out, 'film')
        self.assertIn('crashed inside PyTorch/CUDA', w); self.assertNotIn('Loading checkpoint', w.split(' · ')[0])
        f = qm.log_dir() / 'film_last.txt'; self.assertTrue(f.is_file()); self.assertTrue(f.read_text().startswith('exit -11'))
        self.assertIn(str(f), w)
        self.assertIn('killed by the system', qm.why_failed(-9, out, 'check'))
        e = qm.why_failed(1, out + 'Traceback (most recent call last):\n  File "x"\ntorch.OutOfMemoryError: CUDA out of memory\n', 'rewrite')
        self.assertIn('exit 1', e); self.assertIn('torch.OutOfMemoryError: CUDA out of memory', e)
    def test_qwen_never_gets_comfyuis_preload(self):
        import studio_rewrite_v0913 as rw, studio_check_v0915 as ck, studio_film_v0936 as fm, inspect
        for mod in (rw, ck, fm):
            self.assertIn("env.pop('LD_PRELOAD', None)", inspect.getsource(mod.run), mod.__name__)

class ChainKeepWhileRunning(Base):
    """V0.9.38: ticking or unticking "Wait for my ✓ Keep" changes the run that is going now (no restart)."""
    def test_toggle(self):
        a = self.s.plan('Maya waves', people=['Maya']); b = self.s.plan('Maya sits down', people=['Maya'], mode='next')
        self.assertIsNone(self.s.set_chain_review(True), 'no run: nothing to change')
        self.s.start_chain(review=True)
        self.assertTrue(self.s.state()['chain']['review'])
        self.assertFalse(self.s.set_chain_review(False)); self.assertFalse(self.s.state()['chain']['review'])
        self.assertTrue(self.s.set_chain_review(True)); self.assertTrue(self.s.state()['chain']['review'])
        n = len(self.s.state()['events']); self.s.set_chain_review(True)
        self.assertEqual(len(self.s.state()['events']), n, 'no change, no event')
        self.s.stop_chain(); self.s.start_chain(overnight=True)
        self.assertFalse(self.s.set_chain_review(True), 'an overnight run never waits for you')

class FilmShotIsAlwaysAShot(Base):
    """V0.9.38: a film shot's words are never read as an editing command ("Loosen the cut by a few frames")."""
    OUTLINE = MakeAFilm.OUTLINE; SHOT2 = MakeAFilm.SHOT2
    def test_edit_words_in_a_film_shot(self):
        f = MakeAFilm.film(self)
        f['shots'][0]['direction'] = 'Maya waits by the door; let it breathe before the cut, then she smiles at Grandpa.'
        f['shots'][0]['auto'] = True
        r = self.s.plan_film(f, count=1)
        self.assertIsNone(r['stopped'], r['stopped']); self.assertEqual(r['plans'][0]['action'], 'PLANNED')
        self.assertNotIn('Loosen', r['plans'][0]['understood_as'] or '')
        p = self.s.plan('Maya waits by the door; let it breathe before the cut, then she smiles.', people=['Maya'])
        self.assertEqual(p['action'], 'PLANNED', 'V0.9.108: a direction that mentions the cut is a shot, not an editing note')
