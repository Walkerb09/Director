import copy
import hashlib
import html
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import creative_policy_v0726 as mod

class DirectorCreativePolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.brief=mod.load(ROOT/'reference/hallway_creative_brief.json')
        cls.evidence_path=ROOT/'reference/v0725_private_operator_queue.json'
        cls.evidence=mod.load(cls.evidence_path)

    def b(self):return copy.deepcopy(self.brief)
    def e(self):return copy.deepcopy(self.evidence)
    def test_real_brief_valid(self):self.assertEqual(mod.validate_brief(self.b())['scene_id'],'hallway_candid_interview')
    def test_four_shots(self):self.assertEqual(len(mod.make_shots(self.b())),4)
    def test_three_shot_two_actor(self):
        b=self.b();b['requested_shots']=3
        self.assertEqual([s['narrative_beat'] for s in mod.make_shots(b)],['ESTABLISH','ENGAGE','RESOLVE'])
    def test_single_actor(self):
        b=self.b();b['cast']=b['cast'][:1];b['requested_shots']=3
        self.assertEqual([s['narrative_beat'] for s in mod.make_shots(b)],['ESTABLISH','DEVELOP','RESOLVE'])
    def test_four_shot_solo(self):
        b=self.b();b['cast']=b['cast'][:1]
        self.assertEqual(len(mod.make_shots(b)),4)
    def test_three_actor(self):
        b=self.b();c=copy.deepcopy(b['cast'][0]);c['actor_id']='visitor';b['cast'].append(c);b['requested_shots']=3
        self.assertEqual(len(mod.make_shots(b)),3)
    def test_four_actor(self):
        b=self.b()
        for name in ('visitor','neighbor'):
            c=copy.deepcopy(b['cast'][0]);c['actor_id']=name;b['cast'].append(c)
        self.assertEqual(len(mod.make_shots(b)),4)
    def test_five_actors_rejected(self):
        b=self.b()
        for name in ('visitor','neighbor','friend'):
            c=copy.deepcopy(b['cast'][0]);c['actor_id']=name;b['cast'].append(c)
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_empty_cast_rejected(self):
        b=self.b();b['cast']=[]
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_missing_source_binding(self):
        b=self.b();b['cast'][0]['authentic_ref_ids']=['nonexistent']
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_duplicate_actor_rejected(self):
        b=self.b();b['cast'][1]['actor_id']=b['cast'][0]['actor_id']
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_duplicate_asset_rejected(self):
        b=self.b();b['assets'].append(copy.deepcopy(b['assets'][0]))
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_generated_reference_type_rejected(self):
        b=self.b();b['assets'][0]['kind']='H3_GENERATED_VIDEO'
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_generated_provenance_rejected(self):
        b=self.b();b['assets'][0]['provenance']='GENERATED_FRAME'
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_unsafe_filename_rejected(self):
        b=self.b();b['assets'][0]['filename']='../fake.mp4'
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_windows_style_filename_rejected(self):
        b=self.b();b['assets'][0]['filename']='folder\\fake.mp4'
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_bad_hash_rejected(self):
        b=self.b();b['assets'][0]['sha256']='invalid'
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_no_owner_invention(self):
        b=self.b();b['interaction_prop']['observed_owner']='presenter'
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_unknown_prop_allowed(self):self.assertEqual(mod.validate_brief(self.b())['interaction_prop']['observed_owner'],'UNKNOWN')
    def test_no_prop_supported(self):
        b=self.b();b['interaction_prop']=None
        self.assertEqual(len(mod.make_shots(b)),4)
    def test_emotional_arc_three(self):
        b=self.b();b['emotional_arc']=['curious']
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_output_fps_restricted(self):
        b=self.b();b['fps']=30
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_output_aspect_allowed(self):
        for ar in ('9:16','16:9','1:1'):
            b=self.b();b['aspect_ratio']=ar;self.assertEqual(mod.validate_brief(b)['aspect_ratio'],ar)
    def test_format_rejected(self):
        b=self.b();b['aspect_ratio']='4:3'
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_historical_cut_not_final(self):
        b=self.b();b['historical_working_cut']['status']='FINAL_APPROVED'
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_historical_f66_preserved(self):
        r=mod.make_policy(self.b(),self.e(),mod.sha_file(self.evidence_path),mod.runtime_check_assets(self.b(),None))
        self.assertEqual(r['historical_working_cut_preserved']['entry_frame'],66)
        self.assertEqual(r['historical_working_cut_preserved']['status'],'HUMAN_WORKING_NOT_FINAL')
    def test_real_pinned_evidence_hash(self):
        self.assertEqual(mod.sha_file(self.evidence_path),self.brief['prior_v0725_evidence_sha256'])
        self.assertTrue(mod.verify_evidence(self.e(),self.brief['prior_v0725_evidence_sha256'],self.evidence_path))
    def test_wrong_evidence_hash(self):
        with self.assertRaises(mod.PolicyError):mod.verify_evidence(self.e(),'0'*64,self.evidence_path)
    def test_evidence_wrong_schema(self):
        e=self.e();e['schema']='not-match'
        with self.assertRaises(mod.PolicyError):mod.verify_evidence(e,self.brief['prior_v0725_evidence_sha256'],self.evidence_path)
    def test_evidence_authorizes_h3_rejected(self):
        e=self.e();e['authorizations']['h3_generation']=True
        with self.assertRaises(mod.PolicyError):mod.verify_evidence(e,self.brief['prior_v0725_evidence_sha256'],self.evidence_path)
    def test_evidence_selects_cut_rejected(self):
        e=self.e();e['approval_or_selection']='SELECT_F66'
        with self.assertRaises(mod.PolicyError):mod.verify_evidence(e,self.brief['prior_v0725_evidence_sha256'],self.evidence_path)
    def test_false_human_claim_rejected(self):
        e=self.e();e['verified_independent_human_preferences']=1
        with self.assertRaises(mod.PolicyError):mod.verify_evidence(e,self.brief['prior_v0725_evidence_sha256'],self.evidence_path)
    def test_generated_input_flag_rejected(self):
        e=self.e();e['generated_footage_allowed_as_H3_visual_input']=True
        with self.assertRaises(mod.PolicyError):mod.verify_evidence(e,self.brief['prior_v0725_evidence_sha256'],self.evidence_path)
    def test_missing_family_rejected(self):
        e=self.e();e['families'].pop()
        with self.assertRaises(mod.PolicyError):mod.verify_evidence(e,self.brief['prior_v0725_evidence_sha256'],self.evidence_path)
    def test_no_runtime_authentication_claim(self):
        d=mod.runtime_check_assets(self.b(),None)
        self.assertFalse(d['all_declared_bytes_match'])
    def test_runtime_file_hash_success(self):
        with tempfile.TemporaryDirectory() as d:
            b=self.b()
            for a in b['assets']:
                data=(a['asset_id']+'-test-data').encode()
                (Path(d)/a['filename']).write_bytes(data)
                a['sha256']=hashlib.sha256(data).hexdigest()
            status=mod.runtime_check_assets(b,d)
            self.assertTrue(status['all_declared_bytes_match'])
    def test_runtime_file_hash_rejects_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            b=self.b()
            for a in b['assets']:(Path(d)/a['filename']).write_bytes(b'NOT_AUTHENTIC')
            with self.assertRaises(mod.PolicyError):mod.runtime_check_assets(b,d)
    def test_runtime_file_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            b=self.b()
            (Path(d)/'file').write_bytes(b'x')
            for a in b['assets']:(Path(d)/a['filename']).symlink_to(Path(d)/'file')
            with self.assertRaises(mod.PolicyError):mod.runtime_check_assets(b,d)
    def test_zero_edit_authority(self):
        r=mod.make_policy(self.b(),self.e(),mod.sha_file(self.evidence_path),mod.runtime_check_assets(self.b(),None))
        for field in mod.UNAUTHORIZED:self.assertIs(r['authority'][field],False)
    def test_creative_planning_allowed(self):
        r=mod.make_policy(self.b(),self.e(),mod.sha_file(self.evidence_path),mod.runtime_check_assets(self.b(),None))
        self.assertTrue(r['authority']['draft_creative_shot_plan'])
    def test_no_h3_executable_shot(self):
        for s in mod.make_shots(self.b()):self.assertFalse(s['h3_executable'])
    def test_observations_not_synthetic(self):
        for s in mod.make_shots(self.b()):
            self.assertIsNone(s['observed_gesture'])
            self.assertIsNone(s['verified_continuity_handoff'])
    def test_no_generated_reference_route(self):
        for s in mod.make_shots(self.b()):
            self.assertTrue(s['never_use_generated_previous_frame_or_clip_as_reference'])
            self.assertEqual(s['conditioning_source_policy'],'AUTHENTIC_ORIGINALS_ONLY_REQUIRE_RUNTIME_SHA_VERIFICATION')
            self.assertIn('never condition on earlier H3-generated frames',s['candidate_h3_direction_not_executed'])
    def test_actor_ref_lists_bound(self):
        for s in mod.make_shots(self.b()):
            self.assertEqual(s['source_reference_ids_by_actor']['grandpa'],['grandpa_photo','grandpa_full'])
    def test_evidence_untangled_from_scene(self):
        r=mod.make_policy(self.b(),self.e(),mod.sha_file(self.evidence_path),mod.runtime_check_assets(self.b(),None))
        self.assertEqual(r['editorial_technical_review'][0]['automatic_editorial_winner'],'ABSTAIN')
        self.assertEqual(r['editorial_technical_review'][0]['first_inspect_for_audio_sample_edge_only'],'B')
    def test_independent_source_diversity_not_inferred(self):
        r=mod.make_policy(self.b(),self.e(),mod.sha_file(self.evidence_path),mod.runtime_check_assets(self.b(),None))
        self.assertEqual(len(r['editorial_technical_review']),2)
        self.assertEqual(r['scene_dna_truth'],'UNKNOWN_UNLESS_INDEPENDENTLY_VERIFIED')
    def test_html_escapes_input(self):
        b=self.b();b['setting']='<script>alert(1)</script>'
        r=mod.make_policy(b,self.e(),mod.sha_file(self.evidence_path),mod.runtime_check_assets(b,None))
        h=mod.render_html(r)
        self.assertNotIn('<script>',h)
        self.assertIn('&lt;script&gt;',h)
    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/'existing.json';dest.write_text('sentinel')
            with self.assertRaises(FileExistsError):mod.generate(ROOT/'reference/hallway_creative_brief.json',self.evidence_path,dest)
            self.assertEqual(dest.read_text(),'sentinel')
    def test_generate_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'plan.json';page=Path(d)/'board.html'
            r=mod.generate(ROOT/'reference/hallway_creative_brief.json',self.evidence_path,out,page)
            self.assertTrue(out.is_file());self.assertTrue(page.is_file())
            self.assertEqual(len(mod.load(out)['shots']),4)
            self.assertEqual(r['operational_baseline'],'V0.7.5_UNMODIFIED')
    def test_id_malformed(self):
        b=self.b();b['scene_id']='../weird'
        with self.assertRaises(mod.PolicyError):mod.validate_brief(b)
    def test_no_unverified_handoff(self):
        r=mod.make_policy(self.b(),self.e(),mod.sha_file(self.evidence_path),mod.runtime_check_assets(self.b(),None))
        self.assertIs(r['authority']['continuity_handoff'],False)
    def test_repeatable_coverage(self):
        self.assertEqual(mod.sha_json(mod.make_shots(self.b())),mod.sha_json(mod.make_shots(self.b())))
    def test_no_active_approvals(self):
        r=mod.make_policy(self.b(),self.e(),mod.sha_file(self.evidence_path),mod.runtime_check_assets(self.b(),None))
        self.assertFalse(r['authority']['production_approval'])
        self.assertFalse(r['authority']['automatic_cut_selection'])
    def test_clip_integrity_signalled(self):
        r=mod.make_policy(self.b(),self.e(),mod.sha_file(self.evidence_path),mod.runtime_check_assets(self.b(),None))
        self.assertEqual(r['prior_v0725_evidence_sha256'],self.brief['prior_v0725_evidence_sha256'])

if __name__=='__main__':unittest.main()
