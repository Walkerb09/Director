import importlib.util, sys, unittest
from pathlib import Path
BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('v0751', BASE / 'director_idle_dispatcher_v0751.py')
m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m)
IDLE = lambda: {'queue_running': [], 'queue_pending': []}
BUSY = lambda: {'queue_running': [['x']], 'queue_pending': []}

class GpuRelease(unittest.TestCase):
    def test_enough_memory_skips_free(self):
        calls = []
        r = m.release_gpu_for_qwen(IDLE, post=lambda: calls.append(1), free_mib=lambda: 60000, sleeper=lambda s: None)
        self.assertEqual((r, calls), ('READY', []))
    def test_h3_resident_is_unloaded_then_ready(self):
        mem = iter([1709, 1709, 1709, 80000]); calls = []
        r = m.release_gpu_for_qwen(IDLE, post=lambda: calls.append('free'), free_mib=lambda: next(mem), sleeper=lambda s: None)
        self.assertEqual((r, calls), ('READY', ['free']))
    def test_never_frees_while_generating(self):
        calls = []
        r = m.release_gpu_for_qwen(BUSY, post=lambda: calls.append(1), free_mib=lambda: 1709, sleeper=lambda s: None)
        self.assertEqual((r, calls), ('BUSY', []))
    def test_memory_never_frees_defers(self):
        r = m.release_gpu_for_qwen(IDLE, post=lambda: None, free_mib=lambda: 1709, sleeper=lambda s: None, wait_seconds=9)
        self.assertEqual(r, 'NOT_ENOUGH_MEMORY')
    def test_generation_starts_during_wait(self):
        q = iter([IDLE(), BUSY()]); mem = iter([1709, 80000])
        r = m.release_gpu_for_qwen(lambda: next(q), post=lambda: None, free_mib=lambda: next(mem), sleeper=lambda s: None)
        self.assertEqual(r, 'BUSY')
    def test_unreachable_free_endpoint_is_tolerated(self):
        def boom(): raise OSError('refused')
        self.assertEqual(m.release_gpu_for_qwen(IDLE, post=boom, free_mib=lambda: None, sleeper=lambda s: None), 'READY')
        self.assertEqual(m.release_gpu_for_qwen(IDLE, post=boom, free_mib=lambda: 1709, sleeper=lambda s: None), 'NOT_ENOUGH_MEMORY')
    def test_dispatch_defers_without_failure_marker(self):
        import tempfile, json
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); runner = t / 'v074.py'; runner.write_text('print(1)')
            job = {'job_id': 'a' * 24, 'job_path': runner, 'job_sha256': m.sha(runner), 'profile': {'path': runner, 'sha256': m.sha(runner), 'id': 'x'}}
            out = m.dispatch_one(job, root=t, v074=runner, fetch=IDLE, sleeper=lambda s: None, grace=0, release=lambda: 'NOT_ENOUGH_MEMORY')
            self.assertEqual(out, 'DEFERRED'); self.assertFalse((t / 'dispatcher_v075' / 'failures').exists())
    def test_gpu_free_parse(self):
        class R: returncode = 0; stdout = '81234\n'
        self.assertEqual(m.gpu_free_mib(run=lambda *a, **k: R()), 81234)
        self.assertIsNone(m.gpu_free_mib(run=lambda *a, **k: (_ for _ in ()).throw(OSError())))

if __name__ == '__main__': unittest.main()
