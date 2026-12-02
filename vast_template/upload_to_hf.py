#!/usr/bin/env python3
"""Put a Director install bundle in your PRIVATE Hugging Face repo, for the Vast template to fetch.
   /venv/main/bin/python upload_to_hf.py yourname/director-private /workspace/Director_FreshVast_FullInstall_V0939.zip
Uses the token the installer saved (or HF_TOKEN); it needs WRITE access. Creates the repo as private if it doesn't exist,
and refuses to upload to a repo that is public. Then writes latest.json (file name + SHA-256) so new instances get this one."""
import hashlib, json, os, sys, tempfile
from pathlib import Path
os.environ.setdefault('HF_HOME', '/workspace/.cache/huggingface')
from huggingface_hub import HfApi

def main():
    if len(sys.argv) != 3: sys.exit(__doc__)
    repo, zp = sys.argv[1], Path(sys.argv[2])
    if not (zp.is_file() and zp.name.startswith('Director_FreshVast_FullInstall_') and zp.suffix == '.zip'):
        sys.exit('Expected a Director_FreshVast_FullInstall_*.zip file: ' + str(zp))
    api = HfApi()
    api.create_repo(repo, private=True, exist_ok=True)
    if not api.repo_info(repo).private:
        sys.exit(f'{repo} is PUBLIC. It holds your reference images, so make it private on huggingface.co first.')
    h = hashlib.sha256()
    with zp.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''): h.update(block)
    api.upload_file(path_or_fileobj=str(zp), path_in_repo=zp.name, repo_id=repo, commit_message='Add ' + zp.name)
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as t:
        json.dump({'file': zp.name, 'sha256': h.hexdigest()}, t)
    api.upload_file(path_or_fileobj=t.name, path_in_repo='latest.json', repo_id=repo, commit_message='Latest: ' + zp.name)
    os.unlink(t.name)
    print(f'UPLOADED {zp.name} to private repo {repo} (sha256 {h.hexdigest()[:12]}...). New instances from your template will install it.')

if __name__ == '__main__': main()
