import copy,json,sys,unittest,subprocess, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import director_autoedit_v0733 as editor
O=ROOT/'media/Director_H3_Duo01_Shadow_UNAPPROVED_00001-audio.mp4'
I=ROOT/'media/Director_H3_Shot02_GrandpaAnswer_Shadow_UNAPPROVED_00001-audio.mp4'
CASE=json.loads((ROOT/'autoedit_case.json').read_text())
H=ROOT/'benchmark/Director_Hallway_Shots01-02_F42_WORKING_Approval.json'

class Validations(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.res=editor.select(O,I,CASE['outgoing']['sha256'],CASE['incoming']['sha256'],CASE)
 def check_refuse(self,key,mutation):
  c=copy.deepcopy(CASE);mutation(c)
  with self.assertRaises((ValueError,KeyError)):editor.select(O,I,c['outgoing']['sha256'],c['incoming']['sha256'],c)
 def test_selected_source_verified(self):
  self.assertEqual(self.res['selection']['incoming_entry_frame'],36)
  self.assertEqual(self.res['inputs']['outgoing']['sha256'],CASE['outgoing']['sha256'])
 def test_machine_decision_independent_of_benchmark(self):
  self.assertNotIn('benchmark',str(CASE).lower().replace('benchmark_not_in_case_by_design',''))
  b=editor.benchmark(self.res,H)
  self.assertEqual(b['human_approved_working_entry_frame'],42)
  self.assertEqual(b['delta_frames'],-6)
 def test_no_benchmark(self):self.assertEqual(editor.benchmark(self.res,None)['status'],'NOT_PROVIDED')
 def test_sound_references(self):
  self.assertEqual(self.res['audio']['incoming']['audio_track_count'],1)
  self.assertEqual(self.res['audio']['outgoing']['audio_track_count'],1)
 def test_no_production_authority(self):
  self.assertTrue(self.res['authorization']['review_only_auto_render'])
  for k,v in self.res['authorization'].items():
   if k!='review_only_auto_render':self.assertIs(v,False)
 def test_all_22_candidates_scored(self):self.assertEqual(len(self.res['candidates']),22)
 def test_score_range(self):
  self.assertGreaterEqual(self.res['selection']['technical_cost'],0)
  self.assertLessEqual(self.res['selection']['technical_cost'],1)
 def test_altered_source_hash(self):
  with self.assertRaises(ValueError):editor.exact(O,'0'*64)
 def test_changed_outgoing_auth(self):self.check_refuse('',lambda c:c['outgoing'].update(retain_all_frames=1))
 def test_bad_source_class(self):self.check_refuse('',lambda c:c['incoming'].update(source_class='AUTHENTIC_ORIGINAL'))
 def test_bad_candidate_policy_boolean(self):self.check_refuse('',lambda c:c['candidate_policy'].update(step=True))
 def test_bad_candidate_policy_range(self):self.check_refuse('',lambda c:c['candidate_policy'].update(stop_exclusive=120))
 def test_nonempty_cut_barrier_refused(self):self.check_refuse('',lambda c:c.update(internal_candidate_barriers_incoming=[53]))
 def test_case_injected_human_preference_refused(self):self.check_refuse('',lambda c:c.update(human_approved_entry_frame=42))
 def test_strict_clean_chain_bool(self):self.check_refuse('',lambda c:c.update(no_generated_video_visual_conditioning_for_h3=1))
 def test_missing_working_status(self):self.check_refuse('',lambda c:c['outgoing'].pop('human_working_status'))
 def test_entry_type(self):
  with self.assertRaises(ValueError):editor.render(O,I,True,Path('/mnt/data/should_never_be_written.mp4'))
 def test_normalized_constant(self):self.assertTrue(all(v==0 for v in editor.normalized([1,1,1])))
 def test_human_invalid_benchmark_refused(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'fake.json';fake=json.loads(H.read_text());fake['timeline'][1]['source_sha256']='0'*64;p.write_text(json.dumps(fake))
   with self.assertRaises(ValueError):editor.benchmark(self.res,p)

class EndToEnd(unittest.TestCase):
 def test_reproducible_complete_autorender(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'take'
   report=editor.run(ROOT/'autoedit_case.json',O,I,out,H)
   self.assertEqual(report['selection']['incoming_entry_frame'],36)
   self.assertEqual(report['render_validation']['frames'],212)
   self.assertEqual(report['render_validation']['audio_stream_count'],1)
   self.assertLess(max(report['render_validation']['source_correspondence_mad'].values()),10)
   mp4=out/'Director_AutoEdit_F36_REVIEW_ONLY.mp4'
   self.assertTrue(mp4.is_file())
   for fn,digest in json.loads((out/'SHA256_OUTPUTS.json').read_text())['files'].items():
    self.assertEqual(editor.sha(out/fn),digest)
   with self.assertRaises(FileExistsError):editor.run(ROOT/'autoedit_case.json',O,I,out,H)
   self.assertEqual(editor.sha(O),CASE['outgoing']['sha256'])
   self.assertEqual(editor.sha(I),CASE['incoming']['sha256'])

if __name__=='__main__':unittest.main()
