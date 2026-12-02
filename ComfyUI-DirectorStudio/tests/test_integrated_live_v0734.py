import json, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
import director_idle_dispatcher_v075 as v075
import director_unified_edit_v0734 as u

class LiveIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case=json.loads((HERE/'autoedit_case.json').read_text())
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.src=self.root/'output';self.src.mkdir()
        self.saved=self.root/'saved';(self.saved/'jobs').mkdir(parents=True)
        (self.saved/'results').mkdir()
        self.paths=[]
        for i,slot in enumerate(('outgoing','incoming'),1):
            file=HERE/'media'/self.case[slot]['filename']
            dest=self.src/file.name
            shutil.copy2(file,dest)
            self.paths.append(dest)
            job={'job_id':f'{i:024x}', 'version':'director-saved-shot-capture-0.6.6',
                 'phase':'PENDING_SHADOW_OBSERVATION','source_class':'H3_GENERATED_OBSERVATION_ONLY',
                 'source_video_path':str(dest),'source_sha256':v075.sha(dest),
                 'video_size_bytes':dest.stat().st_size,'video_meta':{'fps':24.0,'frames':124,'width':768,'height':1344},
                 'observation_authority':'NONE',**v075.SAFETY}
            path=self.saved/'jobs'/f'{i:024x}.json';path.write_text(json.dumps(job))
        self.casefile=self.root/'case.json';self.casefile.write_text(json.dumps(self.case))
    def j(self,i):return self.saved/'jobs'/f'{i:024x}.json'
    def mutate(self,i,func):
        p=self.j(i);v=json.loads(p.read_text());func(v);p.write_text(json.dumps(v))
    def test_real_video_hash_bound_discovery(self):
        r=u.find_jobs(self.case,self.saved,self.src)
        self.assertEqual(set(r),{'outgoing','incoming'})
        self.assertEqual(r['incoming']['source_sha256'],self.case['incoming']['sha256'])
    def test_safe_preview_inspection_without_renderer(self):
        out=self.root/'intake'
        r=u.run(self.casefile,self.saved,self.src,out)
        self.assertEqual(r['safe_next_action'],'RENDER_REVIEW_ONLY')
        self.assertTrue((out/'director_intake_v0734.json').is_file())
        self.assertFalse((out/'edit').exists())
    def test_no_overwrite(self):
        out=self.root/'out';out.mkdir()
        with self.assertRaises(FileExistsError):u.run(self.casefile,self.saved,self.src,out)
    def test_no_inputs_as_output(self):
        with self.assertRaisesRegex(u.IntakeError,'OUTPUT_INSIDE'):u.run(self.casefile,self.saved,self.src,self.src/'bad')
    def test_missing_capture_not_auto_discovered(self):
        self.j(2).unlink()
        with self.assertRaisesRegex(u.IntakeError,'FOUND_0'):u.find_jobs(self.case,self.saved,self.src)
    def test_duplicate_capture_refused(self):
        p=self.j(1);data=json.loads(p.read_text());data['job_id']='000000000000000000000003';
        (self.saved/'jobs'/f"{data['job_id']}.json").write_text(json.dumps(data))
        with self.assertRaisesRegex(u.IntakeError,'FOUND_2'):u.find_jobs(self.case,self.saved,self.src)
    def test_renamed_wrong_sha(self):
        self.mutate(1,lambda x:x.update(source_sha256='0'*64))
        with self.assertRaisesRegex(u.IntakeError,'HASH_IDENTITY_MISMATCH'):u.find_jobs(self.case,self.saved,self.src)
    def test_changed_video(self):
        self.paths[1].write_bytes(self.paths[1].read_bytes()+b'evil')
        with self.assertRaisesRegex(u.IntakeError,'VIDEO_HASH_MISMATCH'):u.find_jobs(self.case,self.saved,self.src)
    def test_outside_source_root(self):
        self.mutate(1,lambda x:x.update(source_video_path='/tmp/'+self.paths[0].name))
        with self.assertRaisesRegex(u.IntakeError,'VIDEO_OUTSIDE_TRUSTED_ROOT'):u.find_jobs(self.case,self.saved,self.src)
    def test_symlink_source(self):
        p=self.paths[1];real=p.with_suffix('.actual.mp4');p.rename(real);p.symlink_to(real)
        with self.assertRaisesRegex(u.IntakeError,'SOURCE_SYMLINK'):u.find_jobs(self.case,self.saved,self.src)
    def test_unsafe_authority(self):
        self.mutate(1,lambda x:x.update(automatic_editing_authorized=True))
        with self.assertRaisesRegex(u.IntakeError,'UNSAFE_JOB_AUTHORITY'):u.find_jobs(self.case,self.saved,self.src)
    def test_bool_must_be_bool(self):
        self.mutate(1,lambda x:x.update(automatic_editing_authorized=0))
        with self.assertRaisesRegex(u.IntakeError,'UNSAFE_JOB_AUTHORITY'):u.find_jobs(self.case,self.saved,self.src)
    def test_synthetic_capture_never_live(self):
        self.mutate(1,lambda x:x.update(synthetic_demo_fixture_only=True))
        with self.assertRaisesRegex(u.IntakeError,'SYNTHETIC_FIXTURE_REFUSED'):u.find_jobs(self.case,self.saved,self.src)
        self.assertEqual(len(u.find_jobs(self.case,self.saved,self.src,allow_synthetic_fixture=True)),2)
    def test_failure_marker_disables_edit(self):
        path=self.saved/'dispatcher_v075'/'failures'/'000000000000000000000001.json';path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'version':v075.VERSION,'job_id':path.stem,
           'job_sha256':v075.sha(self.j(1)),'reason':'worker failure', 'automatic_retry':False,'no_edit_no_handoff_no_h3':True}))
        with self.assertRaisesRegex(u.IntakeError,'CAPTURE_FAILURE_MARKER'):u.find_jobs(self.case,self.saved,self.src)
    def test_bad_review_report_does_not_approve(self):
        result=self.saved/'results'/'000000000000000000000001';result.mkdir()
        (result/'director_postshot_v074.json').write_text(json.dumps({'automatic_editing_authorized':True}))
        with self.assertRaisesRegex(u.IntakeError,'INVALID_POSTSHOT_REPORT'):u.find_jobs(self.case,self.saved,self.src)
    def test_malformed_job_file_rejected_not_silently_skipped(self):
        self.j(1).write_text('{invalid')
        with self.assertRaisesRegex(u.IntakeError,'CAPTURE_INVENTORY_REQUIRES_ATTENTION'):u.find_jobs(self.case,self.saved,self.src)
    def test_unauthorized_working_promotion(self):
        c=self.case.copy();c['outgoing']={**c['outgoing'],'human_working_status':'FINAL_APPROVED'}
        with self.assertRaisesRegex(u.IntakeError,'OUTGOING_NOT_APPROVED'):u.validate_case(c)
    def test_case_cannot_swap_identity(self):
        c=json.loads(json.dumps(self.case));c['incoming']['sha256']=c['outgoing']['sha256']
        with self.assertRaisesRegex(u.IntakeError,'DUPLICATED'):u.validate_case(c)
    def test_render_opt_in_only(self):
        out=self.root/'inspection';r=u.run(self.casefile,self.saved,self.src,out,render=False)
        self.assertNotIn('rendered_edit',r)
        self.assertFalse((out/'edit').exists())
    def test_observer_profile_gap_is_explicit_not_clean_ready(self):
        profiles=self.root/'profiles';profiles.mkdir()
        (profiles/'unrelated.json').write_text(json.dumps({
            'schema':'director-scene-profile-v1','project_id':'unrelated',
            'video_name_prefix':'Director_H3_TEST_Shadow_UNAPPROVED'}))
        out=self.root/'inspection'
        result=u.run(self.casefile,self.saved,self.src,out,profiles_dir=profiles)
        self.assertEqual(result['safe_next_action'],'RENDER_REVIEW_ONLY_PROFILE_GAP')
        self.assertEqual(set(result['observer_profiles_missing_or_ambiguous']),{'outgoing','incoming'})
        for value in result['capture_state'].values():
            self.assertEqual(value['classification'],'REFUSED')
            self.assertEqual(value['reason'],'MISSING_OR_AMBIGUOUS_PROFILE')
        self.assertFalse(result['guard_blockers'])

    def test_guard_unknown_refusal_blocks_render_and_inspection_flags(self):
        profiles=self.root/'profiles';profiles.mkdir()
        state={'automatic_edit_authorized':False,'continuity_authorized':False,'generation_authorized':False,
               'queue':{'status':'IDLE_SNAPSHOT_ONLY'},'evidence_digest':'safe-test-digest',
               'job_inventory':[{'job_name':self.j(1).name,'readiness':'REFUSED_INPUT','classification':'REFUSED',
                                 'reason':'SOURCE_MISSING'},
                                {'job_name':self.j(2).name,'readiness':'AWAITING_OPERATOR_ACTION',
                                 'classification':'NO_V074_SUMMARY'}]}
        with patch.object(u.guard,'build',return_value=state):
            report=u.run(self.casefile,self.saved,self.src,self.root/'inspection',profiles_dir=profiles)
            self.assertEqual(report['safe_next_action'],'INSPECT_CAPTURE_GUARD_REFUSAL')
            self.assertIn('outgoing:SOURCE_MISSING',report['guard_blockers'])
            with self.assertRaisesRegex(u.IntakeError,'GUARD_BLOCKED_REVIEW_RENDER'):
                u.run(self.casefile,self.saved,self.src,self.root/'no_render',profiles_dir=profiles,render=True)
            self.assertFalse((self.root/'no_render').exists())

    def test_guard_unexplained_refusal_blocks_render(self):
        profiles=self.root/'profiles';profiles.mkdir()
        state={'automatic_edit_authorized':False,'continuity_authorized':False,'generation_authorized':False,
               'queue':{'status':'IDLE_SNAPSHOT_ONLY'},'evidence_digest':'safe-test-digest',
               'job_inventory':[{'job_name':self.j(1).name,'readiness':'REFUSED_INPUT','classification':'REFUSED'},
                                {'job_name':self.j(2).name,'readiness':'AWAITING_OPERATOR_ACTION',
                                 'classification':'NO_V074_SUMMARY'}]}
        with patch.object(u.guard,'build',return_value=state):
            with self.assertRaisesRegex(u.IntakeError,'UNEXPLAINED_GUARD_REFUSAL'):
                u.run(self.casefile,self.saved,self.src,self.root/'deny',profiles_dir=profiles,render=True)

    def test_failure_marker_always_fails_even_if_profile_missing(self):
        profiles=self.root/'profiles';profiles.mkdir()
        marker=self.saved/'dispatcher_v075'/'failures'/f'{1:024x}.json'
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({'version':v075.VERSION,'job_id':marker.stem,
           'job_sha256':v075.sha(self.j(1)),'reason':'worker failure',
           'automatic_retry':False,'no_edit_no_handoff_no_h3':True}))
        with self.assertRaisesRegex(u.IntakeError,'CAPTURE_FAILURE_MARKER'):
            u.run(self.casefile,self.saved,self.src,self.root/'deny',profiles_dir=profiles,render=True)

    def test_guard_busy_queue_blocks_render_before_worker(self):
        prof=self.root/'profiles';prof.mkdir()
        for i,slot in enumerate(('outgoing','incoming'),1):
            name=self.case[slot]['filename'].split('_Shadow_')[0]
            (prof/f'{i}.json').write_text(json.dumps({'schema':'director-scene-profile-v1','project_id':f'shot-{i}', 'video_name_prefix':name}))
        queue=self.root/'busy.json';queue.write_text(json.dumps({'queue_running':[1], 'queue_pending':[]}))
        # guard input is available through build(queue_json=...) outside of wrapper
        snap=u.guard.build(self.saved,self.src,prof,queue_json=queue)
        self.assertEqual(snap['queue']['status'],'BUSY')
        self.assertFalse(snap['automatic_edit_authorized'])

if __name__=='__main__':unittest.main()
