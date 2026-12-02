"""V0.9.5: update the Director in place (studio_update_v095)."""
import hashlib, json, os, sys, tempfile, time, unittest, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import studio_update_v095 as up

VERIFY = '''from pathlib import Path
import hashlib, json, sys
root = Path(__file__).resolve().parent; m = json.loads((root / 'package_manifest.json').read_text())
for n, h in m['files'].items():
    if hashlib.sha256((root / n).read_bytes()).hexdigest() != h: raise SystemExit('HASH_MISMATCH:' + n)
print('PASS')
'''

def make_pkg(folder, version, files):
    folder.mkdir(parents=True)
    files = dict(files, **{'verify_package.py': VERIFY})
    for n, data in files.items():
        p = folder / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data if isinstance(data, bytes) else data.encode())
    man = {'schema': f'director-{version}-package-manifest-v1', 'files': {n: hashlib.sha256((folder / n).read_bytes()).hexdigest() for n in files}}
    (folder / 'package_manifest.json').write_text(json.dumps(man))
    return man

def zip_pkg(folder, dest, leave_out=(), extra=None):
    with zipfile.ZipFile(dest, 'w') as z:
        for p in sorted(folder.rglob('*')):
            rel = p.relative_to(folder).as_posix()
            if p.is_file() and rel not in leave_out: z.write(p, f'{up.FOLDER}/{rel}')
        for n, d in (extra or {}).items(): z.writestr(n, d)
    return dest

class Update(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); t = Path(self.tmp.name)
        self.ws = t / 'workspace'; self.inst = self.ws / 'ComfyUI' / 'custom_nodes' / up.FOLDER
        self.projects = self.ws / 'DirectorStudio'; (self.projects / 'p1').mkdir(parents=True); (self.projects / 'p1' / 'keep.txt').write_text('mine')
        make_pkg(self.inst, 'v094', {'a.py': 'A = 1\n', 'models/big.onnx': b'\0' * 5000, 'web/index.html': '<p>old</p>'})
        self.new = t / 'build' / up.FOLDER
        make_pkg(self.new, 'v095', {'a.py': 'A = 2\n', 'b.py': 'B = 1\n', 'models/big.onnx': b'\0' * 5000, 'web/index.html': '<p>new</p>'})
        self.t = t

    def test_full_zip_installs_and_keeps_the_old_version(self):
        z = zip_pkg(self.new, self.t / 'u.zip')
        info = up.check_zip(z, self.inst)
        self.assertEqual((info['installed'], info['version'], info['changed']), ('v094', 'v095', 3))
        self.assertEqual((self.inst / 'a.py').read_text(), 'A = 1\n')                         # a check changes nothing
        r = up.apply_zip(z, self.inst, self.ws)
        self.assertEqual((self.inst / 'a.py').read_text(), 'A = 2\n'); self.assertTrue((self.inst / 'b.py').is_file())
        self.assertEqual(up.version_of(self.inst), 'v095'); self.assertTrue(r['restart_needed'])
        kept = up.kept_versions(self.ws); self.assertEqual([k['version'] for k in kept], ['v094'])
        self.assertEqual((up.backups_dir(self.ws) / kept[0]['name'] / 'a.py').read_text(), 'A = 1\n')
        self.assertEqual((self.projects / 'p1' / 'keep.txt').read_text(), 'mine')
        self.assertFalse((self.ws / 'ComfyUI' / '.director_update_stage').exists())
        self.assertEqual(sorted(p.name for p in (self.ws / 'ComfyUI' / 'custom_nodes').iterdir()), [up.FOLDER])   # nothing extra for ComfyUI to load

    def test_small_update_zip_without_unchanged_models(self):
        z = zip_pkg(self.new, self.t / 'u.zip', leave_out={'models/big.onnx'})
        info = up.check_zip(z, self.inst); self.assertEqual(info['from_installed'], 1)
        up.apply_zip(z, self.inst, self.ws)
        self.assertEqual((self.inst / 'models' / 'big.onnx').read_bytes(), b'\0' * 5000)

    def test_left_out_file_that_changed_is_refused(self):
        (self.new / 'models' / 'big.onnx').write_bytes(b'\1' * 5000)
        man = json.loads((self.new / 'package_manifest.json').read_text())
        man['files']['models/big.onnx'] = hashlib.sha256(b'\1' * 5000).hexdigest(); (self.new / 'package_manifest.json').write_text(json.dumps(man))
        z = zip_pkg(self.new, self.t / 'u.zip', leave_out={'models/big.onnx'})
        with self.assertRaisesRegex(up.UpdateError, 'MISSING_1_FILES'): up.apply_zip(z, self.inst, self.ws)
        self.assertEqual(up.version_of(self.inst), 'v094')

    def test_damaged_zip_changes_nothing(self):
        (self.new / 'a.py').write_text('A = 666\n')                                       # no longer matches its manifest
        z = zip_pkg(self.new, self.t / 'u.zip')
        with self.assertRaisesRegex(up.UpdateError, 'DAMAGED: a.py'): up.apply_zip(z, self.inst, self.ws)
        self.assertEqual((self.inst / 'a.py').read_text(), 'A = 1\n'); self.assertEqual(up.kept_versions(self.ws), [])

    def test_wrong_zips_are_refused(self):
        (self.t / 'x.zip').write_bytes(b'not a zip')
        with self.assertRaisesRegex(up.UpdateError, 'NOT_A_ZIP'): up.check_zip(self.t / 'x.zip', self.inst)
        z = zip_pkg(self.new, self.t / 'evil.zip', extra={'../../escape.py': 'x'})
        with self.assertRaisesRegex(up.UpdateError, 'OUTSIDE'): up.check_zip(z, self.inst)
        z = zip_pkg(self.new, self.t / 'two.zip', extra={'Other/thing.py': 'x'})
        with self.assertRaisesRegex(up.UpdateError, 'NOT_A_DIRECTOR_PACKAGE'): up.check_zip(z, self.inst)
        with zipfile.ZipFile(self.t / 'backup.zip', 'w') as zz: zz.writestr('manifest.json', '{}')
        with self.assertRaisesRegex(up.UpdateError, 'NOT_A_DIRECTOR_PACKAGE'): up.check_zip(self.t / 'backup.zip', self.inst)

    def test_same_version_is_not_reinstalled(self):
        z = self.t / 'same.zip'
        with zipfile.ZipFile(z, 'w') as zz:
            for p in sorted(self.inst.rglob('*')):
                if p.is_file(): zz.write(p, f'{up.FOLDER}/{p.relative_to(self.inst).as_posix()}')
        self.assertTrue(up.check_zip(z, self.inst)['same'])
        with self.assertRaisesRegex(up.UpdateError, 'ALREADY_INSTALLED'): up.apply_zip(z, self.inst, self.ws)

    def test_new_version_failing_its_own_check_is_not_installed(self):
        (self.new / 'verify_package.py').write_text('raise SystemExit("BROKEN")\n')
        man = json.loads((self.new / 'package_manifest.json').read_text())
        man['files']['verify_package.py'] = hashlib.sha256((self.new / 'verify_package.py').read_bytes()).hexdigest()
        (self.new / 'package_manifest.json').write_text(json.dumps(man))
        with self.assertRaisesRegex(up.UpdateError, 'FAILED_ITS_OWN_CHECK'): up.apply_zip(zip_pkg(self.new, self.t / 'u.zip'), self.inst, self.ws)
        self.assertEqual(up.version_of(self.inst), 'v094')

    def test_rollback_and_back_again(self):
        up.apply_zip(zip_pkg(self.new, self.t / 'u.zip'), self.inst, self.ws)
        old = up.kept_versions(self.ws)[0]['name']
        r = up.rollback(old, self.inst, self.ws)
        self.assertEqual(r['version'], 'v094'); self.assertEqual((self.inst / 'a.py').read_text(), 'A = 1\n')
        vs = {k['version'] for k in up.kept_versions(self.ws)}; self.assertEqual(vs, {'v094', 'v095'})   # both kept
        with self.assertRaisesRegex(up.UpdateError, 'NO_SUCH_KEPT'): up.rollback('../../etc', self.inst, self.ws)

    def test_only_five_versions_are_kept(self):
        for i in range(7):
            d = self.t / f'b{i}' / up.FOLDER; make_pkg(d, f'v{100 + i}', {'a.py': f'A = {i}\n'})
            up.apply_zip(zip_pkg(d, self.t / f'u{i}.zip'), self.inst, self.ws); time.sleep(0.02)
        self.assertEqual(len(up.kept_versions(self.ws)), 5); self.assertEqual(up.version_of(self.inst), 'v106')

class ProjectBackupsPruned(unittest.TestCase):
    def test_only_three_sets_stay(self):
        with tempfile.TemporaryDirectory() as t:
            d = up.backups_dir(t); d.mkdir()
            for i in range(5): (d / f'projects_before_update_2026102{i}_000000').mkdir()
            (d / 'ComfyUI-DirectorStudio_v094_x').mkdir()
            up.prune_project_backups(t)
            self.assertEqual(sorted(p.name for p in d.iterdir()), ['ComfyUI-DirectorStudio_v094_x'] + [f'projects_before_update_2026102{i}_000000' for i in (2, 3, 4)])

if __name__ == '__main__': unittest.main()
