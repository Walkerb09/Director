import copy
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
import director_project_v0735 as m
import director_idle_dispatcher_v075 as disp

class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.saved=self.root/'saved'
        (self.saved/'jobs').mkdir(parents=True)
        (self.saved/'results').mkdir()
        self.videos=self.root/'media';self.videos.mkdir()
        self.orig=HERE/'originals'
        self.case=json.loads((HERE/'autoedit_case.json').read_text())
        self.project=self.root/'project'
        self.jobs=[]
        for index,side in enumerate(('outgoing','incoming'),1):
            src=HERE/'media'/self.case[side]['filename']
            dest=self.videos/src.name
            shutil.copyfile(src,dest)
            jobid=f'{index:024x}'
            rec={'version':'director-saved-shot-capture-0.6.6','phase':'PENDING_SHADOW_OBSERVATION',
                 'job_id':jobid,'source_video_path':str(dest),'source_sha256':m.digest(dest),
                 'source_class':'H3_GENERATED_OBSERVATION_ONLY','observation_authority':'NONE',
                 'video_size_bytes':dest.stat().st_size,
                 'video_meta':{'fps':24.0,'frames':124,'width':768,'height':1344},
                 **disp.SAFETY,'synthetic_demo_fixture_only':True}
            path=self.saved/'jobs'/(jobid+'.json')
            path.write_text(json.dumps(rec,indent=2))
            self.jobs.append(path)

    def initialize(self):
        return m.init_project(self.project,HERE/'scene_seed_v0735.json',HERE/'autoedit_case.json',
                HERE/'live_f36_decision.json',self.orig,self.saved,self.videos,synthetic=True)
    def plan(self):
        return m.continue_interview(self.project,'Continue the interview',self.orig,HERE/'workflow_template_verified.json')
    def test_initial_authority_and_history(self):
        s=self.initialize()
        self.assertEqual(s['working_edit']['active_entry_frame'],36)
        self.assertEqual(s['working_edit']['prior_working_entry_frame'],42)
        self.assertEqual(s['working_edit']['timeline_frames'],212)
        self.assertFalse(s['authority']['automatic_generation'])
        self.assertIn('SYNTHETIC',s['captured_source_origin'])
        self.assertEqual(s['latest_event_seq'],2)
    def test_reopens_database_after_process_restart(self):
        self.initialize()
        r=subprocess.run([sys.executable,str(HERE/'director_project_v0735.py'), 'continue',
                '--project',str(self.project),'--originals-dir',str(self.orig),'Continue the interview'],
                capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('DIRECTOR_V0735_CONTINUE_PASS_NO_GENERATION',r.stdout)
        r=subprocess.run([sys.executable,str(HERE/'director_project_v0735.py'),'status','--project',str(self.project)],
                capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('"active_entry_frame": 36',r.stdout)
        self.assertIn('"shot_number": 3',r.stdout)
    def test_repeat_instruction_is_idempotent_and_no_auto_advance(self):
        self.initialize()
        a=self.plan();b=self.plan()
        self.assertEqual(a['plan'],b['plan'])
        self.assertEqual(a['project']['latest_event_hash'],b['project']['latest_event_hash'])
        self.assertEqual(b['project']['latest_event_seq'],3)
        self.assertEqual(b['project']['next_unfilmed_shot'],3)
    def test_variants_resolve_same_scene(self):
        self.initialize();a=self.plan()
        b=m.continue_interview(self.project,' keep the interview going! ',self.orig,HERE/'workflow_template_verified.json')
        self.assertEqual(a['plan'],b['plan'])
    def test_unknown_command_is_not_hallucinated(self):
        self.initialize()
        with self.assertRaisesRegex(m.MemoryErrorSafety,'UNSUPPORTED_COMMAND'):
            m.continue_interview(self.project,'Start a car chase',self.orig,HERE/'workflow_template_verified.json')
        self.assertEqual(m.status(self.project)['latest_event_seq'],2)
    def test_workflow_contains_only_pristine_stills(self):
        self.initialize(); result=self.plan()
        p=json.loads(Path(result['workflow_path']).read_text())
        nodes={n['id']:n for n in p['nodes']}
        self.assertEqual(nodes[221]['widgets_values']['filename_prefix'],result['plan']['savedshot_output_prefix'])
        self.assertEqual(len([n for n in p['nodes'] if n['type']=='LoadImage']),6)
        self.assertIn('DO NOT repeat the opening question',nodes[136]['widgets_values'][0])
        self.assertIn('ORIGINAL reference images',nodes[136]['widgets_values'][0])
        self.assertEqual(nodes[129]['widgets_values'][1],'fixed')
        self.assertEqual(result['plan']['dialogue_transcript'],'UNKNOWN')
        self.assertEqual(result['plan']['last_microphone_owner'],'UNKNOWN')
        self.assertFalse(result['plan']['automatic_generation_authorized'])
        self.assertNotIn('Director_H3_Duo01_Shadow_UNAPPROVED',json.dumps(p))
    def test_original_mutation_refused(self):
        self.initialize()
        new=self.root/'spoof_original';shutil.copytree(self.orig,new)
        (new/'grandpa_original_face.png').write_bytes(b'damaged')
        with self.assertRaisesRegex(m.MemoryErrorSafety,'PRISTINE_REFERENCE_BYTES_CHANGED'):
            m.continue_interview(self.project,'Continue the interview',new,HERE/'workflow_template_verified.json')
        self.assertEqual(m.status(self.project)['latest_event_seq'],2)
    def test_original_symlink_refused(self):
        self.initialize()
        new=self.root/'fake_original';shutil.copytree(self.orig,new)
        p=new/'grandpa_original_full.png';p.unlink();p.symlink_to(self.orig/p.name)
        with self.assertRaisesRegex(m.MemoryErrorSafety,'MISSING_OR_LINKED_PRISTINE_REFERENCE'):
            self.assertIsNotNone(self._plan_with_originals(new))
    def _plan_with_originals(self,orig):
        return m.continue_interview(self.project,'Continue the interview',orig,HERE/'workflow_template_verified.json')
    def test_generated_visual_reference_injected_refused(self):
        self.initialize()
        w=jcopy=self.root/'untrusted.json'
        graph=json.loads((HERE/'workflow_template_verified.json').read_text())
        next(n for n in graph['nodes'] if n['type']=='LoadImage')['widgets_values'][0]='Shot01_GENERATED_FRAME.png'
        w.write_text(json.dumps(graph))
        with self.assertRaises(Exception):
            m.continue_interview(self.project,'Continue the interview',self.orig,w)
    def test_edited_ledger_event_rejected(self):
        self.initialize()
        con=sqlite3.connect(self.project/m.PROJECT_DB)
        con.execute("UPDATE events SET payload=? WHERE seq=2",('\\"tampered\\"',))
        con.commit();con.close()
        with self.assertRaises(m.MemoryErrorSafety):m.status(self.project)
    def test_partial_ledger_rejected(self):
        self.initialize()
        con=sqlite3.connect(self.project/m.PROJECT_DB)
        con.execute('DELETE FROM events WHERE seq=2');con.commit();con.close()
        with self.assertRaises(m.MemoryErrorSafety):m.status(self.project)
    def test_backup_import_cross_instance(self):
        self.initialize();self.plan()
        archive=self.root/'memory-export.zip'
        meta=m.export_project(self.project,archive)
        self.assertFalse(meta['contains_media_or_original_image_bytes'])
        target=self.root/'new_instance'/'project'
        restored=m.import_project(archive,target)
        self.assertEqual(restored['working_edit']['active_entry_frame'],36)
        self.assertEqual(restored['latest_event_hash'],m.status(self.project)['latest_event_hash'])
        result=m.continue_interview(target,'Continue the interview',self.orig,HERE/'workflow_template_verified.json')
        self.assertEqual(result['project']['latest_event_seq'],3)
    def test_modified_backup_refused(self):
        self.initialize();f=self.root/'b.zip';m.export_project(self.project,f)
        with __import__('zipfile').ZipFile(f) as z:
            db=z.read(m.PROJECT_DB);meta=z.read('backup_manifest.json')
        bad=self.root/'bad.zip'
        with __import__('zipfile').ZipFile(bad,'w') as z:
            z.writestr(m.PROJECT_DB,db+b'bad')
            z.writestr('backup_manifest.json',meta)
        with self.assertRaisesRegex(m.MemoryErrorSafety,'BACKUP_DATABASE_TAMPERED'):
            m.import_project(bad,self.root/'bad_import')
    def test_init_rejects_altered_shot_video(self):
        path=self.videos/self.case['incoming']['filename'];path.write_bytes(path.read_bytes()+b'bad')
        with self.assertRaises(Exception):self.initialize()
        self.assertFalse(self.project.exists())
    def test_init_rejects_duplicate_job(self):
        copy=self.saved/'jobs'/('3'*24+'.json')
        rec=json.loads(self.jobs[0].read_text());rec['job_id']='3'*24
        copy.write_text(json.dumps(rec))
        with self.assertRaises(Exception):self.initialize()
    def test_init_rejects_failure_marker(self):
        marker=self.saved/'dispatcher_v075'/'failures';marker.mkdir(parents=True)
        p=marker/(self.jobs[0].stem+'.json')
        p.write_text(json.dumps({'job_id':self.jobs[0].stem, 'job_sha256':m.digest(self.jobs[0]),
              'reason':'V074_CHILD_FAILED_SEE_LOG','automatic_retry':False,
              'no_edit_no_handoff_no_h3':True,'version':'director-idle-postshot-dispatcher-0.7.5'}))
        with self.assertRaises(Exception):self.initialize()
    def test_bad_autoedit_decision_refused(self):
        bad=self.root/'forged.json';d=json.loads((HERE/'live_f36_decision.json').read_text())
        d['selection']['incoming_entry_frame']=42
        bad.write_text(json.dumps(d))
        with self.assertRaisesRegex(m.MemoryErrorSafety,'AUTOEDIT_SELECTION_NOT_F36'):
            m.init_project(self.project,HERE/'scene_seed_v0735.json',HERE/'autoedit_case.json',bad,self.orig,self.saved,self.videos,synthetic=True)
    def test_original_approval_not_overwritten_by_plan(self):
        self.initialize();self.plan()
        s=m.status(self.project)
        self.assertEqual(s['working_edit']['active_entry_frame'],36)
        self.assertIn('SUPERSEDED',s['working_edit']['history'][0]['status'])
        self.assertFalse(s['working_edit']['permission']['generate_h3'])
    def test_existing_plan_file_modified_refused(self):
        self.initialize();self.plan()
        p=self.project/'plans'/'plan_shot03_v0735.json';p.write_text('corrupted')
        with self.assertRaisesRegex(m.MemoryErrorSafety,'EXISTING_PLAN_WAS_CHANGED'):self.plan()
    def test_no_unverified_dialogue_or_pose_claims(self):
        self.initialize();s=self.plan()['plan']
        self.assertEqual(s['verified_last_22_frame_motion'],'UNKNOWN')
        self.assertEqual(s['ending_state'],'UNKNOWN_FROM_UNREVIEWED_PERFORMANCE_EVIDENCE')
        self.assertFalse(s['scene_dna_verified'])
    def test_rebuild_from_verified_media_with_audio(self):
        self.initialize()
        data=m.rebuild_working(self.project,self.saved,self.videos)
        self.assertEqual(data['frames'],212)
        self.assertEqual(data['working_entry_frame'],36)
        self.assertEqual(len(data['audio_correlations']),2)
        self.assertGreater(min(x['decoded_pcm_correlation'] for x in data['audio_correlations']),0.96)
        again=m.rebuild_working(self.project,self.saved,self.videos)
        self.assertEqual(data,again)
    def test_does_not_replace_project(self):
        self.initialize()
        with self.assertRaises(FileExistsError):self.initialize()
    def fake_comfy(self):
        comfy=self.root/'ComfyUI'
        (comfy/'input').mkdir(parents=True)
        (comfy/'main.py').write_text('# fake template main\n')
        for p in self.orig.iterdir():shutil.copyfile(p,comfy/'input'/p.name)
        return comfy
    def test_explicit_stage_when_queue_idle(self):
        from unittest.mock import patch
        from io import BytesIO
        self.initialize();self.plan();comfy=self.fake_comfy()
        class Response:
            def __init__(self,obj):self.obj=obj
            def __enter__(self):return self
            def __exit__(self,*a):return False
            def read(self):return json.dumps(self.obj).encode()
        def fake_url(url,timeout=8):
            if url.endswith('/object_info'):
                return Response({x:{} for x in ['MiniMaxH3ReferenceToVideo','VHS_VideoCombine','DirectorV066SavedShotShadowQueue']})
            return Response({'queue_running':[],'queue_pending':[]})
        with patch('urllib.request.urlopen',side_effect=fake_url):
            result=m.stage_workflow(self.project,comfy/'input',HERE/'workflow_template_verified.json',comfy,'http://fake')
        self.assertFalse(result['h3_queue_submitted'])
        self.assertTrue(Path(result['comfyui_workflow_path']).is_file())
    def test_busy_queue_blocks_staging(self):
        from unittest.mock import patch
        self.initialize();self.plan();comfy=self.fake_comfy()
        class Response:
            def __init__(self,obj):self.obj=obj
            def __enter__(self):return self
            def __exit__(self,*a):return False
            def read(self):return json.dumps(self.obj).encode()
        def fake_url(url,timeout=8):
            if url.endswith('/object_info'):
                return Response({x:{} for x in ['MiniMaxH3ReferenceToVideo','VHS_VideoCombine','DirectorV066SavedShotShadowQueue']})
            return Response({'queue_running':[{'fake_job':'not safe'}],'queue_pending':[]})
        with patch('urllib.request.urlopen',side_effect=fake_url):
            with self.assertRaisesRegex(m.MemoryErrorSafety,'COMFYUI_NOT_CONFIRMED_IDLE'):
                m.stage_workflow(self.project,comfy/'input',HERE/'workflow_template_verified.json',comfy,'http://fake')
        self.assertFalse((comfy/'user'/'default'/'workflows').exists())
    def test_project_placement_under_media_is_refused(self):
        dest=self.videos/'danger'
        with self.assertRaisesRegex(m.MemoryErrorSafety,'PROJECT_MUST_NOT_RESIDE'):
            m.init_project(dest,HERE/'scene_seed_v0735.json',HERE/'autoedit_case.json',
                           HERE/'live_f36_decision.json',self.orig,self.saved,self.videos,synthetic=True)
        self.assertFalse(dest.exists())

    def test_no_duplicate_backup_import(self):
        self.initialize();p=self.root/'export.zip';m.export_project(self.project,p)
        with self.assertRaises(FileExistsError):m.import_project(p,self.project)

if __name__=='__main__':unittest.main()
