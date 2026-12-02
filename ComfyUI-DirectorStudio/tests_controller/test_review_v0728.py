import copy, hashlib, json, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import director_review_v0728 as m

class ReviewTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.base=ROOT/'reference'
  cls.idx=m.old.read_json(cls.base/'review_index_simulated.json')
  cls.empty=m.old.read_json(cls.base/'review_index_unreviewed.json')
  cls.review=m.old.read_json(cls.base/'SIMULATED_REVIEW_NOT_HUMAN.json')
  cls.plan=m.old.read_json(cls.base/'shot_plan_v0726.json')
  cls.lifecycle=m.old.read_json(cls.base/'lifecycle_index_demo_link.json')
  cls.obs=m.old.verify_bridge(m.old.read_json(cls.base/'shot7_bridge_v0718.json'),cls.base/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4')
  cls.obs['report_sha256']=cls.review['report_sha256']
 def r(self):return copy.deepcopy(self.review)
 def i(self):return copy.deepcopy(self.idx)
 def validate(self,r):return m.validate_review(r,plan_hash=self.lifecycle['plan_sha256'],index_hash=self.idx['lifecycle_index_sha256'],link=(r.get('shot_id'),r.get('observation_id')),obs=self.obs,source_type=self.obs['source_class'])
 def test_real_archived_no_review(self):
  report=m.reconcile(self.empty,self.base)
  self.assertEqual(report['review_records_count'],0)
  self.assertEqual(report['reviewed_working_claims_not_authenticated'],0)
  self.assertEqual(report['historical_working_cut'],{'shot':9,'entry_frame':66,'status':'HUMAN_WORKING_NOT_FINAL'})
  self.assertFalse(report['automation']['continuity_handoff'])
 def test_fixture_is_never_actual_human_approval(self):
  report=m.reconcile(self.i(),self.base)
  self.assertEqual(report['review_records_count'],1)
  card=report['review_records'][0]
  self.assertTrue(card['review_fixture'])
  self.assertEqual(card['working_selection_status'],'SIMULATED_TEST_ONLY_NOT_AN_ACTUAL_APPROVAL')
  self.assertIsNone(card['next_shot_semantic_candidate'])
  self.assertEqual(card['target_next_shot'],'hallway_candid_interview-p03')
  self.assertFalse(card['accepted_final_film_shot'])
 def test_human_attestation_creates_only_candidate_text(self):
  r=self.r();r['reviewer_claim']='HUMAN_DECLARED_UNAUTHENTICATED'
  r['facts']['last_visible_action']={'status':'OBSERVED_BY_REVIEWER','text':'A reviewer reports a conversational head turn.'}
  result=self.validate(r)
  self.assertFalse(result['fixture'])
  self.assertEqual(result['facts']['last_visible_action'],'A reviewer reports a conversational head turn.')
  self.assertTrue(result['reviewer_claim_unverified'])
 def test_end_to_end_mock_human_declared_only_text_candidate(self):
  # Uses a temporary copied archive. Not a real person's approval of Shot 7.
  with tempfile.TemporaryDirectory() as t:
   base=Path(t)
   for f in self.base.rglob('*'):
    if f.is_file():
     to=base/f.relative_to(self.base);to.parent.mkdir(parents=True,exist_ok=True);to.write_bytes(f.read_bytes())
   r=self.r();r['reviewer_claim']='HUMAN_DECLARED_UNAUTHENTICATED'
   r['facts']['ending_facing']={'status':'OBSERVED_BY_REVIEWER','text':'SIMULATED: subject looks toward camera'}
   (base/'SIMULATED_REVIEW_NOT_HUMAN.json').write_text(json.dumps(r))
   i=self.i();i['reviews'][0]['review_sha256']=m.old.hash_file(base/'SIMULATED_REVIEW_NOT_HUMAN.json')
   out=m.reconcile(i,base)
   card=out['review_records'][0]
   self.assertEqual(card['working_selection_status'],'HUMAN_DECLARED_WORKING_NOT_FINAL_UNAUTHENTICATED')
   candidate=card['next_shot_semantic_candidate']
   self.assertEqual(candidate['suggested_facts']['ending_facing']['reviewed_text'],'SIMULATED: subject looks toward camera')
   self.assertEqual(candidate['suggested_facts']['prop_state']['evidence'],'UNKNOWN')
   self.assertTrue(candidate['source_video_not_visual_conditioning'])
   self.assertFalse(card['automatic_scene_dna_or_handoff_authorized'])
   self.assertFalse(card['accepted_final_film_shot'])
   self.assertTrue(all(v is False for v in out['automation'].values()))
   self.assertTrue(out['reviewer_identity_unverified'])
 def test_reject_report_source_mismatch(self):
  r=self.r();r['source_sha256']='0'*64
  with self.assertRaisesRegex(m.Refuse,'REVIEW_SOURCE_REPORT_MISMATCH'):self.validate(r)
 def test_reject_report_hash_mismatch(self):
  r=self.r();r['report_sha256']='0'*64
  with self.assertRaisesRegex(m.Refuse,'REVIEW_SOURCE_REPORT_MISMATCH'):self.validate(r)
 def test_reject_plan_mismatch(self):
  r=self.r();r['plan_sha256']='0'*64
  with self.assertRaisesRegex(m.Refuse,'REVIEW_PLAN_OR_INDEX_MISMATCH'):self.validate(r)
 def test_reject_index_mismatch(self):
  r=self.r();r['lifecycle_index_sha256']='0'*64
  with self.assertRaisesRegex(m.Refuse,'REVIEW_PLAN_OR_INDEX_MISMATCH'):self.validate(r)
 def test_unknown_review_schema(self):
  r=self.r();r['schema']='unsafe'
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_extra_field_rejected(self):
  r=self.r();r['h3_prompt']='Use generated image'
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_bad_review_method(self):
  r=self.r();r['review_method']='MODEL_GUESSED'
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_missing_membership_for_accept(self):
  r=self.r();r['shot_membership_assertion']='NOT_ESTABLISHED'
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_wrong_scope_rejected(self):
  r=self.r();r['scope']='FINAL'
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_approval_authority_rejected(self):
  r=self.r();r['authority']['h3_generation']=True
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_memory_update_rejected(self):
  r=self.r();r['authority']['memory_mutation']=True
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_unknown_is_null_not_falsely_absent(self):
  r=self.r();r['facts']['prop_state']={'status':'UNKNOWN','text':'No microphone'}
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_no_claim_on_nonaccepted(self):
  r=self.r();r['decision']='NEEDS_MORE_REVIEW';r['facts']['ending_positions']={'status':'OBSERVED_BY_REVIEWER','text':'Position'}
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_rejection_without_facts_allowed(self):
  r=self.r();r['decision']='REJECT_WORKING';self.assertEqual(self.validate(r)['decision'],'REJECT_WORKING')
 def test_frame_range_limits(self):
  for rng in ([42,42],[-1,4],[10,106],[80,79],[3,4,5],[True,5],['4',8]):
   with self.subTest(rng=rng):
    r=self.r();r['selected_frame_range']=rng
    with self.assertRaises(m.Refuse):self.validate(r)
 def test_cut_barrier(self):
  cuts=[101]
  with self.assertRaisesRegex(m.Refuse,'CROSS_CUT_REVIEW_FORBIDDEN'):m._frame_range([90,120],124,cuts)
  self.assertEqual(m._frame_range([101,123],124,cuts),(101,123))
  self.assertEqual(m._frame_range([0,100],124,cuts),(0,100))
 def test_no_bad_authorized_provenance(self):
  r=self.r()
  with self.assertRaises(m.Refuse):m.validate_review(r,plan_hash=self.lifecycle['plan_sha256'],index_hash=self.idx['lifecycle_index_sha256'],link=(r['shot_id'],r['observation_id']),obs=self.obs,source_type='AUTHENTIC_ORIGINAL')
 def test_html_escapes_text(self):
  rep=m.reconcile(self.i(),self.base)
  rep['review_records'][0]['shot_id']='<img src=x onerror=alert(1)>'
  self.assertIn('&lt;img',m.render(rep));self.assertNotIn('<img src=',m.render(rep))
 def test_reviews_from_wrong_lifecycle_index_fail(self):
  i=self.i();i['lifecycle_index_sha256']='0'*64
  with self.assertRaisesRegex(m.Refuse,'LIFECYCLE_INDEX_BYTES_CHANGED'):m.reconcile(i,self.base)
 def test_review_file_modified_refused(self):
  i=self.i();i['reviews'][0]['review_sha256']='0'*64
  with self.assertRaisesRegex(m.Refuse,'REVIEW_HASH_MISMATCH'):m.reconcile(i,self.base)
 def test_unbound_review_refused(self):
  with tempfile.TemporaryDirectory() as t:
   base=Path(t)
   for f in self.base.rglob('*'):
    if f.is_file():
     to=base/f.relative_to(self.base);to.parent.mkdir(parents=True,exist_ok=True);to.write_bytes(f.read_bytes())
   r=self.r();r['shot_id']='hallway_candid_interview-p01'
   (base/'SIMULATED_REVIEW_NOT_HUMAN.json').write_text(json.dumps(r))
   i=self.i();i['reviews'][0]['review_sha256']=m.old.hash_file(base/'SIMULATED_REVIEW_NOT_HUMAN.json')
   with self.assertRaisesRegex(m.Refuse,'UNBOUND_REVIEW_CANNOT_ACCEPT'):m.reconcile(i,base)
 def test_duplicate_review_entries_refused(self):
  i=self.i();i['reviews'].append(copy.deepcopy(i['reviews'][0]))
  with self.assertRaises(m.Refuse):m.reconcile(i,self.base)
 def test_path_traversal_refused(self):
  i=self.i();i['reviews'][0]['review_path']='../../README.md'
  with self.assertRaises(m.Refuse):m.reconcile(i,self.base)
 def test_invalid_reviewer_label(self):
  r=self.r();r['reviewer_label']='unsafe\nlabel'
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_bad_fact_status(self):
  r=self.r();r['facts']['last_visible_action']['status']='CERTIFIED'
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_empty_observed_fact(self):
  r=self.r();r['facts']['last_visible_action']={'status':'OBSERVED_BY_REVIEWER','text':''}
  with self.assertRaises(m.Refuse):self.validate(r)
 def test_untrusted_tool_injection_is_escaped(self):
  rep=m.reconcile(self.i(),self.base)
  rep['review_records'][0]['working_selection_status']='<script>inject()</script>'
  self.assertNotIn('<script>',m.render(rep))
 def test_output_fresh_and_overwrite_guard(self):
  with tempfile.TemporaryDirectory() as t:
   out=Path(t)/'shadow'
   r=m.create(self.base/'review_index_simulated.json',out)
   self.assertFalse(r['automation']['production_approval'])
   self.assertTrue((out/'SHA256_OUTPUTS.json').exists())
   with self.assertRaises(FileExistsError):m.create(self.base/'review_index_simulated.json',out)
 def test_output_inside_reference_guard(self):
  with self.assertRaises(m.Refuse):m.create(self.base/'review_index_unreviewed.json',self.base/'some_unwanted_output')
 def test_safety_flags_always_false(self):
  report=m.reconcile(self.i(),self.base)
  self.assertTrue(all(x is False for x in report['automation'].values()))
  self.assertTrue(report['no_generated_visual_inputs_to_h3'])
 def test_review_index_more_than_32_rejected(self):
  i=self.i();i['reviews']=i['reviews']*33
  with self.assertRaises(m.Refuse):m.reconcile(i,self.base)

if __name__=='__main__':unittest.main()
