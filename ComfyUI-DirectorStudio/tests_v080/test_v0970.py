"""V0.9.70 the 24 GB demo model set: chosen from the environment / the installer's file / what is on disk; every graph the
Director builds loads that set's files and passes the fail-closed checks; the pose ControlNet and Qwen follow it; the full
set stays the default."""
import json, os, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_profile_v0970 as pf
import comfy_graph_v0739 as cg
import studio_graph_v094 as sg


def use(name):
    os.environ['DIRECTOR_PROFILE'] = name; pf.init(None, None)


class Choosing(unittest.TestCase):
    def tearDown(self): os.environ.pop('DIRECTOR_PROFILE', None); pf.init(None, None)

    def test_how_the_profile_is_chosen(self):
        os.environ.pop('DIRECTOR_PROFILE', None)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); comfy = d / 'ComfyUI'; (comfy / 'models' / 'diffusion_models').mkdir(parents=True); proj = d / 'projects'; proj.mkdir()
            self.assertEqual(pf.init(comfy, proj), 'full', 'nothing known: full')
            (comfy / 'models' / 'diffusion_models' / pf.PROFILES['lite24']['unet']).write_bytes(b'x')
            self.assertEqual(pf.init(comfy, proj), 'lite24', 'only the demo file on disk')
            (comfy / 'models' / 'diffusion_models' / pf.PROFILES['full']['unet']).write_bytes(b'x')
            self.assertEqual(pf.init(comfy, proj), 'full', 'the full set wins when both are there')
            (proj / '_profile.json').write_text(json.dumps({'profile': 'lite24'}))
            self.assertEqual(pf.init(comfy, proj), 'lite24', "the installer's choice")
            os.environ['DIRECTOR_PROFILE'] = 'full'; self.assertEqual(pf.init(comfy, proj), 'full', 'the template variable decides first')

    def test_every_graph_loads_the_demo_files_and_passes_the_checks(self):
        use('lite24')
        g = sg.build_graph(['a.png', 'b.png'], 'Maya smiles at the camera. ' * 3, 7, 'Studio_x_S01_T01')
        names = {n['type'] + str(n['id']): n['widgets_values'][0] for n in g['nodes'] if n['type'] in ('UNETLoader', 'CLIPLoader', 'VAELoader')}
        self.assertEqual(names['UNETLoader127'], 'minimax_h3_ref2va_pruned_w6a8.safetensors')
        self.assertEqual(names['CLIPLoader128'], 'qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors')
        self.assertEqual(names['VAELoader119'], 'minimax_h3_video_vae_int8_convrot.safetensors')
        self.assertEqual(names['VAELoader120'], 'minimax_h3_audio_vae_fp32.safetensors')
        cg.validate_director_graph(g, {'a.png': 'x', 'b.png': 'y'}, require_capture=False)
        use('full')
        with self.assertRaisesRegex(cg.GraphError, 'NOT_THE_FULL_BF16_H3_MODEL_SET'):
            cg.validate_director_graph(g, {'a.png': 'x', 'b.png': 'y'}, require_capture=False)
        f = sg.build_graph(['a.png', 'b.png'], 'Maya smiles at the camera. ' * 3, 7, 'Studio_x_S01_T01')
        self.assertIn('minimax_h3_ref2va_bf16.safetensors', [n['widgets_values'][0] for n in f['nodes'] if n['type'] == 'UNETLoader'])

    def test_pose_controlnet_and_qwen_follow_it(self):
        import studio_pose_v0921 as ps, studio_qwenmodel_v0916 as qm
        use('full'); self.assertIsNone(ps.MODELS['controlnet'][2], 'the full base: built')
        full_need = qm.need_mib(qm.MODELS['8b'])
        use('lite24')
        folder, name, url = ps.MODELS['controlnet']
        self.assertEqual(name, 'minimax_h3_fun_controlnet_union_2.0_pruned_bf16.safetensors'); self.assertTrue(url.startswith('https://huggingface.co/Comfy-Org/'))
        self.assertLess(qm.need_mib(qm.MODELS['8b']), full_need)
        self.assertEqual(pf.required_models()['UNETLoader'], ['minimax_h3_ref2va_pruned_w6a8.safetensors'])


class InTheStudio(v90.Base):
    def tearDown(self):
        os.environ.pop('DIRECTOR_PROFILE', None); pf.init(None, None); super().tearDown()

    def test_a_planned_shot_on_the_demo_set(self):
        use('lite24')
        p = self.s.plan('Maya smiles at the camera', people=['Maya'])
        g = json.loads((self.s.root / 'plans' / p['workflow_file']).read_text())
        api = cg.to_api_prompt(g)
        self.assertEqual(next(v for v in api.values() if v['class_type'] == 'UNETLoader')['inputs']['unet_name'], 'minimax_h3_ref2va_pruned_w6a8.safetensors')


if __name__ == '__main__':
    unittest.main()
