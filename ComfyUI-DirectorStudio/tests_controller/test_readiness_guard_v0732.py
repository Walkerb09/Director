import copy
import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import director_readiness_guard_v0732 as guard
import director_live_readiness_v0731 as v731

class GuardTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        base=Path(self.t.name)
        self.media=base/'out';self.media.mkdir()
        self.saved=base/'saved';(self.saved/'jobs').mkdir(parents=True);(self.saved/'results').mkdir()
        self.profiles=base/'profiles';self.profiles.mkdir()
        self.profile=self.profiles/'profile.json'
        self.profile.write_text(json.dumps({'schema':'director-scene-profile-v1','project_id':'hallway-v1',
                            'video_name_prefix':'Director_H3_', 'cast':[{'id':'PRESENTER'}]}))
        self.video=self.media/'Director_H3_test-audio.mp4';self.video.write_bytes(b'test-media-not-pristine-h3-reference')
        self.id='1'*24
        self.jp=self.saved/'jobs'/(self.id+'.json')
        self.job={'job_id':self.id,'version':'director-saved-shot-capture-0.6.6',
                  'phase':'PENDING_SHADOW_OBSERVATION','source_video_path':str(self.video),
                  'source_sha256':v731.filehash(self.video),'observation_authority':'NONE',
                  **v731.v075.SAFETY}
        self.jp.write_text(json.dumps(self.job))
        self.summary_folder=self.saved/'results'/self.id;self.summary_folder.mkdir()
        self.summary=self.summary_folder/'director_postshot_v074.json'
        self.failed=self.saved/'dispatcher_v075'/'failures';self.failed.mkdir(parents=True)
        self.marker=self.failed/(self.id+'.json')
        self.args=(self.saved,self.media,self.profiles)
    def run_guard(self,**kw):return guard.build(*self.args,**kw)
    def add_marker(self,job_sha=None):
        rec={'version':'director-idle-postshot-dispatcher-0.7.5','job_id':self.id,
             'job_sha256':job_sha or v731.filehash(self.jp),'reason':'V074_CHILD_FAILED_SEE_LOG',
             'automatic_retry':False,'no_edit_no_handoff_no_h3':True,'time_utc':'20261018T010000Z'}
        self.marker.write_text(json.dumps(rec))
    def add_summary(self):
        r={'version':'director-unified-postshot-shadow-0.7.4',
           'job_id':self.id,'job_sha256':v731.filehash(self.jp),
           'source_sha256':v731.filehash(self.video),'source_video_path':str(self.video),
           'profile_sha256':v731.filehash(self.profile),'human_review_required':True,
           'generated_video_never_H3_visual_conditioning':True,
           'framing_predictions_quarantined_globally':True,
           'microphone_holder_target_and_action_not_verified':True,
           'candidate_cut_barriers':[], **{k:False for k in v731.FALSE}}
        self.summary.write_text(json.dumps(r))
    def test_normal_pending_not_generation_authorized(self):
        r=self.run_guard()
        self.assertEqual(r['job_inventory'][0]['readiness'],'AWAITING_OPERATOR_ACTION')
        self.assertEqual(r['readiness_counts']['AWAITING_OPERATOR_ACTION'],1)
        self.assertFalse(r['generation_authorized']);self.assertTrue(r['no_production_authority'])
    def test_hash_bound_summary_remains_review_only(self):
        self.add_summary();r=self.run_guard()
        self.assertEqual(r['job_inventory'][0]['readiness'],'REVIEW_SHADOW_SUMMARY')
        self.assertFalse(r['automatic_edit_authorized'])
    def test_failure_requires_manual_retry(self):
        self.add_marker();r=self.run_guard()
        self.assertEqual(r['job_inventory'][0]['readiness'],'MANUAL_RETRY_DECISION')
        self.assertEqual(r['job_inventory'][0]['failure_state'],'VALID_MARKER')
    def test_failure_plus_summary_is_operator_conflict_not_clean_review(self):
        self.add_summary();self.add_marker();r=self.run_guard()
        self.assertEqual(r['job_inventory'][0]['readiness'],'INSPECT_FAILURE_CONFLICT')
    def test_stale_failure_marker_different_job_bytes(self):
        self.add_marker('a'*64);r=self.run_guard();j=r['job_inventory'][0]
        self.assertEqual(j['readiness'],'INSPECT_FAILURE_CONFLICT')
        self.assertIn('STALE',j['failure_state'])
    def test_malformed_marker_without_authority(self):
        self.marker.write_text('{not json');r=self.run_guard()
        self.assertEqual(r['job_inventory'][0]['readiness'],'INSPECT_FAILURE_CONFLICT')
    def test_missing_guard_in_failure_record(self):
        self.add_marker();obj=json.loads(self.marker.read_text());obj.pop('automatic_retry');self.marker.write_text(json.dumps(obj))
        self.assertEqual(self.run_guard()['job_inventory'][0]['readiness'],'INSPECT_FAILURE_CONFLICT')
    def test_symlink_marker(self):
        content=self.failed/'other.json';content.write_text('{}');self.marker.symlink_to(content)
        self.assertEqual(self.run_guard()['job_inventory'][0]['failure_state'],'UNSAFE_FAILURE_MARKER')
    def test_symlink_parent_of_marker(self):
        self.failed.rmdir();another=Path(self.t.name)/'elsewhere';another.mkdir()
        self.failed.symlink_to(another)
        self.assertEqual(self.run_guard()['job_inventory'][0]['readiness'],'INSPECT_FAILURE_CONFLICT')
    def test_changed_media_becomes_refused(self):
        self.video.write_bytes(b'changed');r=self.run_guard();j=r['job_inventory'][0]
        self.assertEqual(j['readiness'],'REFUSED_INPUT')
    def test_valid_previous_snapshot_comparison_stable(self):
        prior=self.run_guard();r=self.run_guard(prior=prior)
        self.assertFalse(r['snapshot_comparison']['changes_require_review'])
    def test_compare_detects_hash_change(self):
        prior=self.run_guard();self.video.write_bytes(b'changed')
        new=self.run_guard(prior=prior)
        self.assertTrue(new['snapshot_comparison']['changes_require_review'])
        self.assertEqual(new['snapshot_comparison']['changes'][0]['change'],'EVIDENCE_CHANGED')
    def test_new_and_disappeared_jobs_reconciled(self):
        old=self.run_guard()
        self.jp.rename(self.saved/'jobs'/('2'*24+'.json'))
        r=self.run_guard(prior=old)
        self.assertEqual([v['change'] for v in r['snapshot_comparison']['changes']],['DISAPPEARED_JOB','NEW_JOB'])
    def test_previous_snapshot_tamper_rejected(self):
        prev=self.run_guard();prev['job_evidence'][0]['classification']='PRODUCTION_APPROVED'
        with self.assertRaisesRegex(ValueError,'PREVIOUS_SNAPSHOT_DIGEST_MISMATCH'):
            self.run_guard(prior=prev)
    def test_previous_snapshot_not_authenticated(self):
        prev=self.run_guard();r=self.run_guard(prior=prev)
        self.assertTrue(r['previous_snapshot_is_not_an_authentication_proof'])
        self.assertFalse(r['snapshot_comparison']['automatic_state_promotion'])
    def test_double_scan_detects_inconsistent_result(self):
        original=v731.build
        call=[0]
        def altering(*args,**kw):
            call[0]+=1
            value=original(*args,**kw)
            if call[0]==2:value['job_inventory'][0]['classification']='REFUSED'
            return value
        v731.build=altering
        try:
            with self.assertRaisesRegex(ValueError,'EVIDENCE_CHANGED_DURING_PREFLIGHT'):
                self.run_guard()
        finally:v731.build=original
    def test_no_overwrite_and_no_output_in_input(self):
        out=Path(self.t.name)/'guardout'
        guard.create(out,*self.args)
        with self.assertRaises(FileExistsError):guard.create(out,*self.args)
        with self.assertRaisesRegex(ValueError,'OUTPUT_INSIDE_PROTECTED_INPUT'):
            guard.create(self.media/'illegal',*self.args)
    def test_queue_never_authorizes_work(self):
        queue=Path(self.t.name)/'queue.json'
        for content, expected in [({'queue_running':[],'queue_pending':[]},'IDLE_SNAPSHOT_ONLY'),
                                  ({'queue_running':[{}],'queue_pending':[]},'BUSY')]:
            queue.write_text(json.dumps(content));r=self.run_guard(queue_json=queue)
            self.assertEqual(r['queue']['status'],expected)
            self.assertFalse(r['queue']['gpu_admission_authorized'])
    def test_invalid_staging_job_never_proceeds(self):
        self.job['automatic_editing_authorized']=True
        self.jp.write_text(json.dumps(self.job))
        self.assertEqual(self.run_guard()['job_inventory'][0]['readiness'],'REFUSED_INPUT')

    def test_non_object_capture_records_are_refused_without_aborting_inventory(self):
        for payload in ('[]','1','null','"wrong type"'):
            with self.subTest(payload=payload):
                self.jp.write_text(payload)
                job=self.run_guard()['job_inventory'][0]
                self.assertEqual(job['readiness'],'REFUSED_INPUT')
                self.assertIn('CAPTURE_JOB_NOT_OBJECT',job['reason'])

    def test_non_object_report_refused_without_aborting_inventory(self):
        self.add_summary()
        self.summary.write_text('[]')
        job=self.run_guard()['job_inventory'][0]
        self.assertEqual(job['readiness'],'REFUSED_INPUT')
        self.assertIn('V074_REPORT_NOT_OBJECT',job['reason'])

    def test_invalid_cut_barrier_entries_refused(self):
        self.add_summary()
        record=json.loads(self.summary.read_text())
        for bad in (3,None,[],"F66"):
            with self.subTest(cut=bad):
                record['candidate_cut_barriers']=[bad]
                self.summary.write_text(json.dumps(record))
                job=self.run_guard()['job_inventory'][0]
                self.assertEqual(job['readiness'],'REFUSED_INPUT')
                self.assertIn('V074_INVALID_CUT_BARRIER_ENTRY',job['reason'])

    def test_controller_change_between_reads_blocks_publish(self):
        original=v731.build
        n=[0]
        def altering(*args,**kwargs):
            n[0]+=1
            value=original(*args,**kwargs)
            value['controller']={'validated_controller_digest':str(n[0]),
                                 'automatic_action_allowed':False}
            return value
        v731.build=altering
        try:
            with self.assertRaisesRegex(ValueError,'CONTROLLER_REVIEW_CHANGED_DURING_PREFLIGHT'):
                self.run_guard()
        finally:v731.build=original

    def test_changed_controller_between_snapshots_requires_review(self):
        prev=self.run_guard()
        prev['controller']={'validated_controller_digest':'old',
                            'automatic_action_allowed':False}
        # A prior snapshot is unsigned, so this is a drift-detection test,
        # not evidence of authenticated approval.
        current=self.run_guard(prior=prev)
        changes=current['snapshot_comparison']['changes']
        self.assertEqual(changes[-1]['change'],'CONTROLLER_REVIEW_CHANGED')
        self.assertTrue(changes[-1]['manual_review_required'])
        self.assertFalse(current['snapshot_comparison']['automatic_state_promotion'])

    def test_stable_controller_dual_scan_keeps_authority_false(self):
        result=self.run_guard()
        self.assertTrue(result['double_checked_controller_review_matches'])
        self.assertTrue(result['no_production_authority'])

    def test_bad_job_does_not_hide_a_valid_second_job(self):
        self.jp.write_text('[]')
        second_id='2'*24
        new=self.saved/'jobs'/(second_id+'.json')
        valid=dict(self.job,job_id=second_id)
        new.write_text(json.dumps(valid))
        inventory=self.run_guard()['job_inventory']
        self.assertEqual(len(inventory),2)
        self.assertEqual({j['job_name']:j['readiness'] for j in inventory},
                         {self.id+'.json':'REFUSED_INPUT',
                          second_id+'.json':'AWAITING_OPERATOR_ACTION'})

if __name__=='__main__':unittest.main()
