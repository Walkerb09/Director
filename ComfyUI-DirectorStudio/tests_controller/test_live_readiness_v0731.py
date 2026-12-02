import copy, json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import director_live_readiness_v0731 as m

class Readiness(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);base=Path(self.tmp.name)
        self.output=base/'ComfyUI'/'output';self.output.mkdir(parents=True)
        self.root=base/'queue';(self.root/'jobs').mkdir(parents=True);(self.root/'results').mkdir()
        self.profile_dir=base/'profiles';self.profile_dir.mkdir()
        self.profile=self.profile_dir/'hallway-v1.json';self.profile.write_text(json.dumps({
           'schema':'director-scene-profile-v1','project_id':'hallway-v1',
           'video_name_prefix':'Director_H3_TEST_', 'cast':[{'id':'PRESENTER'}]}))
        self.video=self.output/'Director_H3_TEST_00002-audio.mp4';self.video.write_bytes(b'fake-observation-only-not-a-real-video')
        self.jobid='a'*24;self.jobpath=self.root/'jobs'/f'{self.jobid}.json'
        self.job={'job_id':self.jobid,'version':'director-saved-shot-capture-0.6.6',
            'phase':'PENDING_SHADOW_OBSERVATION','source_video_path':str(self.video),
            'source_sha256':m.filehash(self.video),'observation_authority':'NONE',**m.v075.SAFETY}
        self.jobpath.write_text(json.dumps(self.job))
        self.reportdir=self.root/'results'/self.jobid;self.reportdir.mkdir()
        self.summary=self.reportdir/'director_postshot_v074.json'
        self.report={'version':'director-unified-postshot-shadow-0.7.4',
            'job_id':self.jobid,'job_sha256':m.filehash(self.jobpath),
            'source_sha256':m.filehash(self.video),'source_video_path':str(self.video),
            'profile_sha256':m.filehash(self.profile),'human_review_required':True,
            'generated_video_never_H3_visual_conditioning':True,
            'framing_predictions_quarantined_globally':True,
            'microphone_holder_target_and_action_not_verified':True,
            'candidate_cut_barriers':[{'frame':101,'continuous_motion_inference_blocked':True}],
            **{key:False for key in m.FALSE}}
        self.queue=base/'queue_snapshot.json';self.queue.write_text(json.dumps({'queue_running':[],'queue_pending':[]}))
    def generate(self):
        return m.build(self.root,self.output,self.profile_dir,queue_json=self.queue)
    def assert_refuse(self, needle=None):
        item=self.generate()['job_inventory'][0]
        self.assertEqual(item['classification'],'REFUSED')
        if needle:self.assertIn(needle,item['reason'])
        self.assertFalse(item['h3_generation_allowed']);self.assertFalse(item['auto_edit_allowed'])
    def test_no_summary(self):
        obj=self.generate();self.assertEqual(obj['job_inventory'][0]['classification'],'NO_V074_SUMMARY')
        self.assertEqual(obj['queue']['status'],'IDLE_SNAPSHOT_ONLY');self.assertFalse(obj['queue']['gpu_admission_authorized'])
    def test_verified_summary_is_still_shadow_only(self):
        self.summary.write_text(json.dumps(self.report))
        obj=self.generate();self.assertEqual(obj['verified_summary_candidates'],1)
        self.assertEqual(obj['job_inventory'][0]['classification'],'SUMMARY_HASH_BOUND_SHADOW_REVIEW_ONLY')
        self.assertFalse(obj['automatic_edit_authorized'])
    def test_numeric_one_cannot_impersonate_true_report_safety_fields(self):
        for key in ('human_review_required',
                    'generated_video_never_H3_visual_conditioning',
                    'framing_predictions_quarantined_globally',
                    'microphone_holder_target_and_action_not_verified'):
            with self.subTest(key=key):
                report=dict(self.report)
                report[key]=1
                self.summary.write_text(json.dumps(report))
                self.assert_refuse('V074_MISMATCH_'+key)

    def test_source_altered(self):
        self.video.write_bytes(b'bad');self.assert_refuse('SOURCE_SHA_CHANGED')
    def test_source_symlink(self):
        old=self.output/'old.mp4';self.video.rename(old);self.video.symlink_to(old);self.assert_refuse('SOURCE_SYMLINK')
    def test_source_outside_output(self):
        other=Path(self.tmp.name)/'outside.mp4';other.write_bytes(b'outside')
        self.job['source_video_path']=str(other);self.jobpath.write_text(json.dumps(self.job));self.assert_refuse('SOURCE_OUTSIDE')
    def test_bad_job_authority(self):
        self.job['automatic_editing_authorized']=True;self.jobpath.write_text(json.dumps(self.job));self.assert_refuse('UNSAFE_CAPTURE_AUTHORITY')
    def test_rewritten_job_detected(self):
        self.summary.write_text(json.dumps(self.report))
        self.job['extra']='tamper';self.jobpath.write_text(json.dumps(self.job));self.assert_refuse('V074_MISMATCH_job_sha256')
    def test_summary_source_hash_mismatch(self):
        self.report['source_sha256']='0'*64;self.summary.write_text(json.dumps(self.report));self.assert_refuse('V074_MISMATCH_source_sha256')
    def test_summary_bad_profile(self):
        self.report['profile_sha256']='0'*64;self.summary.write_text(json.dumps(self.report));self.assert_refuse('V074_MISMATCH_profile_sha256')
    def test_summary_elevated_approval(self):
        self.report['continuity_handoff_authorized']=True;self.summary.write_text(json.dumps(self.report));self.assert_refuse('V074_UNSAFE_AUTHORIZATION_FLAG')
    def test_summary_missing_flag(self):
        del self.report['scene_dna_verified'];self.summary.write_text(json.dumps(self.report));self.assert_refuse('V074_UNSAFE_AUTHORIZATION_FLAG')
    def test_summary_bad_cut(self):
        self.report['candidate_cut_barriers'][0]['continuous_motion_inference_blocked']=False
        self.summary.write_text(json.dumps(self.report));self.assert_refuse('V074_UNSAFE_CUT_BARRIER')
    def test_report_symlink(self):
        other=Path(self.tmp.name)/'extra';other.write_text(json.dumps(self.report));self.summary.symlink_to(other);self.assert_refuse('REPORT_SYMLINK')
    def test_job_symlink(self):
        other=Path(self.tmp.name)/'otherjob';self.jobpath.rename(other);self.jobpath.symlink_to(other);self.assert_refuse('UNSAFE_JOB_ENTRY')
    def test_job_id_mismatch(self):
        self.job['job_id']='b'*24;self.jobpath.write_text(json.dumps(self.job));self.assert_refuse('UNRECOGNIZED_CAPTURE_JOB')
    def test_profile_missing(self):
        self.profile.unlink();self.assertRaises(ValueError,self.generate)
    def test_queue_busy(self):
        self.queue.write_text(json.dumps({'queue_running':[{}],'queue_pending':[]}))
        self.assertEqual(self.generate()['queue']['status'],'BUSY')
    def test_queue_invalid_schema(self):
        self.queue.write_text('{"queue_running":1,"queue_pending":[]}')
        self.assertEqual(self.generate()['queue']['status'],'UNKNOWN_INVALID_SCHEMA')
    def test_queue_url_nonlocal_refused(self):
        for url in ('https://127.0.0.1:18188/queue','http://example.com/queue','http://127.0.0.1:18188/free'):
            with self.assertRaises(ValueError):m.queue_snapshot(queue_url=url)
    def test_no_queue_looks_unknown_not_idle(self):
        self.assertEqual(m.queue_snapshot()['status'],'NOT_QUERIED')
    def test_two_queue_modes_refused(self):
        with self.assertRaises(ValueError):m.queue_snapshot(queue_json=self.queue,queue_url='http://127.0.0.1:18188/queue')
    def test_output_no_overwrite(self):
        out=Path(self.tmp.name)/'readiness';m.create(out,self.root,self.output,self.profile_dir)
        with self.assertRaises(FileExistsError):m.create(out,self.root,self.output,self.profile_dir)
    def test_output_not_in_source(self):
        with self.assertRaises(ValueError):m.create(self.output/'result',self.root,self.output,self.profile_dir)
    def test_known_archived_controller_board_not_executable(self):
        index=Path(__file__).resolve().parents[1]/'reference'/'review_index_unreviewed.json'
        result=self.generate()
        result2=m.build(self.root,self.output,self.profile_dir,review_index=index)
        self.assertEqual(result2['controller']['shot_count'],4)
        self.assertFalse(result2['controller']['automatic_action_allowed'])
        self.assertEqual(result2['bridge_scope'],'CO_PRESENTATION_ONLY_NO_IMPLICIT_SHOT_MEMBERSHIP')

if __name__=='__main__':unittest.main()
