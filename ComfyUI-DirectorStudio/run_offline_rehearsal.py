#!/usr/bin/env python3
"""Offline replay: real MP4s, explicitly SYNTHETIC capture jobs, no Vast access."""
import json, shutil, sys, tempfile, subprocess
from pathlib import Path
import director_project_v0735 as pm
import director_idle_dispatcher_v075 as disp
HERE=Path(__file__).resolve().parent
out=Path(sys.argv[1]).resolve()
if out.exists() or out.is_symlink():raise SystemExit('REFUSE_OVERWRITE')
out.mkdir(parents=True)
root=out/'SIMULATED_CAPTURE_EVIDENCE'
video=root/'media';video.mkdir(parents=True)
saved=root/'saved';(saved/'jobs').mkdir(parents=True);(saved/'results').mkdir()
case=pm.jread(HERE/'autoedit_case.json')
for index,slot in enumerate(('outgoing','incoming'),1):
    src=HERE/'media'/case[slot]['filename'];dst=video/src.name
    shutil.copyfile(src,dst)
    jobid=f'{index:024x}'
    job={'version':'director-saved-shot-capture-0.6.6','phase':'PENDING_SHADOW_OBSERVATION',
       'job_id':jobid,'source_video_path':str(dst),'source_sha256':pm.digest(dst),
       'source_class':'H3_GENERATED_OBSERVATION_ONLY','observation_authority':'NONE',
       'video_size_bytes':dst.stat().st_size,
       'video_meta':{'fps':24.0,'frames':124,'width':768,'height':1344},
       **disp.SAFETY,'synthetic_demo_fixture_only':True}
    (saved/'jobs'/f'{jobid}.json').write_text(json.dumps(job,indent=2))
project=out/'first_process'/'project'
first=pm.init_project(project,HERE/'scene_seed_v0735.json',HERE/'autoedit_case.json',
  HERE/'live_f36_decision.json',HERE/'originals',saved,video,synthetic=True)
subprocess.run([sys.executable,str(HERE/'director_project_v0735.py'),'continue','--project',str(project),
    '--originals-dir',str(HERE/'originals'),'Continue the interview'],check=True,stdout=subprocess.DEVNULL)
film=pm.rebuild_working(project,saved,video)
backup=out/'portable_memory_backup.zip'
pm.export_project(project,backup)
newproj=out/'second_process_fresh_restore'/'project'
pm.import_project(backup,newproj)
restored=subprocess.run([sys.executable,str(HERE/'director_project_v0735.py'),'continue',
  '--project',str(newproj),'--originals-dir',str(HERE/'originals'),'Continue the interview'],
    check=True,text=True,capture_output=True)
assert 'DIRECTOR_V0735_CONTINUE_PASS_NO_GENERATION' in restored.stdout
latest=pm.status(newproj)
assert latest['latest_event_hash']==pm.status(project)['latest_event_hash']
assert latest['working_edit']['active_entry_frame']==36
assert latest['next_unfilmed_shot']==3
report={'schema':'v0735-offline-rehearsal','provenance':'SYNTHETIC_CAPTURE_RECORDS_REAL_USER_UPLOADED_MEDIA',
 'first_init_passed':True,'second_fresh_process_restore_passed':True,
 'edit_212_frames_audio_verified':film['frames']==212 and len(film['audio_correlations'])==2,
 'auto_h3_generation':False,'memory_event_hash':latest['latest_event_hash'],
 'active_working_edit_frame':latest['working_edit']['active_entry_frame'],
 'next_shot':latest['next_unfilmed_shot'],
 'no_new_creative_context_supplied_to_second_process':True,
 'working_edit_preview':str(project/'renders'/'Director_Hallway_2shot_F36_HUMAN_WORKING_NOT_FINAL.mp4'),
 'restored_plan':str(newproj/'plans'/'plan_shot03_v0735.json')}
(out/'rehearsal_result.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
print('V0735_OFFLINE_RESTART_MEMORY_REHEARSAL_PASS',out)
