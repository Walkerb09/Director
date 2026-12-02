"""Offline fixture: a real-schema project built from the user's REAL Shot1/Shot2 bytes with
SYNTHETIC capture-job records (marked synthetic). Future shots are synthetic remuxes."""
import json, os, shutil, subprocess, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
import sys; sys.path.insert(0, str(ROOT))
import director_project_v0735 as base
import director_idle_dispatcher_v075 as disp
import director_v0739 as dv
import comfy_graph_v0739 as cg

class Project:
    def __init__(self, tmp):
        self.t = Path(tmp)
        self.saved = self.t / 'saved'; (self.saved / 'jobs').mkdir(parents=True); (self.saved / 'results').mkdir()
        self.media = self.t / 'output'; self.media.mkdir()
        self.originals = ROOT / 'originals'
        self.template = ROOT / 'workflow_template_verified.json'
        case = json.loads((ROOT / 'autoedit_case.json').read_text())
        for i, side in enumerate(('outgoing', 'incoming'), 1):
            src = ROOT / 'media' / case[side]['filename']; dst = self.media / src.name
            shutil.copyfile(src, dst); self.capture(dst, f'{i:024x}')
        self.root = self.t / 'project'
        base.init_project(self.root, ROOT / 'scene_seed_v0735.json', ROOT / 'autoedit_case.json',
                          ROOT / 'live_f36_decision.json', self.originals, self.saved, self.media, synthetic=True)
        base.continue_interview(self.root, 'Continue the interview', self.originals, self.template)
        self.jobs = 2
    def capture(self, path, jobid):
        rec = {'version': 'director-saved-shot-capture-0.6.6', 'phase': 'PENDING_SHADOW_OBSERVATION', 'job_id': jobid,
               'source_video_path': str(path), 'source_sha256': base.digest(path),
               'source_class': 'H3_GENERATED_OBSERVATION_ONLY', 'observation_authority': 'NONE',
               'video_size_bytes': path.stat().st_size, 'video_meta': {'fps': 24.0, 'frames': 124, 'width': 768, 'height': 1344},
               **disp.SAFETY, 'synthetic_demo_fixture_only': True}
        f = self.saved / 'jobs' / (jobid + '.json'); f.write_text(json.dumps(rec)); return f
    def fake_take(self, shot, variant_file=None, counter=1, source='Director_H3_Shot02_GrandpaAnswer_Shadow_UNAPPROVED_00001-audio.mp4', api_override=None):
        """Synthesize a 'generated' take: real Shot2/Duo pixels, embedded prompt from the given variant workflow."""
        prefix = dv.planned(self.root, shot)['savedshot_output_prefix']
        path = self.media / f'{prefix}_{counter:05d}-audio.mp4'
        meta = []
        if variant_file or api_override is not None:
            api = api_override if api_override is not None else cg.to_api_prompt(json.loads(Path(variant_file).read_text()))
            meta = ['-metadata', 'prompt=' + json.dumps(api)]
        subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-y', '-i', str(ROOT / 'media' / source), '-map_metadata', '-1',
                        '-c', 'copy', *meta, '-metadata', f'comment=synthetic_take_{shot}_{counter}', '-movflags', '+faststart+use_metadata_tags', str(path)], check=True)
        self.jobs += 1
        return self.capture(path, f'{self.jobs:024x}'), path
    def say(self, text, **kw):
        return dv.direct(self.root, text, originals_dir=self.originals, template=self.template, saved_root=self.saved,
                         source_root=self.media, media_roots=[self.media], synthetic=True, **kw)
