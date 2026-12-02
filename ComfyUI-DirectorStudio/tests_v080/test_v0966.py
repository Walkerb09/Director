"""V0.9.66 ☁ cloud backup: changed projects (and only those) go to a PRIVATE repo with their decisions, on a timer and on
demand; the newest N are kept; a public repo is refused; no token is a clear message; a cloud backup restores on a fresh
instance through the same checked restore."""
import json, os, shutil, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import test_studio_v090 as v90
import studio_cloud_v0966 as cl
import studio_backup_v090 as bk


class FakeHub:
    """Just enough of huggingface_hub.HfApi, kept in memory."""
    def __init__(self, store, private=True):
        self.store = store; self.private = private; self.commits = []
    def whoami(self): return {'name': 'someone'}
    def create_repo(self, repo, repo_type=None, private=None, exist_ok=False):
        self.store.setdefault(repo, {'private': self.private if private is None else private and self.private, 'files': {}})
    def repo_info(self, repo, repo_type=None): return SimpleNamespace(private=self.store[repo]['private'])
    def upload_file(self, path_or_fileobj, path_in_repo, repo_id, repo_type=None, commit_message=''):
        self.store[repo_id]['files'][path_in_repo] = Path(path_or_fileobj).read_bytes(); self.commits.append(commit_message)
    def create_commit(self, repo_id, repo_type, operations, commit_message=''):
        for op in operations:
            if hasattr(op, 'path_or_fileobj'): self.store[repo_id]['files'][op.path_in_repo] = Path(op.path_or_fileobj).read_bytes()
            else: del self.store[repo_id]['files'][op.path_in_repo]
        self.commits.append(commit_message)
    def list_repo_files(self, repo, repo_type=None): return sorted(self.store[repo]['files'])
    def delete_file(self, path, repo_id, repo_type=None, commit_message=''): del self.store[repo_id]['files'][path]
    def hf_hub_download(self, repo_id, repo_type, filename, local_dir):
        p = Path(local_dir) / filename; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(self.store[repo_id]['files'][filename]); return str(p)


class CloudBackup(v90.Base):
    def setUp(self):
        super().setUp()
        os.environ['HF_TOKEN'] = 'hf_test'; self.addCleanup(os.environ.pop, 'HF_TOKEN', None)
        self.store = {}; self.now = [1_800_000_000.0]
        self.projects = self.s.root.parent
        def mk(slug, dest, takes):
            import studio_v080 as sv
            return bk.make_backup(sv.Studio(self.projects / slug, self.t / 'ComfyUI'), dest, with_takes=takes)
        self.hubs = []
        def hub(tok): h = FakeHub(self.store); self.hubs.append(h); return h
        self.c = cl.Cloud(self.projects, make_backup=mk, decisions_file=lambda slug: self.projects / '_decisions' / f'{slug}.json',
                          api_factory=hub, clock=lambda: self.now[0])

    def files(self): return self.store['someone/director-backups']['files']

    def test_changed_projects_go_up_private_with_decisions_and_unchanged_ones_dont(self):
        self.c.set_config(enabled=True)
        r = self.c.backup_round()
        slug = self.s.root.name
        self.assertEqual([u['project'] for u in r['uploaded']], [slug])
        self.assertTrue(self.store['someone/director-backups']['private'])
        zips = [f for f in self.files() if f.endswith('.zip')]; self.assertEqual(len(zips), 1)
        latest = json.loads(self.files()[f'projects/{slug}/latest.json']); self.assertEqual(latest['file'], zips[0].split('/')[-1])
        self.assertTrue(self.c.backup_round()['unchanged'])                      # nothing changed: nothing goes up
        self.s.review(*self.first_take(), 'ACCEPTED', 'good one') if self.has_take() else self.s.add_character('Lucia', pronoun='she')
        self.now[0] += 1
        r = self.c.backup_round(); self.assertEqual(len(r['uploaded']), 1)
        self.assertEqual(len([f for f in self.files() if f.endswith('.zip')]), 2)

    def has_take(self): return any(sh['takes'] for sh in self.s.state()['shots'].values())
    def first_take(self):
        for n, sh in self.s.state()['shots'].items():
            if sh['takes']: return n, sh['takes'][0]['take']

    def test_only_the_newest_are_kept(self):
        self.c.set_config(enabled=True, keep=2)
        for i in range(4):
            self.s.add_character(f'Extra{i}', pronoun='they'); self.now[0] += 60
            self.c.backup_round()
        self.assertEqual(len([f for f in self.files() if f.endswith('.zip')]), 2)
        self.assertEqual(sum(len(h.commits) for h in self.hubs), 4, 'one commit per project per round')

    def test_a_fresh_instance_restores_its_cloud_projects_once(self):
        self.c.set_config(enabled=True); self.c.backup_round(); slug = self.s.root.name
        fresh = self.t / 'fresh'; (fresh / 'ComfyUI' / 'input').mkdir(parents=True); (fresh / 'ComfyUI' / 'output').mkdir()
        os.environ['DIRECTOR_BACKUP_REPO'] = 'someone/director-backups'; self.addCleanup(os.environ.pop, 'DIRECTOR_BACKUP_REPO', None)
        c2 = cl.Cloud(fresh / 'projects', api_factory=lambda tok: FakeHub(self.store))
        self.assertTrue(c2.adopt_env()); self.assertTrue(c2.config()['enabled'])
        got = c2.auto_restore(lambda z: bk.restore_backup(z, fresh / 'projects', comfy_root=fresh / 'ComfyUI'))
        here = self.s.state()['project']['slug']                       # restored under the project's own id
        self.assertEqual(got, [here]); self.assertIn(here, c2.projects())
        self.assertTrue(c2.backup_round()['unchanged'], 'a restored project is not uploaded straight back')
        shutil.rmtree(fresh / 'projects' / here); (fresh / 'projects' / 'other').mkdir()
        import sqlite3; sqlite3.connect(fresh / 'projects' / 'other' / 'studio.sqlite3').close()
        self.assertEqual(c2.auto_restore(lambda z: 1 / 0), [], 'never on an instance that has projects')
        self.assertFalse(c2.adopt_env(), 'settings you made win over the template')

    def test_timer_waits_for_its_turn_and_off_means_off(self):
        self.assertFalse(self.c.due())
        self.c.set_config(enabled=True, every_min=15)
        self.assertTrue(self.c.due()); self.c.tick(); self.assertFalse(self.c.due())
        self.now[0] += 14 * 60; self.assertFalse(self.c.due())
        self.now[0] += 61; self.assertTrue(self.c.due())

    def test_a_public_repo_is_refused(self):
        self.store['someone/open'] = {'private': False, 'files': {}}
        self.c.set_config(enabled=True, repo='someone/open')
        with self.assertRaisesRegex(cl.CloudError, 'PUBLIC'): self.c.backup_round()
        self.assertEqual(self.store['someone/open']['files'], {})

    def test_no_token_says_how(self):
        os.environ.pop('HF_TOKEN')
        c = cl.Cloud(self.projects, workspace=str(self.t / 'nowhere'), api_factory=lambda t: FakeHub(self.store))
        with self.assertRaisesRegex(cl.CloudError, 'NO_HUGGING_FACE_TOKEN'):
            with unittest.mock.patch.object(cl, 'token', lambda ws=None: None): c.backup_round()

    def test_settings_are_checked_and_hold_no_token(self):
        with self.assertRaises(cl.CloudError): self.c.set_config(every_min=7)
        with self.assertRaises(cl.CloudError): self.c.set_config(repo='not a repo')
        self.c.set_config(repo='someone/x', enabled=True)
        self.assertNotIn('hf_test', (self.projects / cl.CONFIG).read_text())

    def test_restore_from_the_cloud_on_a_fresh_instance(self):
        self.c.set_config(enabled=True); self.c.backup_round()
        slug = self.s.root.name
        listing = self.c.listing(); p = listing['projects'][0]; self.assertEqual(p['project'], slug); self.assertTrue(p['here'])
        fresh = self.t / 'fresh'; (fresh / 'ComfyUI' / 'input').mkdir(parents=True); (fresh / 'ComfyUI' / 'output').mkdir()
        c2 = cl.Cloud(fresh / 'projects', api_factory=lambda tok: FakeHub(self.store)); c2.set_config(repo='someone/director-backups')
        self.assertFalse(c2.listing()['projects'][0]['here'])
        with tempfile.TemporaryDirectory() as td:
            z = c2.download(slug, p['backups'][0]['file'], td)
            st, notes = bk.restore_backup(z, fresh / 'projects', comfy_root=fresh / 'ComfyUI')
        self.assertEqual(st.state()['tail'], self.s.state()['tail'])
        with self.assertRaises(cl.CloudError): c2.download(slug, '../../etc/passwd', '/tmp')


import unittest.mock
if __name__ == '__main__':
    unittest.main()
