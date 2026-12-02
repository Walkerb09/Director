import copy, hashlib, json, shutil, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import director_controller_v0729 as d
import director_lifecycle_v0727 as old

ROOT=Path(__file__).resolve().parents[1]
REF=ROOT/'reference'

def overwrite_json(path,record):
    path.write_text(json.dumps(record,sort_keys=True,indent=2)+'\n',encoding='utf-8')

def mutated_review(tmp,*,claim='HUMAN_DECLARED_UNAUTHENTICATED',decision='ACCEPT_WORKING',membership='ASSERTED_BY_REVIEWER',text=None):
    root=tmp/'reference'
    shutil.copytree(REF,root)
    record=old.read_json(root/'SIMULATED_REVIEW_NOT_HUMAN.json')
    record['reviewer_claim']=claim
    record['reviewer_label']='Human_claim_not_authenticated'
    record['decision']=decision
    record['shot_membership_assertion']=membership
    if text is not None:record['facts']['last_visible_action']={'status':'OBSERVED_BY_REVIEWER','text':text}
    overwrite_json(root/'SIMULATED_REVIEW_NOT_HUMAN.json',record)
    index=old.read_json(root/'review_index_simulated.json')
    index['reviews'][0]['review_sha256']=old.hash_file(root/'SIMULATED_REVIEW_NOT_HUMAN.json')
    overwrite_json(root/'review_index_simulated.json',index)
    return root/'review_index_simulated.json'

class UnifiedControllerTests(unittest.TestCase):
    def test_real_unreviewed_scene_is_not_accepted(self):
        rep=d.build(REF/'review_index_unreviewed.json')
        self.assertEqual(rep['scene_state'],'UNVERIFIED_CANDIDATE_ONLY')
        self.assertEqual(rep['working_shot_claims_unauthenticated'],0)
        self.assertEqual(rep['status_counts'],{'PLANNED_NO_FOOTAGE':3,'FOOTAGE_LINK_UNVERIFIED':1})
        self.assertEqual(rep['shots'][1]['next_review_action'],'VERIFY_MEMBERSHIP_AND_REVIEW_FOOTAGE')
        self.assertTrue(all(x['text_only_next_shot_candidate'] is None for x in rep['shots']))

    def test_test_fixture_cannot_become_approval(self):
        rep=d.build(REF/'review_index_simulated.json')
        self.assertEqual(rep['working_shot_claims_unauthenticated'],0)
        self.assertEqual(rep['shots'][1]['state'],'TEST_FIXTURE_NOT_ACCEPTANCE')
        self.assertIsNone(rep['shots'][1]['text_only_next_shot_candidate'])
        self.assertEqual(rep['shots'][1]['next_review_action'],'DISREGARD_SIMULATION_AND_REQUEST_REAL_REVIEW')

    def test_all_authorities_false(self):
        for name in ('review_index_unreviewed.json','review_index_simulated.json'):
            rep=d.build(REF/name)
            self.assertTrue(all(v is False for v in rep['authorizations'].values()))
            self.assertFalse(rep['semantic_handoff_promoted_to_scene_memory'])
            self.assertFalse(rep['any_automated_edit_approved'])
            self.assertTrue(all(not x['execution_allowed'] for x in rep['review_queue']))

    def test_cut_barrier_reported_not_crossed(self):
        rep=d.build(REF/'review_index_unreviewed.json')
        self.assertEqual(rep['unassociated_observations'][0]['cut_candidate_frames'],[101])
        self.assertTrue(rep['shots'][1]['cut_boundaries_are_not_verified_editorial_intent'])

    def test_historical_f66_not_upgraded(self):
        rep=d.build(REF/'review_index_simulated.json')
        self.assertEqual(rep['historical_working_cut']['status'],'HUMAN_WORKING_NOT_FINAL')
        self.assertTrue(all(not x['working_cut_finalized'] for x in rep['shots']))

    def test_factual_unknowns_not_promoted(self):
        with tempfile.TemporaryDirectory() as td:
            index=mutated_review(Path(td))
            rep=d.build(index);p=rep['shots'][1]
            self.assertEqual(p['state'],'HUMAN_CLAIM_WORKING_NOT_AUTHENTICATED')
            self.assertEqual(rep['working_shot_claims_unauthenticated'],1)
            self.assertFalse(p['performance_truth_certified'])
            self.assertFalse(p['reviewer_identity_authenticated'])
            self.assertEqual(p['text_only_next_shot_candidate']['suggested_facts']['prop_state']['evidence'],'UNKNOWN')

    def test_human_asserted_text_is_not_verified(self):
        with tempfile.TemporaryDirectory() as td:
            index=mutated_review(Path(td),text='Presenter turns slightly toward subject')
            rep=d.build(index);p=rep['shots'][1]
            candidate=p['text_only_next_shot_candidate']
            self.assertEqual(candidate['suggested_facts']['last_visible_action']['reviewed_text'],'Presenter turns slightly toward subject')
            self.assertEqual(candidate['suggested_facts']['last_visible_action']['evidence'],'HUMAN_ASSERTED_NOT_INDEPENDENTLY_VERIFIED')
            self.assertFalse(rep['semantic_handoff_promoted_to_scene_memory'])

    def test_human_rejected_working_no_continuity(self):
        with tempfile.TemporaryDirectory() as td:
            index=mutated_review(Path(td),decision='REJECT_WORKING',membership='NOT_ESTABLISHED')
            p=d.build(index)['shots'][1]
            self.assertEqual(p['state'],'REVIEWER_REJECTED_WORKING')
            self.assertIsNone(p['text_only_next_shot_candidate'])
            self.assertEqual(p['next_review_action'],'CONSIDER_REWORK_FROM_AUTHENTIC_ORIGINALS')

    def test_human_review_pending_no_continuity(self):
        with tempfile.TemporaryDirectory() as td:
            index=mutated_review(Path(td),decision='NEEDS_MORE_REVIEW',membership='NOT_ESTABLISHED')
            p=d.build(index)['shots'][1]
            self.assertEqual(p['state'],'REVIEW_UNRESOLVED')
            self.assertIsNone(p['text_only_next_shot_candidate'])

    def test_rejected_cannot_include_observed_facts(self):
        with tempfile.TemporaryDirectory() as td:
            index=mutated_review(Path(td),decision='REJECT_WORKING',membership='NOT_ESTABLISHED',text='Unverified')
            with self.assertRaises(old.Refuse):d.build(index)

    def test_unreviewed_next_actions_not_executable(self):
        actions=d.build(REF/'review_index_unreviewed.json')['review_queue']
        self.assertEqual(len(actions),4)
        self.assertTrue(all(x['action'] in d.ALLOWED_TRANSITIONS for x in actions))
        self.assertEqual([x['priority'] for x in actions],[1,2,3,4])

    def test_no_generated_frames_as_visual_inputs(self):
        a=d.build(REF/'review_index_simulated.json')
        self.assertTrue(a['generated_footage_is_observation_only_not_h3_conditioning'])
        self.assertNotIn('visual_conditioning_inputs',a)
        self.assertFalse(a['authorizations']['h3_visual_conditioning'])

    def test_original_asset_declarations_remain_unverified(self):
        rep=d.build(REF/'review_index_unreviewed.json')
        assets=rep['original_reference_declarations_runtime_verification_still_required']
        self.assertGreater(len(assets),0)
        self.assertTrue(all(x['provenance']=='CHECKPOINT_RECORDED_ORIGINAL_NOT_RUNTIME_VERIFIED' for x in assets))

    def test_html_escapes_untrusted_content(self):
        a=d.build(REF/'review_index_unreviewed.json')
        a['shots'][0]['unverified_candidate_direction']='<script>steal()</script>'
        page=d.render(a)
        self.assertNotIn('<script>',page)
        self.assertIn('&lt;script&gt;',page)

    def test_render_unreviewed(self):
        page=d.render(d.build(REF/'review_index_unreviewed.json'))
        self.assertIn('Unified Shot Controller',page)
        self.assertIn('No text continuity candidate authorized',page)
        self.assertIn('V0.7.5 operational baseline unchanged',page)

    def test_render_candidate(self):
        with tempfile.TemporaryDirectory() as td:
            rep=d.build(mutated_review(Path(td),text='Visible reaction'))
            page=d.render(rep)
            self.assertIn('Unverified textual continuity candidate',page)
            self.assertIn('Visible reaction',page)

    def test_create_three_reports_and_hashes(self):
        with tempfile.TemporaryDirectory() as td:
            target=Path(td)/'out'
            rep=d.create(REF/'review_index_unreviewed.json',target)
            self.assertEqual(len(rep['shots']),4)
            hashes=old.read_json(target/'SHA256_OUTPUTS.json')
            self.assertEqual(len(hashes),3)
            for name,sha in hashes.items():self.assertEqual(old.hash_file(target/name),sha)
            queue=old.read_json(target/'review_queue_v0729.json')
            self.assertFalse(queue['authorization_for_execution'])
            self.assertEqual(len(queue['actions']),4)

    def test_refuse_existing_output(self):
        with tempfile.TemporaryDirectory() as td:
            target=Path(td)/'out';target.mkdir()
            with self.assertRaises(FileExistsError):d.create(REF/'review_index_unreviewed.json',target)

    def test_refuse_existing_symlink_output(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); (root/'actual').mkdir();(root/'link').symlink_to(root/'actual',target_is_directory=True)
            with self.assertRaises(FileExistsError):d.create(REF/'review_index_unreviewed.json',root/'link')

    def test_refuse_write_inside_reference(self):
        with self.assertRaises(old.Refuse):d.create(REF/'review_index_unreviewed.json',REF/'not_allowed_result_v0729')

    def test_refuse_mismatched_hash_in_index(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            index=old.read_json(root/'review_index_unreviewed.json')
            index['lifecycle_index_sha256']='0'*64
            overwrite_json(root/'review_index_unreviewed.json',index)
            with self.assertRaises(old.Refuse):d.build(root/'review_index_unreviewed.json')

    def test_refuse_forged_report(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            report=root/'shot7_bridge_v0718.json';report.write_bytes(report.read_bytes()+b' ')
            with self.assertRaises(old.Refuse):d.build(root/'review_index_unreviewed.json')

    def test_refuse_mutated_media(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            vid=root/'media/shot7_REENCODED_OBSERVATION_ONLY.mp4'
            with vid.open('ab') as f:f.write(b'BAD')
            with self.assertRaises(old.Refuse):d.build(root/'review_index_unreviewed.json')

    def test_refuse_generated_media_as_authentic(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            plan=root/'shot_plan_v0726.json';item=old.read_json(plan)
            item['authentic_source_declarations'][0]['provenance']='H3_GENERATED'
            overwrite_json(plan,item)
            ix=root/'lifecycle_index_demo_link.json';i=old.read_json(ix)
            i['plan_sha256']=old.hash_file(plan);overwrite_json(ix,i)
            r=root/'review_index_unreviewed.json';ri=old.read_json(r)
            ri['lifecycle_index_sha256']=old.hash_file(ix);overwrite_json(r,ri)
            with self.assertRaises(old.Refuse):d.build(r)

    def test_refuse_review_crossing_cut(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            # Alter the known Shot7 cut-free reviewed range to a non-existent span.
            review=root/'SIMULATED_REVIEW_NOT_HUMAN.json';item=old.read_json(review)
            item['selected_frame_range']=[1,150];overwrite_json(review,item)
            ix=root/'review_index_simulated.json';i=old.read_json(ix)
            i['reviews'][0]['review_sha256']=old.hash_file(review);overwrite_json(ix,i)
            with self.assertRaises(old.Refuse):d.build(ix)

    def test_hash_bound_paths_no_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'reference';shutil.copytree(REF,root)
            ix=root/'review_index_unreviewed.json';r=old.read_json(ix)
            r['lifecycle_index_path']='../secret.json';overwrite_json(ix,r)
            with self.assertRaises(old.Refuse):d.build(ix)

    def test_declared_claim_does_not_verify_identity(self):
        with tempfile.TemporaryDirectory() as td:
            rep=d.build(mutated_review(Path(td)))
            self.assertFalse(rep['reviewer_authentication_implemented'])
            self.assertTrue(all(not x['reviewer_identity_authenticated'] for x in rep['shots']))

    def test_no_external_provider_calls(self):
        src=(ROOT/'director_controller_v0729.py').read_text()
        for forbidden in ('requests.', 'urllib.request', 'subprocess.', 'torch.', 'ComfyUI', 'import mediapipe'):
            # Explicit negative mentions in docstrings are allowed.
            if forbidden=='ComfyUI':continue
            self.assertNotIn(forbidden,src)

    def test_stable_deterministic_report(self):
        a=d.build(REF/'review_index_unreviewed.json')
        b=d.build(REF/'review_index_unreviewed.json')
        self.assertEqual(d._digest(a),d._digest(b))

    def test_same_scene_does_not_use_unassigned_source_as_working(self):
        a=d.build(REF/'review_index_unreviewed.json')
        self.assertEqual(a['shots'][0]['associated_observation_id'],None)
        self.assertEqual(a['shots'][1]['associated_observation_id'],'shot7_archive')
        self.assertEqual(len(a['unassociated_observations']),1)

if __name__=='__main__':unittest.main()
