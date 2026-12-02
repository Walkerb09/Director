import copy,hashlib,json,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import director_lifecycle_v0727 as m

class LifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=ROOT/'reference'
        cls.plan=m.read_json(cls.base/'shot_plan_v0726.json')
        cls.unbound=m.read_json(cls.base/'lifecycle_index_unbound.json')
        cls.linked=m.read_json(cls.base/'lifecycle_index_demo_link.json')
        cls.rep=m.read_json(cls.base/'shot7_bridge_v0718.json')
    def i(self):return copy.deepcopy(self.unbound)
    def l(self):return copy.deepcopy(self.linked)
    def p(self):return copy.deepcopy(self.plan)
    def r(self):return copy.deepcopy(self.rep)
    def test_real_data_unbound(self):
        out=m.reconcile(self.p(),self.i(),self.base)
        self.assertEqual(out['planned_shots'],4)
        self.assertEqual(out['bound_observations'],0)
        self.assertEqual(len(out['unbound_observations']),2)
        self.assertEqual(out['next_unassociated_coverage_proposal'],out['shot_review_queue'][0]['shot_id'])
        self.assertFalse(out['authority']['h3_generation'])
        self.assertTrue(all(not v['accepted_shot'] for v in out['shot_review_queue']))
    def test_live_demo_binding_is_unverified(self):
        out=m.reconcile(self.p(),self.l(),self.base)
        self.assertEqual(out['bound_observations'],1)
        s=out['shot_review_queue'][1]
        self.assertEqual(s['association_status'],'REVIEW_PENDING_UNVERIFIED_ASSOCIATION')
        self.assertIsNone(s['approved_working_cut'])
        self.assertEqual(s['performance_assessment'],'NOT_VERIFIED')
        self.assertFalse(s['semantic_continuity_promoted'])
    def test_second_cut_barrier_preserved(self):
        out=m.reconcile(self.p(),self.i(),self.base)
        obs=next(x for x in out['unbound_observations'] if x['observation_id']=='shadow02_archive')
        self.assertEqual(obs['cut_candidate_frames'],[101])
    def test_historical_f66_not_final(self):
        out=m.reconcile(self.p(),self.l(),self.base)
        self.assertEqual(out['historical_working_cut'],{'shot':9,'entry_frame':66,'status':'HUMAN_WORKING_NOT_FINAL'})
    def test_no_media_into_h3(self):
        self.assertFalse(m.reconcile(self.p(),self.i(),self.base)['h3_visual_inputs_from_generated_media'])
    def test_wrong_plan_schema(self):
        p=self.p();p['schema']='unsafe'
        with self.assertRaises(m.Refuse):m.verify_plan(p)
    def test_wrong_plan_mode(self):
        p=self.p();p['mode']='PRODUCTION'
        with self.assertRaises(m.Refuse):m.verify_plan(p)
    def test_plan_execution_mutation(self):
        p=self.p();p['shots'][0]['h3_executable']=True
        with self.assertRaises(m.Refuse):m.verify_plan(p)
    def test_plan_generated_ref(self):
        p=self.p();p['shots'][0]['source_reference_ids_by_actor']['presenter']=['shot7_archive']
        with self.assertRaises(m.Refuse):m.verify_plan(p)
    def test_plan_seamless_framing_wrong(self):
        p=self.p();p['provenance_rule']='USE_GENERATED_FRAME'
        with self.assertRaises(m.Refuse):m.verify_plan(p)
    def test_plan_unverified_gesture(self):
        p=self.p();p['shots'][0]['observed_gesture']='HEAD_NOD'
        with self.assertRaises(m.Refuse):m.verify_plan(p)
    def test_plan_memory_permission(self):
        p=self.p();p['authority']['memory_mutation']=True
        with self.assertRaises(m.Refuse):m.verify_plan(p)
    def test_plan_working_final(self):
        p=self.p();p['historical_working_cut_preserved']['status']='FINAL'
        with self.assertRaises(m.Refuse):m.verify_plan(p)
    def test_bad_index_schema(self):
        i=self.i();i['schema']='wrong'
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_plan_hash_tampered(self):
        i=self.i();i['plan_sha256']='0'*64
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_report_hash_tampered(self):
        i=self.i();i['observations'][0]['report_sha256']='0'*64
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_video_changed_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t)
            for name in ['shot_plan_v0726.json','shot7_bridge_v0718.json']:
                (base/name).write_bytes((self.base/name).read_bytes())
            (base/'media').mkdir()
            (base/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4').write_bytes(b'fake')
            i={'schema':m.INDEX,'plan_path':'shot_plan_v0726.json','plan_sha256':m.hash_file(base/'shot_plan_v0726.json'),
               'observations':[dict(self.i()['observations'][0])],'bindings':[]}
            with self.assertRaisesRegex(m.Refuse,'BRIDGE_SOURCE_HASH_MISMATCH'):m.reconcile(self.p(),i,base)
    def test_authorized_edit_rejected(self):
        r=self.r();r['authorizations']['automatic_editing']=True
        with self.assertRaises(m.Refuse):m.verify_bridge(r,self.base/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4')
    def test_semantics_forged(self):
        r=self.r();r['semantics']['gesture']='ARM_EXTEND'
        with self.assertRaises(m.Refuse):m.verify_bridge(r,self.base/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4')
    def test_unchecked_cut_boundary(self):
        r=self.r();r['cut_barriers']['frames']=[101]
        with self.assertRaises(m.Refuse):m.verify_bridge(r,self.base/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4')
    def test_false_no_cut_claim(self):
        r=self.r();r['cut_barriers']['empty_list_does_not_prove_uncut_footage']=False
        with self.assertRaises(m.Refuse):m.verify_bridge(r,self.base/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4')
    def test_fake_source_eligibility(self):
        r=self.r();r['source']['h3_visual_reference_eligible']=True
        with self.assertRaises(m.Refuse):m.verify_bridge(r,self.base/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4')
    def test_legacy_bad_report_status(self):
        r=self.r();r['input_binding_status']='MATCHED_PRISTINE_INPUT'
        with self.assertRaises(m.Refuse):m.verify_bridge(r,self.base/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4')
    def test_binding_bad_status(self):
        i=self.l();i['bindings'][0]['association_status']='HUMAN_APPROVED'
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_binding_unknown_shot(self):
        i=self.l();i['bindings'][0]['shot_id']='unknown'
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_binding_unknown_observation(self):
        i=self.l();i['bindings'][0]['observation_id']='unknown'
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_duplicate_observation_to_two_shots(self):
        i=self.l();x=copy.deepcopy(i['bindings'][0]);x['shot_id']=self.p()['shots'][0]['shot_id'];i['bindings'].append(x)
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_duplicate_shot_to_two_observations(self):
        i=self.l();x=copy.deepcopy(i['bindings'][0]);x['observation_id']='shadow02_archive';i['bindings'].append(x)
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_dup_observation_id(self):
        i=self.i();i['observations'].append(copy.deepcopy(i['observations'][0]))
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_traversal_rejected(self):
        i=self.i();i['observations'][0]['report_path']='../shot7_bridge_v0718.json'
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_missing_source_rejected(self):
        i=self.i();i['observations'][0]['source_path']='not_real.mp4'
        with self.assertRaises(m.Refuse):m.reconcile(self.p(),i,self.base)
    def test_no_opaque_source_assertions(self):
        out=m.reconcile(self.p(),self.i(),self.base)
        self.assertFalse(out['source_authenticity_automatically_certified'])
    def test_html_escapes(self):
        report=m.reconcile(self.p(),self.i(),self.base)
        report['shot_review_queue'][0]['candidate_direction_not_executed']='<script>alert(1)</script>'
        page=m.render_page(report)
        self.assertNotIn('<script>',page)
        self.assertIn('&lt;script&gt;',page)
    def test_output_creation_and_overwrite_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/'outputs';r=m.create(self.base/'lifecycle_index_unbound.json',out)
            self.assertEqual(r['planned_shots'],4)
            self.assertTrue((out/'SHA256_OUTPUTS.json').exists())
            with self.assertRaises(FileExistsError):m.create(self.base/'lifecycle_index_unbound.json',out)
    def test_output_within_reference_forbidden(self):
        with self.assertRaises(m.Refuse):m.create(self.base/'lifecycle_index_unbound.json',self.base/'results_should_not_write')
    def test_wrong_plan_inline_even_with_valid_file(self):
        p=self.p();p['tone']='other'
        with self.assertRaises(m.Refuse):m.reconcile(p,self.i(),self.base)
    def test_coverage_direction_not_authorization(self):
        out=m.reconcile(self.p(),self.i(),self.base)
        self.assertFalse(out['authority']['h3_generation']);self.assertFalse(out['authority']['continuity_handoff'])
        self.assertTrue(all(x['candidate_direction_not_executed'] for x in out['shot_review_queue']))

if __name__=='__main__':unittest.main()
