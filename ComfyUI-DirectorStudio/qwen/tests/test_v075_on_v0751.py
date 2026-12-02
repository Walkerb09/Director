import contextlib, hashlib, importlib.util, io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
# V0.7.5 suite re-run unchanged against V0.7.5.1 (only the version string expectation differs)
spec=importlib.util.spec_from_file_location('v075',BASE/'director_idle_dispatcher_v0751.py')
m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)

class T(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'queue'
        for x in ['jobs','results']:(self.root/x).mkdir(parents=True)
        self.profs=Path(self.tmp.name)/'profiles';self.profs.mkdir()
        self.p=self.profs/'hallway.json'
        self.profile={'schema':'director-scene-profile-v1','project_id':'hallway-v1',
            'video_name_prefix':'Director_H3_TEST_','cast':[{'id':'PRESENTER','description':'woman with black hair'}],
            'model_id':'Qwen/Qwen3-VL-8B-Instruct'}
        self.p.write_text(json.dumps(self.profile))
        self.key='abcdefabcdefabcdefabcdef'
        self.job=self.root/'jobs'/(self.key+'.json')
        self.media='/workspace/ComfyUI/output/Director_H3_TEST_NEW-audio.mp4'
        self.job.write_text(json.dumps({'version':'director-saved-shot-capture-0.6.6',
          'phase':'PENDING_SHADOW_OBSERVATION','job_id':self.key,'source_video_path':self.media,
          'automatic_editing_authorized':False,'continuity_handoff_authorized':False,
          'director_memory_changed':False,'generated_footage_for_H3_visual_conditioning':False,
          'observation_authority':'NONE'}))

    def candidates(self,**kw):return m.job_candidates(self.root,m.profile_inventory(self.profs),**kw)
    def test_version(self):self.assertEqual(m.VERSION,'director-idle-postshot-dispatcher-0.7.5.1')
    def test_profiles(self):self.assertEqual(len(m.profile_inventory(self.profs)),1)
    def test_no_profiles(self):self.p.unlink();self.assertRaises(ValueError,m.profile_inventory,self.profs)
    def test_profile_symlink(self):
        self.p.rename(self.profs/'actual.txt');self.p.symlink_to('actual.txt')
        self.assertRaises(ValueError,m.profile_inventory,self.profs)
    def test_duplicate_prefix(self):
        q=dict(self.profile);q['project_id']='another';(self.profs/'other.json').write_text(json.dumps(q))
        self.assertRaises(ValueError,m.profile_inventory,self.profs)
    def test_profile_unsafe_prefix(self):
        self.profile['video_name_prefix']='../../';self.p.write_text(json.dumps(self.profile))
        self.assertRaises(ValueError,m.profile_inventory,self.profs)
    def test_candidate(self):
        j,skip=self.candidates();self.assertEqual([x['job_id'] for x in j],[self.key]);self.assertFalse(skip)
    def test_completed_skipped(self):
        d=self.root/'results'/self.key;d.mkdir();(d/'director_postshot_v074.json').write_text('{}')
        j,s=self.candidates();self.assertFalse(j);self.assertEqual(s[0][1],'V074_SUMMARY_EXISTS')
    def test_wrong_profile_not_auto_assigned(self):
        d=json.loads(self.job.read_text());d['source_video_path']='/workspace/ComfyUI/output/Elsewhere.mp4';self.job.write_text(json.dumps(d))
        j,s=self.candidates();self.assertFalse(j);self.assertEqual(s[0][1],'NO_EXPLICIT_CAST_PROFILE')
    def test_unsafe_job(self):
        d=json.loads(self.job.read_text());d['automatic_editing_authorized']=True;self.job.write_text(json.dumps(d))
        j,s=self.candidates();self.assertFalse(j);self.assertIn('INVALID_CAPTURE_RECORD',s[0][1])
    def test_job_symlink(self):
        self.job.rename(self.root/'job.txt');self.job.symlink_to('../job.txt')
        j,s=self.candidates();self.assertFalse(j);self.assertEqual(s[0][1],'UNSAFE_JOB_NAME')
    def test_unsafe_result_symlink(self):
        (self.root/'results'/self.key).symlink_to(self.root/'jobs',target_is_directory=True)
        j,s=self.candidates();self.assertFalse(j);self.assertIn('INVALID_CAPTURE_RECORD',s[0][1])
    def test_failed_marker_skip(self):
        j,_=self.candidates();m.write_failure(self.root/'dispatcher_v075'/'failures',j[0],'MOCK')
        j,s=self.candidates();self.assertFalse(j);self.assertEqual(s[0][1],'PREVIOUS_FAILURE_REQUIRES_OPERATOR_RETRY')
        j,s=self.candidates(retry_failed=True);self.assertEqual(len(j),1)
    def test_failure_file_no_overwrite(self):
        j,_=self.candidates();p=m.write_failure(self.root/'dispatcher_v075'/'failures',j[0],'MOCK')
        b=p.read_bytes();m.write_failure(self.root/'dispatcher_v075'/'failures',j[0],'LATER')
        self.assertEqual(p.read_bytes(),b)
    def test_lock_exclusion(self):
        a=m.acquire_lock(self.root)
        try:self.assertRaises(RuntimeError,m.acquire_lock,self.root)
        finally:a.close()
        b=m.acquire_lock(self.root);b.close()
    def test_idle_true(self):self.assertTrue(m.queue_idle(lambda:{'queue_pending':[],'queue_running':[]}))
    def test_busy_pending(self):self.assertFalse(m.queue_idle(lambda:{'queue_pending':[1],'queue_running':[]}))
    def test_busy_running(self):self.assertFalse(m.queue_idle(lambda:{'queue_pending':[],'queue_running':[1]}))
    def test_queue_unknown_schema(self):self.assertRaises(RuntimeError,m.queue_idle,lambda:{'queue_pending':[]})
    def test_queue_network_failure(self):
        def fail():raise ConnectionError('offline')
        self.assertRaises(RuntimeError,m.queue_idle,fail)
    def test_idle_grace_busy_on_second_probe(self):
        states=iter([{'queue_pending':[],'queue_running':[]},{'queue_pending':[1],'queue_running':[]}])
        self.assertFalse(m.idle_grace(2,lambda:next(states),lambda n:None))
    def test_idle_grace_both_clear(self):
        states=iter([{'queue_pending':[],'queue_running':[]},{'queue_pending':[],'queue_running':[]}])
        self.assertTrue(m.idle_grace(2,lambda:next(states),lambda n:None))
    def test_summary_safety_fields(self):
        self.assertIn('automatic_editing_authorized',m.SAFETY)
        self.assertIn('generated_footage_for_H3_visual_conditioning',m.SAFETY)
    def test_clean_chain_never_handles_images(self):
        s=(BASE/'director_idle_dispatcher_v0751.py').read_text()
        self.assertNotIn('ref_images',s)
        self.assertNotIn('h3.visual',s.lower())
    def test_dispatch_busy_no_process(self):
        j,_=self.candidates();runner=BASE/'director_idle_dispatcher_v0751.py'
        with patch.object(m.subprocess,'Popen',side_effect=AssertionError('must not launch')):
            out=m.dispatch_one(j[0],root=self.root,v074=runner,fetch=lambda:{'queue_running':[],'queue_pending':[1]},sleeper=lambda x:None)
        self.assertEqual(out,'DEFERRED')
    def test_dispatch_changed_job_hash_refused(self):
        j,_=self.candidates();self.job.write_text(self.job.read_text()+' ')
        with patch.object(m.subprocess,'Popen',side_effect=AssertionError('must not launch')):
            self.assertRaises(RuntimeError,m.dispatch_one,j[0],root=self.root,v074=BASE/'director_idle_dispatcher_v0751.py',fetch=lambda:{'queue_running':[],'queue_pending':[]},sleeper=lambda x:None)
    def test_supervised_completed(self):
        class Proc:
            def poll(self):return 0
        self.assertEqual(m.supervised(Proc(),lambda:{'queue_running':[],'queue_pending':[]},sleeper=lambda x:None),'COMPLETE')
    def test_supervised_failure(self):
        class Proc:
            def poll(self):return 3
        self.assertEqual(m.supervised(Proc(),lambda:{'queue_running':[],'queue_pending':[]},sleeper=lambda x:None),'FAILED')
    def test_supervised_preempt(self):
        class Proc:
            def poll(self):return None
        p=Proc()
        with patch.object(m,'kill_group') as k:
            result=m.supervised(p,lambda:{'queue_running':[1],'queue_pending':[]},sleeper=lambda x:None)
        self.assertEqual(result,'PREEMPTED_OR_QUEUE_UNAVAILABLE');k.assert_called_once()
    def test_supervised_queue_disconnected_preempts(self):
        class Proc:
            def poll(self):return None
        with patch.object(m,'kill_group') as k:
            out=m.supervised(Proc(),lambda: (_ for _ in ()).throw(ConnectionError('offline')),sleeper=lambda x:None)
        self.assertEqual(out,'PREEMPTED_OR_QUEUE_UNAVAILABLE');k.assert_called_once()
    def test_dry_run_cli_no_writes(self):
        p=subprocess.run([sys.executable,str(BASE/'director_idle_dispatcher_v0751.py'),
             '--root',str(self.root),'--profiles-dir',str(self.profs)],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('V075_DRY_RUN_ONLY_NO_GPU_NO_WRITES',p.stdout)
        self.assertFalse((self.root/'dispatcher_v075').exists())
    def test_run_without_explicit_once_rejected(self):
        p=subprocess.run([sys.executable,str(BASE/'director_idle_dispatcher_v0751.py'),'--run',
            '--root',str(self.root),'--profiles-dir',str(self.profs)],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
    def test_watch_requires_run(self):
        p=subprocess.run([sys.executable,str(BASE/'director_idle_dispatcher_v0751.py'),'--watch',
            '--root',str(self.root),'--profiles-dir',str(self.profs)],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
    def test_watch_manual_retry_forbidden(self):
        p=subprocess.run([sys.executable,str(BASE/'director_idle_dispatcher_v0751.py'),'--watch','--run','--retry-failed',
            '--root',str(self.root),'--profiles-dir',str(self.profs)],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn('one-shot only',p.stderr)
    def test_preemption_real_subprocess_group(self):
        import time
        # Spawn a real isolated child and force queue-busy on first observation.
        proc=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],start_new_session=True,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with patch.object(m,'kill_group',wraps=m.kill_group) as wrapped:
                status=m.supervised(proc,lambda:{'queue_running':[1],'queue_pending':[]},sleeper=lambda s:time.sleep(.01))
            self.assertEqual(status,'PREEMPTED_OR_QUEUE_UNAVAILABLE')
            self.assertIsNotNone(proc.poll())
            wrapped.assert_called_once()
        finally:
            if proc.poll() is None:m.kill_group(proc)
    def test_end_to_end_one_job_mock_v074(self):
        # Fake reviewer writes the expected *shadow only* result. No GPU or web access.
        job,_=self.candidates();runner=Path(self.tmp.name)/'fake_review.py'
        runner.write_text("""import argparse,hashlib,json
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--job-id');p.add_argument('--profile');p.add_argument('--root');p.add_argument('--run',action='store_true')
a=p.parse_args()
job=Path(a.root)/'jobs'/(a.job_id+'.json');profile=Path(a.profile)
sha=lambda x: hashlib.sha256(x.read_bytes()).hexdigest()
d={'job_id':a.job_id,'job_sha256':sha(job),'profile_sha256':sha(profile),
'automatic_editing_authorized':False,'continuity_handoff_authorized':False,
'h3_visual_conditioning':False,'human_review_required':True,'scene_dna_verified':False}
out=Path(a.root)/'results'/a.job_id;out.mkdir(exist_ok=True)
(out/'director_postshot_v074.json').write_text(json.dumps(d))
""")
        out=m.dispatch_one(job[0],root=self.root,v074=runner,
            fetch=lambda:{'queue_running':[],'queue_pending':[]},grace=2,poll=1,sleeper=lambda t:__import__('time').sleep(.01))
        self.assertEqual(out,'COMPLETE')
        j,skip=self.candidates();self.assertEqual(j,[]);self.assertEqual(skip[0][1],'V074_SUMMARY_EXISTS')
        self.assertEqual(len(list((self.root/'dispatcher_v075'/'logs').glob('*.log'))),1)
        self.assertFalse((self.root/'dispatcher_v075'/'failures').exists())
    def test_ctrl_c_kills_own_worker(self):
        import time
        job,_=self.candidates()
        runner=Path(self.tmp.name)/'fake_v074.py'
        runner.write_text('import time;time.sleep(60)')
        events=[{'queue_running':[],'queue_pending':[]}]*2
        # Simulate interrupt inside supervision with child in a separate process group.
        launched=[]
        orig=m.subprocess.Popen
        def popen(*args,**kwargs):
            p=orig(*args,**kwargs);launched.append(p);return p
        with patch.object(m.subprocess,'Popen',side_effect=popen):
            with patch.object(m,'supervised',side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    m.dispatch_one(job[0],root=self.root,v074=runner,
                        fetch=lambda:{'queue_running':[],'queue_pending':[]},
                        grace=2,poll=1,sleeper=lambda s:None)
        self.assertEqual(len(launched),1)
        self.assertIsNotNone(launched[0].poll())
    def test_failure_marker_stale_does_not_suppress_new_data(self):
        j,_=self.candidates();m.write_failure(self.root/'dispatcher_v075'/'failures',j[0],'MOCK')
        self.job.write_text(self.job.read_text()+' ')
        j,s=self.candidates();self.assertEqual(len(j),1)

if __name__=='__main__':unittest.main()
