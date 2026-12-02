#!/usr/bin/env python3
"""Explicit SYNTHETIC capture record demo built from genuine editing-only MP4s.
Do not confuse these fixture records with original captures from Vast.
"""
from pathlib import Path
import hashlib, json, shutil, sys
import director_idle_dispatcher_v075 as disp
import director_unified_edit_v0734 as bridge

here=Path(__file__).resolve().parent
out=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else here/'demo_result'
if out.exists() or out.is_symlink():raise SystemExit('OUT_EXISTS')
fixture=out.with_name(out.name+'_SYNTHETIC_CAPTURE_FIXTURE')
if fixture.exists() or fixture.is_symlink():raise SystemExit('FIXTURE_ALREADY_EXISTS')
fixture.mkdir()
try:
    videos=fixture/'ComfyUI_output';videos.mkdir()
    saved=fixture/'SavedShot';(saved/'jobs').mkdir(parents=True);(saved/'results').mkdir()
    profiles=fixture/'profiles';profiles.mkdir()
    case=json.loads((here/'autoedit_case.json').read_text())
    for n,slot in enumerate(('outgoing','incoming'),1):
        src=here/'media'/case[slot]['filename'];target=videos/src.name
        shutil.copy2(src,target)
        if disp.sha(target)!=case[slot]['sha256']:raise ValueError('SOURCE_HASH_MISMATCH')
        jobid=f'{n:024x}'
        rec={'version':'director-saved-shot-capture-0.6.6', 'phase':'PENDING_SHADOW_OBSERVATION',
            'job_id':jobid,'source_video_path':str(target),'source_sha256':disp.sha(target),
            'source_class':'H3_GENERATED_OBSERVATION_ONLY','observation_authority':'NONE',
            'video_size_bytes':target.stat().st_size,'video_meta':{'fps':24.0,'frames':124,'width':768,'height':1344},
            **disp.SAFETY,'synthetic_demo_fixture_only':True}
        (saved/'jobs'/f'{jobid}.json').write_text(json.dumps(rec,indent=2))
        profile={'schema':'director-scene-profile-v1','project_id':f'hallway-demo-{n}', 'video_name_prefix':src.name.split('_Shadow_')[0]}
        (profiles/f'{n}.json').write_text(json.dumps(profile,indent=2))
    result=bridge.run(here/'autoedit_case.json',saved,videos,out,benchmark=here/'benchmark'/'Director_Hallway_Shots01-02_F42_WORKING_Approval.json',profiles_dir=profiles,render=True,allow_synthetic_fixture=True)
    print('SYNTHETIC_DEMO_FIXTURE_NOT_REAL_CAPTURE',result['rendered_edit'])
finally:
    shutil.rmtree(fixture,ignore_errors=True)
