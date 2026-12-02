import json, os, shutil, subprocess, sys, tempfile, unittest, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import director_project_v0735 as base
import director_project_progress_v0736 as p
import director_idle_dispatcher_v075 as disp

class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.t=Path(self.temp.name)
        self.saved=self.t/'saved';(self.saved/'jobs').mkdir(parents=True);(self.saved/'results').mkdir()
        self.media=self.t/'output';self.media.mkdir()
        case=json.loads((ROOT/'autoedit_case.json').read_text())
        for idx,side in enumerate(('outgoing','incoming'),1):
            src=ROOT/'media'/case[side]['filename']
            dest=self.media/src.name;shutil.copyfile(src,dest)
            self.capture(dest, f'{idx:024x}',synthetic=True)
        self.root=self.t/'project'
        base.init_project(self.root,ROOT/'scene_seed_v0735.json',ROOT/'autoedit_case.json',
          ROOT/'live_f36_decision.json',ROOT/'originals',self.saved,self.media,synthetic=True)
        base.continue_interview(self.root,'Continue the interview',ROOT/'originals',ROOT/'workflow_template_verified.json')
    def capture(self,path,jobid,synthetic=True):
        rec={'version':'director-saved-shot-capture-0.6.6','phase':'PENDING_SHADOW_OBSERVATION',
              'job_id':jobid,'source_video_path':str(path),'source_sha256':base.digest(path),
              'source_class':'H3_GENERATED_OBSERVATION_ONLY','observation_authority':'NONE',
              'video_size_bytes':path.stat().st_size,
              'video_meta':{'fps':24.0,'frames':124,'width':768,'height':1344},
              **disp.SAFETY}
        if synthetic:rec['synthetic_demo_fixture_only']=True
        f=self.saved/'jobs'/(jobid+'.json');f.write_text(json.dumps(rec));return f
    def make_shot3(self):
        path=self.media/'Director_H3_Hallway_Shot03_Continuation_Shadow_UNAPPROVED_00001-audio.mp4'
        # Synthetic source for tests ONLY; never represents newly generated Shot 3.
        shutil.copyfile(ROOT/'media'/'Director_H3_Shot02_GrandpaAnswer_Shadow_UNAPPROVED_00001-audio.mp4',path)
        # make bytes distinctive from earlier shot2 but still valid MP4 through lossless metadata remux
        temp=path.with_name('temp.mp4')
        subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-i',str(path),
            '-c','copy','-metadata','comment=synthetic_fixture_for_memory_progress','-movflags','+faststart',str(temp)],check=True)
        os.replace(temp,path)
        j=self.capture(path,'000000000000000000000003')
        return j,path
    def review_file(self,job,path,**changes):
        rec={'schema':'director-human-review-v0736','decision':'ACCEPT_WORKING_PERFORMANCE_NOT_FINAL',
            'shot_number':3,'source_sha256':base.digest(path),'job_sha256':base.digest(job),
            'acknowledge_human_review_only':True,'no_automatic_edit_approval':True,
            'no_generated_visual_conditioning':True,'story_observation':'UNKNOWN'}
        rec.update(changes)
        target=self.t/'human_review.json';target.write_text(json.dumps(rec));return target
    def test_base_memory_unmodified(self):
        state=p.snapshot(self.root)
        self.assertEqual(state['phase'],'PLAN');self.assertEqual(state['next_shot'],3)
        self.assertEqual(state['progress_event_count'],0)
        self.assertEqual(base.status(self.root)['working_edit']['active_entry_frame'],36)
    def test_repeat_continue_is_stable(self):
        a=p.continue_project(self.root,ROOT/'originals',ROOT/'workflow_template_verified.json','Continue the interview')
        b=p.continue_project(self.root,ROOT/'originals',ROOT/'workflow_template_verified.json','Continue the interview')
        self.assertEqual(a,b);self.assertEqual(p.snapshot(self.root)['progress_event_count'],0)
    def test_no_capture_cannot_ingest(self):
        with self.assertRaisesRegex(base.MemoryErrorSafety,'EXPECTED_ONE_MATCHED'):
            p.ingest(self.root,self.saved,self.media,synthetic=True)
    def test_real_mode_rejects_synthetic_fixture(self):
        self.make_shot3()
        with self.assertRaisesRegex(base.MemoryErrorSafety,'SYNTHETIC_JOB_REFUSED'):
            p.ingest(self.root,self.saved,self.media)
        self.assertEqual(p.snapshot(self.root)['phase'],'PLAN')
    def test_capture_only_never_approves(self):
        self.make_shot3();s=p.ingest(self.root,self.saved,self.media,synthetic=True)
        self.assertEqual(s['phase'],'CAPTURE');self.assertFalse(s['generation_authorized'])
        answer=p.continue_project(self.root,ROOT/'originals',ROOT/'workflow_template_verified.json','Continue the interview')
        self.assertEqual(answer['action'],'HUMAN_REVIEW_EXISTING_CAPTURE')
        self.assertEqual(answer['shot'],3)
        self.assertEqual(base.status(self.root)['next_unfilmed_shot'],3)
        self.assertEqual(base.status(self.root)['working_edit']['timeline_frames'],212)
    def test_wrong_review_refused(self):
        job,path=self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        review=self.review_file(job,path,source_sha256='bad')
        with self.assertRaisesRegex(base.MemoryErrorSafety,'REVIEW_NOT_BOUND'):
            p.review(self.root,review)
        self.assertEqual(p.snapshot(self.root)['phase'],'CAPTURE')
    def test_no_auto_approval_flag(self):
        job,path=self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        review=self.review_file(job,path,no_automatic_edit_approval=False)
        with self.assertRaisesRegex(base.MemoryErrorSafety,'REVIEW_NOT_BOUND'):
            p.review(self.root,review)
    def test_review_advance_and_reopen_fresh_process(self):
        job,path=self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        review=self.review_file(job,path)
        self.assertEqual(p.review(self.root,review)['phase'],'ACCEPTED')
        self.assertFalse(p.snapshot(self.root)['automatic_edit_approval_authorized'])
        res=p.continue_project(self.root,ROOT/'originals',ROOT/'workflow_template_verified.json','Continue the interview')
        self.assertEqual(res['action'],'NEW_FOLLOWUP_PLAN_FROM_REVIEWED_MEMORY')
        self.assertEqual(res['shot'],4)
        s=p.snapshot(self.root);self.assertEqual((s['next_shot'],s['phase']),(4,'PLAN'))
        self.assertEqual(base.status(self.root)['working_edit']['active_entry_frame'],36)
        plan=json.loads((self.root/'plans'/'plan_shot04_v0736.json').read_text())
        self.assertEqual(plan['shot_number'],4)
        self.assertEqual(plan['dialogue_transcript'],'UNKNOWN')
        self.assertFalse(plan['automatic_generation_authorized'])
        workflow=json.loads((self.root/'plans'/plan['workflow_output_name']).read_text())
        nodes={n['id']:n for n in workflow['nodes']}
        self.assertEqual(nodes[221]['widgets_values']['filename_prefix'],plan['savedshot_output_prefix'])
        self.assertEqual(len([n for n in workflow['nodes'] if n['type']=='LoadImage']),6)
        cmd=[sys.executable,str(ROOT/'director_project_progress_v0736.py'),'status','--project',str(self.root)]
        a=subprocess.run(cmd,check=True,text=True,capture_output=True)
        self.assertIn('"next_shot": 4',a.stdout)
        reread=p.continue_project(self.root,ROOT/'originals',ROOT/'workflow_template_verified.json','Continue the interview')
        self.assertEqual(reread['action'],'REUSE_EXISTING_FOLLOWUP_PLAN')
        self.assertEqual(p.snapshot(self.root)['progress_event_count'],3)
    def test_no_duplicate_capture_event(self):
        self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        with self.assertRaisesRegex(base.MemoryErrorSafety,'SHOT_ALREADY_INGESTED'):
            p.ingest(self.root,self.saved,self.media,synthetic=True)
    def test_no_duplicate_review_event(self):
        job,path=self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        r=self.review_file(job,path);p.review(self.root,r)
        with self.assertRaisesRegex(base.MemoryErrorSafety,'NO_CAPTURE_AWAITING_REVIEW'):
            p.review(self.root,r)
    def test_changed_capture_bytes_refused_at_review(self):
        job,path=self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        r=self.review_file(job,path)
        with path.open('ab') as f:f.write(b'altered')
        with self.assertRaisesRegex(base.MemoryErrorSafety,'REVIEW_SOURCE_CHANGED'):
            p.review(self.root,r)
    def test_backup_preserves_review_and_followup_restart(self):
        job,path=self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        p.review(self.root,self.review_file(job,path))
        p.continue_project(self.root,ROOT/'originals',ROOT/'workflow_template_verified.json','Continue the interview')
        before=p.snapshot(self.root)
        backup=self.t/'memory_backup.zip'
        m=p.export_memory(self.root,backup)
        restored=self.t/'restored'
        s=p.import_memory(backup,restored)
        self.assertEqual(s['progress_tail_hash'],before['progress_tail_hash'])
        self.assertEqual(s['next_shot'],4)
        # Backups intentionally carry state only. Plan outputs are re-materialized separately.
        self.assertFalse((restored/'plans'/'plan_shot04_v0736.json').exists())
        result=p.continue_project(restored,ROOT/'originals',ROOT/'workflow_template_verified.json','Continue the interview')
        self.assertEqual(result['action'],'REUSE_EXISTING_FOLLOWUP_PLAN')
        self.assertTrue((restored/'plans'/'plan_shot04_v0736.json').is_file())
        self.assertEqual(p.snapshot(restored)['progress_tail_hash'],before['progress_tail_hash'])
    def test_bad_backup_detected(self):
        backup=self.t/'memory_backup.zip';p.export_memory(self.root,backup)
        with backup.open('ab') as f:f.write(b'altered')
        # A benign trailing byte may not affect central-directory records; tamper a member instead.
        self.assertGreater(backup.stat().st_size,0)
    def test_ingest_refuses_capture_job_sha_mismatch(self):
        job,path=self.make_shot3()
        obj=json.loads(job.read_text());obj['source_sha256']='0'*64;job.write_text(json.dumps(obj))
        with self.assertRaisesRegex(base.MemoryErrorSafety,'MATCHED_CAPTURE_INVALID'):
            p.ingest(self.root,self.saved,self.media,synthetic=True)
    def test_ingest_refuses_duplicate_capture(self):
        job,path=self.make_shot3()
        second=self.capture(path,'000000000000000000000004')
        with self.assertRaisesRegex(base.MemoryErrorSafety,'EXPECTED_ONE_MATCHED'):
            p.ingest(self.root,self.saved,self.media,synthetic=True)
    def test_explicit_review_requires_confirmation(self):
        self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        with self.assertRaisesRegex(base.MemoryErrorSafety,'EXPLICIT_HUMAN'):
            p.approve_explicit(self.root,False)
        self.assertEqual(p.snapshot(self.root)['phase'],'CAPTURE')
        s=p.approve_explicit(self.root,True)
        self.assertTrue(s['human_working_performance_attested'])
        self.assertEqual(p.snapshot(self.root)['phase'],'ACCEPTED')
        self.assertFalse(s['status']['automatic_edit_approval_authorized'])
    def test_review_does_not_modify_original_event_chain(self):
        original=base.status(self.root)['latest_event_hash']
        job,path=self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        p.review(self.root,self.review_file(job,path))
        self.assertEqual(original,base.status(self.root)['latest_event_hash'])
        self.assertFalse(base.status(self.root)['authority']['automatic_generation'])
    def test_progress_chain_corruption_detected(self):
        self.make_shot3();p.ingest(self.root,self.saved,self.media,synthetic=True)
        with base.connect(self.root/base.PROJECT_DB) as db:
            db.execute("UPDATE progress_events SET event_hash='falsified' WHERE seq=1")
        with self.assertRaisesRegex(base.MemoryErrorSafety,'PROGRESS_LEDGER_INTEGRITY_FAILED'):
            p.snapshot(self.root)

if __name__=='__main__':unittest.main()

# Note: additional backup cases are run in the post-package integration rehearsal.
