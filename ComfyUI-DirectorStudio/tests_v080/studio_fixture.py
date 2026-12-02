"""Studio test fixture. 'Generated takes' are the user's real H3 clips re-muxed with an embedded
prompt matching our plan (exactly what VHS writes). Person video = presenter-only part of the real
TEST take with generation metadata stripped (test-only stand-in for a phone video)."""
import json, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import studio_v080 as sv
import comfy_graph_v0739 as cg
EV = ROOT / 'reference' / 'studio_media'

def person_video(dst):
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / 'TEST_take.mp4'), '-frames:v', '100',
                    '-map_metadata', '-1', '-c:v', 'libx264', '-crf', '18', '-an', str(dst)], check=True)
    return dst

def new_studio(tmp, auto_edit=True):
    tmp = Path(tmp); comfy = tmp / 'ComfyUI'; (comfy / 'input').mkdir(parents=True); (comfy / 'output').mkdir()
    import os; os.environ['DIRECTOR_SAVED_ROOT'] = str(tmp / 'qwen_queue')      # never touch /workspace in tests
    s = sv.Studio.create(tmp / 'proj', 'Hallway Walk', comfy_root=comfy, auto_edit=auto_edit,
                         extra_settings={'prompt_format': 'classic'})      # most older tests check the classic wording
    maya = s.add_character('Maya', pronoun='she', descriptors=['the woman', 'presenter'], description='black NEW YORK 88 jersey')
    gp = s.add_character('Grandpa', pronoun='he', descriptors=['old man', 'grandfather'], description='gray hoodie')
    s.add_media(maya, person_video(tmp / 'maya_phone.mp4'), attest_original=True)
    for k in ('face', 'upper', 'full'):
        s.add_media(gp, ROOT / 'originals' / f'grandpa_original_{k}.png', attest_original=True, kind=k)
    s.add_location('Hallway', ROOT / 'originals' / 'hallway_original_opening_full.png', attest_original=True,
                   description='quiet gray school hallway, soft overhead light')
    return s, comfy

def deliver_take(s, plan, source, counter=1, tamper=None):
    g = json.loads((s.root / 'plans' / plan['workflow_file']).read_text())
    api = cg.to_api_prompt(g)
    if tamper: tamper(api)
    out = s.output_dir / f"{plan['prefix']}_{counter:05d}-audio.mp4"
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(EV / source), '-map_metadata', '-1', '-c', 'copy',
                    '-metadata', 'prompt=' + json.dumps(api), '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
    settle(out)
    return out

def settle(path, age=30):
    """Make a delivered file look finished (ComfyUI stopped writing it a while ago)."""
    import os, time
    t = time.time() - age; os.utime(path, (t, t))
