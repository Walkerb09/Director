"""Focused regression tests for V0.7.30 read-only controller preflight."""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import director_preflight_v0730 as d
import director_controller_v0729 as previous
import director_lifecycle_v0727 as lifecycle
REF=ROOT/'reference'


def make_variation(root,review_claim='TEST_FIXTURE',decision='ACCEPT_WORKING',text=None):
    target=root/'reference'
    shutil.copytree(REF,target)
    review_path=target/'SIMULATED_REVIEW_NOT_HUMAN.json'
    record=lifecycle.read_json(review_path)
    record['reviewer_claim']=review_claim
    record['decision']=decision
    if decision!='ACCEPT_WORKING':
        record['shot_membership_assertion']='NOT_ESTABLISHED'
    if text is not None:record['facts']['last_visible_action']={'status':'OBSERVED_BY_REVIEWER','text':text}
    review_path.write_text(json.dumps(record,sort_keys=True,indent=2)+'\n')
    index_path=target/'review_index_simulated.json'
    idx=lifecycle.read_json(index_path)
    idx['reviews'][0]['review_sha256']=lifecycle.hash_file(review_path)
    index_path.write_text(json.dumps(idx,sort_keys=True,indent=2)+'\n')
    return index_path


class DirectorPreflightTests(unittest.TestCase):
    def test_review_existing_footage_is_first(self):
        r=d.build(REF/'review_index_unreviewed.json')
        self.assertEqual(r['first_review_task']['shot_id'],'hallway_candid_interview-p02')
        self.assertEqual(r['first_review_task']['inspection_priority'],1)
        self.assertEqual(r['first_review_task']['next_step'],'VERIFY_MEMBERSHIP_AND_REVIEW_FOOTAGE')
        self.assertEqual(r['first_review_task']['linked_observation_id'],'shot7_archive')
        self.assertEqual(r['first_review_task']['priority_class'],'INSPECT_EXISTING_EVIDENCE')

    def test_narrative_order_is_not_modified(self):
        r=d.build(REF/'review_index_unreviewed.json')
        self.assertEqual(r['ordered_narrative_shots'],[f'hallway_candid_interview-p{i:02d}' for i in range(1,5)])
        self.assertEqual([x['narrative_order'] for x in r['work_queue']],[2,1,3,4])
        self.assertIn('NOT_FILM_OR_GENERATION_ORDER',r['work_queue_order'])

    def test_no_permission_became_true(self):
        for name in ('review_index_unreviewed.json','review_index_simulated.json'):
            rep=d.build(REF/name)
            self.assertTrue(all(v is False for v in rep['gates'].values()))
            self.assertTrue(rep['not_executable'])
            self.assertTrue(all(item['automatic_action_allowed'] is False for item in rep['work_queue']))
            self.assertTrue(all(item['generated_footage_as_h3_visual_input'] is False for item in rep['work_queue']))

    def test_reviewed_simulation_still_blocked(self):
        r=d.build(REF/'review_index_simulated.json')
        card=r['first_review_task']
        self.assertEqual(card['status'],'TEST_FIXTURE_NOT_ACCEPTANCE')
        self.assertIn('SIMULATED_REVIEW_NOT_AUTHENTIC_APPROVAL',card['blockers'])
        self.assertFalse(card['continuity_text_candidate_present_but_untrusted'])

    def test_production_authentication_missing(self):
        r=d.build(REF/'review_index_unreviewed.json')
        for flag in ('reviewer_authentication_implemented','shot_membership_verified','production_integration_authorized','live_h3_capture_test_completed','original_source_authenticity_runtime_confirmed','atomic_gpu_admission_lock_implemented'):
            self.assertFalse(r['gates'][flag])

    def test_original_footage_is_not_h3_input(self):
        self.assertIn('AUTHENTIC_ORIGINALS',d.build(REF/'review_index_unreviewed.json')['visual_input_policy'])
        r=d.build(REF/'review_index_unreviewed.json')
        self.assertTrue(all(not x['generated_footage_as_h3_visual_input'] for x in r['work_queue']))

    def test_unbound_cut_barriers_represented(self):
        r=d.build(REF/'review_index_unreviewed.json')
        self.assertEqual(r['provenance_only_unbound_observations'][0]['cut_candidate_frames'],[101])
        self.assertTrue(r['work_queue'][0]['cut_barriers_not_editorial_intent'])

    def test_deterministic_replay(self):
        a=d.build(REF/'review_index_unreviewed.json')
        b=d.build(REF/'review_index_unreviewed.json')
        self.assertEqual(d.digest_json(a),d.digest_json(b))
        self.assertEqual(a['validated_controller_digest'],d.digest_json(previous.build(REF/'review_index_unreviewed.json')))

    def test_diff_against_same_snapshot_empty(self):
        r=d.build(REF/'review_index_unreviewed.json',REF/'review_index_unreviewed.json')
        self.assertEqual(r['state_changes'],[])
        self.assertEqual(r['previous_review_index_sha256'],lifecycle.hash_file(REF/'review_index_unreviewed.json'))

    def test_verified_diff_recognizes_fixture_not_authority(self):
        r=d.build(REF/'review_index_simulated.json',REF/'review_index_unreviewed.json')
        self.assertEqual(len(r['state_changes']),1)
        item=r['state_changes'][0]
        self.assertEqual(item['old_state'],'FOOTAGE_LINK_UNVERIFIED')
        self.assertEqual(item['new_state'],'TEST_FIXTURE_NOT_ACCEPTANCE')
        self.assertFalse(item['authority_gained'])
        self.assertFalse(r['gates']['continuity_promoted'])

    def test_human_declared_unverified_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            path=make_variation(Path(td),review_claim='HUMAN_DECLARED_UNAUTHENTICATED',text='Turns toward nearby person')
            r=d.build(path)
            card=r['work_queue'][0]
            self.assertEqual(card['status'],'HUMAN_CLAIM_WORKING_NOT_AUTHENTICATED')
            self.assertTrue(card['continuity_text_candidate_present_but_untrusted'])
            self.assertIn('REVIEWER_IDENTITY_NOT_AUTHENTICATED',card['blockers'])
            self.assertFalse(r['gates']['continuity_promoted'])

    def test_unresolved_review_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            path=make_variation(Path(td),review_claim='HUMAN_DECLARED_UNAUTHENTICATED',decision='NEEDS_MORE_REVIEW')
            r=d.build(path)
            self.assertEqual(r['work_queue'][0]['status'],'REVIEW_UNRESOLVED')
            self.assertIn('PERFORMANCE_REVIEW_UNRESOLVED',r['work_queue'][0]['blockers'])

    def test_rejected_review_is_not_truth(self):
        with tempfile.TemporaryDirectory() as td:
            path=make_variation(Path(td),review_claim='HUMAN_DECLARED_UNAUTHENTICATED',decision='REJECT_WORKING')
            r=d.build(path)
            self.assertEqual(r['work_queue'][0]['status'],'REVIEWER_REJECTED_WORKING')
            self.assertIn('REVIEWER_DECLARED_REJECTION_NOT_OBJECTIVE_GROUND_TRUTH',r['work_queue'][0]['blockers'])

    def test_wrong_source_video_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            file=root/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4'
            with file.open('ab') as f:f.write(b'CORRUPTED')
            with self.assertRaises(lifecycle.Refuse):d.build(root/'review_index_unreviewed.json')

    def test_review_hash_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            file=root/'SIMULATED_REVIEW_NOT_HUMAN.json'
            with file.open('ab') as f:f.write(b'X')
            with self.assertRaises(lifecycle.Refuse):d.build(root/'review_index_simulated.json')

    def test_index_hash_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            ix=root/'review_index_unreviewed.json';rec=lifecycle.read_json(ix)
            rec['lifecycle_index_sha256']='a'*64
            ix.write_text(json.dumps(rec))
            with self.assertRaises(lifecycle.Refuse):d.build(ix)

    def test_previous_snapshot_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            file=root/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4'
            with file.open('ab') as f:f.write(b'X')
            with self.assertRaises(lifecycle.Refuse):d.build(REF/'review_index_unreviewed.json',root/'review_index_simulated.json')

    def test_unrelated_scene_rejected_in_diff(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        b=copy.deepcopy(a);b['scene_id']='OTHER_SCENE'
        with self.assertRaises(lifecycle.Refuse):d.validate_snapshot_pair(a,b)

    def test_changed_plan_rejected_in_diff(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        b=copy.deepcopy(a);b['source_plan_sha256']='a'*64
        with self.assertRaises(lifecycle.Refuse):d.validate_snapshot_pair(a,b)

    def test_changed_cut_provenance_rejected_in_diff(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        b=copy.deepcopy(a);b['historical_working_cut']['entry_frame']=12
        with self.assertRaises(lifecycle.Refuse):d.validate_snapshot_pair(a,b)

    def test_changed_narrative_order_rejected_in_diff(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        b=copy.deepcopy(a);b['shots'].reverse()
        with self.assertRaises(lifecycle.Refuse):d.validate_snapshot_pair(a,b)

    def test_plan_original_asset_mutation_rejected_in_diff(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        b=copy.deepcopy(a);b['original_reference_declarations_runtime_verification_still_required'][0]['sha256']='1'*64
        with self.assertRaises(lifecycle.Refuse):d.validate_snapshot_pair(a,b)

    def test_assert_safe_rejects_working_cut_final(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        a['shots'][0]['working_cut_finalized']=True
        with self.assertRaises(lifecycle.Refuse):d.assert_safe(a)

    def test_assert_safe_rejects_bad_reference_mode(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        a['generated_footage_is_observation_only_not_h3_conditioning']=False
        with self.assertRaises(lifecycle.Refuse):d.assert_safe(a)

    def test_assert_safe_rejects_production_authority(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        a['authorizations']['h3_execution']=True
        with self.assertRaises(lifecycle.Refuse):d.assert_safe(a)

    def test_assert_safe_rejects_unauthenticated_actor_as_truth(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        a['shots'][0]['performance_truth_certified']=True
        with self.assertRaises(lifecycle.Refuse):d.assert_safe(a)

    def test_assert_safe_rejects_candidate_on_empty_shot(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        a['shots'][0]['text_only_next_shot_candidate']={'scope':'FAKE'}
        with self.assertRaises(lifecycle.Refuse):d.assert_safe(a)

    def test_no_global_authority_aliasing_between_controller_builds(self):
        a=previous.build(REF/'review_index_unreviewed.json')
        a['authorizations']['h3_execution']=True
        b=previous.build(REF/'review_index_unreviewed.json')
        self.assertFalse(b['authorizations']['h3_execution'])
        self.assertFalse(previous.NO_AUTH['h3_execution'])

    def test_html_escapes_untrusted_content(self):
        a=d.build(REF/'review_index_unreviewed.json')
        a['work_queue'][0]['shot_id']='<script>alert(1)</script>'
        html=d.render(a)
        self.assertNotIn('<script>',html)
        self.assertIn('&lt;script&gt;',html)

    def test_create_results_and_hashes(self):
        with tempfile.TemporaryDirectory() as td:
            target=Path(td)/'result'
            r=d.create(REF/'review_index_unreviewed.json',target)
            self.assertEqual(r['shot_count'],4)
            m=lifecycle.read_json(target/'SHA256_OUTPUTS.json')
            self.assertEqual(len(m),3)
            self.assertTrue(all(lifecycle.hash_file(target/name)==sha for name,sha in m.items()))
            self.assertFalse(lifecycle.read_json(target/'review_queue_v0730.json')['execution_authorized'])

    def test_existing_output_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            target=Path(td)/'out';target.mkdir()
            with self.assertRaises(FileExistsError):d.create(REF/'review_index_unreviewed.json',target)

    def test_symlink_output_refused(self):
        with tempfile.TemporaryDirectory() as td:
            real=Path(td)/'existing';real.mkdir();link=Path(td)/'shortcut';link.symlink_to(real,target_is_directory=True)
            with self.assertRaises(FileExistsError):d.create(REF/'review_index_unreviewed.json',link)

    def test_write_into_immutable_reference_refused(self):
        with self.assertRaises(lifecycle.Refuse):d.create(REF/'review_index_unreviewed.json',REF/'bad_output_v0730')

    def test_html_without_unverified_judgment(self):
        text=d.render(d.build(REF/'review_index_unreviewed.json'))
        self.assertIn('Evidence-First Preflight',text)
        self.assertIn('No H3 generation',text)
        self.assertNotIn('best cut',text.lower())

    def test_all_six_fact_values_remain_unpromoted(self):
        with tempfile.TemporaryDirectory() as td:
            path=make_variation(Path(td),review_claim='HUMAN_DECLARED_UNAUTHENTICATED',text='Not verified')
            r=d.build(path)
            self.assertTrue(r['work_queue'][0]['continuity_text_candidate_present_but_untrusted'])
            self.assertFalse(r['gates']['continuity_promoted'])
            self.assertFalse(r['gates']['performance_truth_independently_verified'])

if __name__=='__main__':unittest.main()
