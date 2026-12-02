#!/usr/bin/env python3
"""Fail-closed staging / read-only verification for H3 Shot 02.

Creates ONLY an authentic original still and a versioned ComfyUI workflow;
never queues jobs, touches prior captures, uses Qwen or edits Director memory.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from urllib.request import urlopen

HERE=Path(__file__).resolve().parent
WORKFLOW='Director_H3_Hallway_Shot02_GrandpaAnswer_SHADOW.json'
SCENE='hallway_original_opening_full.png'
PREFIX='Director_H3_Shot02_GrandpaAnswer_Shadow_UNAPPROVED'
ORIGINALS={
 'hallway_original_opening_full.png':'57b8f82f5ab1c95d5c5e7cd7fe671443d51edce8d0319e8a23497b28356cdab9',
 'hallway_original_presenter_face.png':'b73ff74d5832ce305f8d4f8ac468d70e3964560f542aff985268503780cbac3d',
 'hallway_original_presenter_lowerbody_identity.png':'4d4bf3ab13704f0df9c8475abd9800cfcf0d8c019480937241a4b9bcacf4b1a6',
 'grandpa_original_full.png':'fdbc68e0b83ac192cf81a83ef68de8b80cf3ee2926b534a930171eaf57bce225',
 'grandpa_original_upper.png':'71a7011a08afdc475638413cf611656bbba576dd40ee9bc395eeb9e0ba7ea66e',
 'grandpa_original_face.png':'a1b09001920c914cc5d77c1ff1bd0dcb90738fb25fec8b225cff677d8d7f8834',
}
REQUIRED_NODES={'MiniMaxH3ReferenceToVideo','VHS_VideoCombine','DirectorV066SavedShotShadowQueue'}
MODEL_FILES=[
 'models/diffusion_models/minimax_h3_ref2va_bf16.safetensors',
 'models/text_encoders/qwen3vl_32b_minimax_h3_bf16.safetensors',
 'models/vae/minimax_h3_video_vae_fp16.safetensors',
 'models/vae/minimax_h3_audio_vae_fp32.safetensors',
]

def fail(msg):
 raise RuntimeError(msg)

def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
 return h.hexdigest()

def ensure_dir_nonlink(path):
 p=Path(path)
 if p.is_symlink():fail('SYMLINK_DIRECTORY_REFUSED '+str(p))
 if p.exists() and not p.is_dir():fail('DIRECTORY_BLOCKED '+str(p))

def validate_graph(workflow_path=HERE/WORKFLOW):
 obj=json.loads(Path(workflow_path).read_text())
 ns=obj.get('nodes',[]); nodes={n['id']:n for n in ns}
 if len(nodes)!=len(ns):fail('DUPLICATE_NODE_ID')
 links=obj['links']
 if len(links)!=len({l[0] for l in links}):fail('DUPLICATE_LINK_ID')
 types={n['type'] for n in ns}
 if not REQUIRED_NODES<=types:fail('MISSING_CAPTURE_OR_H3_NODES')
 def node(id,t):
  n=nodes.get(id)
  if not n or n['type']!=t:fail('UNEXPECTED_NODE_'+str(id))
  return n
 h3=node(136,'MiniMaxH3ReferenceToVideo')
 save=node(221,'VHS_VideoCombine')
 capture=node(251,'DirectorV066SavedShotShadowQueue')
 noises=node(129,'RandomNoise')
 if h3['widgets_values'][1:4]!=[768,1344,124]:fail('CHANGED_GENERATION_SHAPE')
 if h3['widgets_values'][4]!='max':fail('CHANGED_REF2VIDEO_OPTION')
 if noises['widgets_values'][1]!='fixed':fail('NONDETERMINISTIC_SEED')
 prompt=h3['widgets_values'][0]
 required=['SINGLE UNBROKEN','FIRST FRAME','LAST FRAME','frame LEFT','frame RIGHT','microphone','one fixed composition','Grandpa','answering','presenter listens','ORIGINAL reference images']
 if not all(t.lower() in prompt.lower() for t in required):fail('PROMPT_NOT_DUO_SINGLE_TAKE')
 refs={n['id']:n['widgets_values'][0] for n in ns if n['type']=='LoadImage'}
 if set(refs.values())!=set(ORIGINALS):fail('UNAPPROVED_VISUAL_INPUTS')
 if refs[139]!=SCENE:fail('PRIMARY_REFERENCE_NOT_WIDE_ORIGINAL')
 if any(n['type'].lower().find('loadvideo')>=0 for n in ns):fail('VIDEO_CONDITIONING_PRESENT')
 if any(i.get('link') is not None for i in h3['inputs'] if i['name'].startswith(('ref_videos.','ref_video_audios.','ref_audios.'))):
  fail('FORBIDDEN_AUDIO_OR_VIDEO_CONDITIONING')
 if h3['inputs'][0]['link']!=8001:fail('H3_CLIP_WIRING_CHANGED')
 edges={(l[1],l[3],l[0]):l for l in links}
 for source,target,link in [(139,136,8004),(237,136,8006),(250,136,8030),(240,136,8007),
 (242,136,8008),(137,136,8009),(136,126,8012),(125,121,8018),
 (125,122,8019),(122,221,8023),(121,221,8022),(221,251,8031)]:
  if (source,target,link) not in edges:fail('CAPTURE_GRAPH_CHANGED '+str(link))
 if save['widgets_values']['filename_prefix']!=PREFIX or not save['widgets_values'].get('save_output'):
  fail('NOT_ISOLATED_UNAPPROVED_CAPTURE')
 if save['widgets_values']['frame_rate']!=24:fail('FPS_CHANGED')
 if capture['widgets_values'][:3]!=[True,8,'H3_GENERATED_OBSERVATION_ONLY']:
  fail('SHADOW_CAPTURE_SETTINGS_CHANGED')
 return obj

def service_preflight(api):
 import urllib.error
 try:
  with urlopen(api+'/object_info',timeout=12) as r: info=json.load(r)
  with urlopen(api+'/queue',timeout=12) as r: queue=json.load(r)
 except Exception as e:fail('COMFYUI_API_UNAVAILABLE '+repr(e))
 missing=sorted(REQUIRED_NODES-set(info))
 if missing:fail('COMFYUI_NODE_NOT_LOADED '+','.join(missing))
 if not isinstance(queue.get('queue_running'),list) or not isinstance(queue.get('queue_pending'),list):
  fail('UNKNOWN_QUEUE_STATUS')
 if queue['queue_running'] or queue['queue_pending']:fail('COMFYUI_QUEUE_BUSY')
 print('COMFYUI_NODES_READY', ', '.join(sorted(REQUIRED_NODES)))
 print('COMFYUI_QUEUE_IDLE')

def verified_existing(path,digest):
 p=Path(path)
 if p.is_symlink():fail('SYMLINK_FILE_REFUSED '+str(p))
 if not p.is_file():fail('MISSING_FILE '+str(p))
 if sha(p)!=digest:fail('SHA256_MISMATCH '+str(p))
 print('SHA256_OK',p.name)

def copy_immutable(src,dst,digest):
 src=Path(src);dst=Path(dst)
 verified_existing(src,digest)
 if dst.exists() or dst.is_symlink():
  verified_existing(dst,digest)
  return
 ensure_dir_nonlink(dst.parent)
 dst.parent.mkdir(parents=True,exist_ok=True)
 tmp=dst.with_name(dst.name+'.shot02-stage')
 if tmp.exists() or tmp.is_symlink():fail('UNEXPECTED_STAGE '+str(tmp))
 try:
  shutil.copyfile(src,tmp)
  verified_existing(tmp,digest)
  tmp.rename(dst)
 finally:
  if tmp.exists():tmp.unlink()
 print('INSTALLED',dst)

def execute(ws, install, offline=False, api='http://127.0.0.1:18188'):
 validate_graph()
 ws=Path(ws)
 comfy=ws/'ComfyUI'
 if ws.is_symlink() or comfy.is_symlink():fail('WORKSPACE_OR_COMFYUI_SYMLINK')
 if not (comfy/'main.py').is_file():fail('COMFYUI_NOT_AT_EXPECTED_PATH '+str(comfy))
 destref=comfy/'input'/SCENE
 workflow_dest=ws/'DirectorWorkflows'/WORKFLOW
 ui_dest=comfy/'user'/'default'/'workflows'/WORKFLOW
 for d in [comfy/'input',ws/'DirectorWorkflows',comfy/'user',comfy/'user'/'default',comfy/'user'/'default'/'workflows']:
  ensure_dir_nonlink(d)
 for m in MODEL_FILES:
  p=comfy/m
  if not p.is_file() or p.is_symlink() or p.stat().st_size<1024*1024:
   fail('MODEL_MISSING_OR_INVALID '+str(p))
 for name,digest in ORIGINALS.items():
  if name==SCENE and install and not destref.exists():continue
  verified_existing(comfy/'input'/name,digest)
 if not offline:service_preflight(api)
 source=HERE/SCENE;work=HERE/WORKFLOW
 verified_existing(source,ORIGINALS[SCENE])
 whash=sha(work)
 if install:
  copy_immutable(source,destref,ORIGINALS[SCENE])
  for target in [workflow_dest,ui_dest]:copy_immutable(work,target,whash)
 else:
  for target in [destref,workflow_dest,ui_dest]:
   verified_existing(target,ORIGINALS[SCENE] if target==destref else whash)
 # Verify all inputs (including newly installed) and workflow independent of what GUI currently displays.
 for name,digest in ORIGINALS.items():verified_existing(comfy/'input'/name,digest)
 for target in [workflow_dest,ui_dest]:verified_existing(target,whash); validate_graph(target)
 print('NEXT_SHOT_PREFLIGHT_PASS_NO_GENERATION')
 print('WORKFLOW_READY', ui_dest)
 print('OUTPUT_PREFIX',PREFIX)
 print('NEXT_ACTION','OPEN SHOT02 WORKFLOW IN COMFYUI, INSPECT, QUEUE ONCE ONLY')

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--install',action='store_true',help='Install immutable new image+workflow; existing exact matches allowed')
 ap.add_argument('--workspace',default='/workspace')
 ap.add_argument('--api',default='http://127.0.0.1:18188')
 ap.add_argument('--offline-fixture',action='store_true',help='ONLY for disposable local test roots')
 a=ap.parse_args()
 if a.offline_fixture and Path(a.workspace).resolve()==Path('/workspace'):
  fail('CANNOT_BYPASS_API_ON_REAL_WORKSPACE')
 execute(a.workspace,a.install,a.offline_fixture,a.api)

if __name__=='__main__':
 try:main()
 except Exception as ex:
  print('NEXT_SHOT_PREFLIGHT_FAILED:',ex,file=sys.stderr)
  sys.exit(1)
