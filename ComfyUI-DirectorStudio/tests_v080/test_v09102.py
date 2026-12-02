"""V0.9.102 🆕 Qwen3.8-27B (huihui-ai abliterated) as a Settings > Qwen model choice: the same environment, loader and thinking
as Qwen3.6-27B, so the rewriter, the 🎬 film writer (and its 📍 positions) and the 🔍 check can be compared on the same film."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_studio_v090 as v90  # noqa: E402
Base, sv = v90.Base, v90.sv
PKG = Path(__file__).resolve().parents[1]
import studio_qwenmodel_v0916 as qm  # noqa: E402


class Qwen38(Base):
    def test_it_is_a_choice_like_qwen36(self):
        mid = qm.MODELS['38b']
        self.assertEqual(mid, 'huihui-ai/Huihui-Qwen3.8-27B-abliterated')
        self.assertTrue(qm.is_new_gen(mid)); self.assertEqual(qm.need_mib(mid), qm.need_mib(qm.MODELS['27b']))
        self.assertEqual(qm.need_mib(mid, think=True), qm.need_mib(qm.MODELS['27b'], think=True))
        with tempfile.TemporaryDirectory() as d:
            py = Path(d) / 'python'; py.write_text(''); py.chmod(0o755)
            with mock.patch.dict(os.environ, {'DIRECTOR_QWEN36_PYTHON': str(py)}):
                self.assertEqual(qm.python_for(mid, '/old/python'), str(py), 'the 3.6 environment runs it too')

    def test_settings_writer_and_thinking(self):
        self.s.setting(qwen_model='38b', film_writer='same', auto_block=False)
        r = self.s.film_request('Maya tells Grandpa she got into college.', 24)
        self.assertEqual((r['model_id'], r['think']), (qm.MODELS['38b'], None))
        self.s.setting(film_writer='think_plan')
        r = self.s.film_request('Maya tells Grandpa she got into college.', 24)
        self.assertEqual(r['model_id'], qm.MODELS['38b'], 'the same model thinks: no 32B Thinking download'); self.assertTrue(r['think'])
        self.assertEqual(self.s.rewrite_request('Maya waves', people=['Maya'])[0]['model_id'], qm.MODELS['38b'])
        with self.assertRaisesRegex(sv.StudioError, 'QWEN_MODEL_8B_32B_OR_27B'): self.s.setting(qwen_model='39b')

    def test_workers_switch_thinking_in_its_template(self):
        for w in ('studio_film_worker_v0936.py', 'studio_check_worker_v0915.py', 'studio_rewrite_worker_v0913.py', 'studio_workshop_worker_v0995.py'):
            self.assertIn("'qwen3.8'", (PKG / w).read_text(), w)
        html = (PKG / 'web' / 'index.html').read_text()
        self.assertIn('<option value="38b">Qwen3.8 27B', html)


if __name__ == '__main__':
    unittest.main()
