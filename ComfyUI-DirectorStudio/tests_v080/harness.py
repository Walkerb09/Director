"""Run the Director Studio custom node inside a ComfyUI-shaped aiohttp server, with a fake /prompt that
'generates' by writing a real H3 clip carrying the submitted prompt as metadata (what VHS does)."""
import asyncio, importlib.util, json, os, subprocess, sys, itertools
from pathlib import Path
HERE = Path(__file__).resolve().parent; PKG = HERE.parent
sys.path.insert(0, str(HERE / 'comfy_stub'))
from aiohttp import web
import server

CLIPS = itertools.cycle(['Duo01_take.mp4', 'Shot02_take.mp4', 'TEST_take.mp4'])

def build(port, comfy_root, projects_root):
    os.environ['STUB_COMFY_ROOT'] = str(comfy_root); os.environ['DIRECTOR_STUDIO_ROOT'] = str(projects_root)
    os.environ['DIRECTOR_SAVED_ROOT'] = str(Path(projects_root).parent / 'qwen_queue')
    ps = server.PromptServer(port)
    spec = importlib.util.spec_from_file_location('ComfyUI-DirectorStudio', PKG / '__init__.py', submodule_search_locations=[str(PKG)])
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    r = ps.routes
    NODES = {'MiniMaxH3ReferenceToVideo': {'input': {}}, 'VHS_VideoCombine': {'input': {}}, 'LoadImage': {'input': {}},
             'UNETLoader': {'input': {'required': {'unet_name': [['minimax_h3_ref2va_bf16.safetensors']], 'weight_dtype': [['default', 'fp8_e4m3fn']]}}},
             'CLIPLoader': {'input': {'required': {'clip_name': [['qwen3vl_32b_minimax_h3_bf16.safetensors']], 'type': [['minimax_h3']]},
                                      'optional': {'device': [['default', 'cpu']]}}},
             'VAELoader': {'input': {'required': {'vae_name': [['minimax_h3_video_vae_fp16.safetensors', 'minimax_h3_audio_vae_fp32.safetensors']]}}},
             'LoadVideo': {'input': {'required': {'file': [[]]}}}, 'GetVideoComponents': {'input': {'required': {'video': ['VIDEO']}}},
             'LoraLoaderModelOnly': {'input': {'required': {'model': ['MODEL'], 'lora_name': [['identity_test.safetensors']], 'strength_model': ['FLOAT']}}},
             'LoadAudio': {'input': {'required': {'audio': [[]]}}},
             'MiniMaxH3AddGuide': {'input': {'required': {'positive': ['CONDITIONING'], 'latent': ['LATENT'], 'frame_idx': ['INT']},
                                             'optional': {'vae': ['VAE'], 'audio_vae': ['VAE'], 'image': ['IMAGE'], 'audio': ['AUDIO']}}}}
    for _n in ('VAEDecodeAudio', 'VAEDecode', 'BasicScheduler', 'SamplerCustomAdvanced', 'BasicGuider', 'RandomNoise', 'KSamplerSelect'):
        NODES[_n] = {'input': {}}                  # core ComfyUI nodes of the Director workflow (inputs not described here)
    if os.environ.get('HARNESS_NO_VIDEO_NODES'):
        NODES.pop('LoadVideo'); NODES.pop('GetVideoComponents')
    @r.get('/object_info/{node}')
    async def oi(req):
        n = req.match_info['node']
        return web.json_response({n: NODES[n]} if n in NODES else {})
    RUNNING, PENDING, HISTORY, SOCKS = [], [], {}, {}
    @r.get('/queue')
    async def queue(req): return web.json_response({'queue_running': list(RUNNING), 'queue_pending': list(PENDING)})
    @r.get('/history/{pid}')
    async def history(req):
        pid = req.match_info['pid']; return web.json_response({pid: HISTORY[pid]} if pid in HISTORY else {})
    @r.get('/ws')
    async def ws(req):            # like ComfyUI: progress for a prompt goes to the websocket of the client_id that queued it
        sock = web.WebSocketResponse(); await sock.prepare(req); cid = req.query.get('clientId', 'anon'); SOCKS[cid] = sock
        await sock.send_json({'type': 'status', 'data': {'sid': cid}})
        async for _ in sock: pass
        return sock
    async def send(cid, typ, data):
        sk = SOCKS.get(cid)
        if sk is not None and not sk.closed:
            try: await sk.send_json({'type': typ, 'data': data})
            except Exception: pass
    QUEUE_LOCK = asyncio.Lock()
    FREES = []
    @r.post('/free')
    async def free(req):
        FREES.append({'body': await req.json(), 'running': [x[1] for x in RUNNING]}); return web.json_response({})
    @r.get('/harness/frees')
    async def frees(req): return web.json_response(FREES)
    @r.post('/prompt')
    async def prompt(req):
        b = await req.json(); api = b['prompt']
        for k, v in api.items():          # like ComfyUI: referenced input files must exist
            f = v['inputs'].get('image') if v['class_type'] == 'LoadImage' else v['inputs'].get('file') if v['class_type'] == 'LoadVideo' else None
            if f and not (Path(comfy_root) / 'input' / f).is_file():
                return web.json_response({'error': 'missing input', 'node_errors': {k: f'missing {f}'}}, status=400)
            if v['class_type'] == 'MiniMaxH3AddGuide':      # like the real node: the clip must fit, at frame 0
                comp = api[v['inputs']['image'][0]]; lvf = api[comp['inputs']['video'][0]]['inputs']['file']
                if v['inputs'].get('frame_idx') != 0 or not (Path(comfy_root) / 'input' / lvf).is_file():
                    return web.json_response({'error': 'bad guide', 'node_errors': {k: 'guide'}}, status=400)
            if v['class_type'] not in NODES and v['class_type'] not in ('RandomNoise', 'BasicScheduler', 'BasicGuider', 'SamplerCustomAdvanced',
                                                                          'KSamplerSelect', 'VAEDecode', 'VAEDecodeAudio'):
                return web.json_response({'error': 'unknown node', 'node_errors': {k: v['class_type']}}, status=400)
        vhs = next(v for v in api.values() if v['class_type'] == 'VHS_VideoCombine')['inputs']
        out = Path(comfy_root) / 'output' / f"{vhs['filename_prefix']}_00001-audio.mp4"
        src = PKG / 'reference' / 'studio_media' / next(CLIPS)
        server.PromptServer.instance.submitted = getattr(server.PromptServer.instance, 'submitted', []) + [b]
        n = len(server.PromptServer.instance.submitted); pid = 'fake-%d' % n; cid = b.get('client_id', 'anon')
        item = [n, pid, api, b.get('extra_data', {}), []]; PENDING.append(item)
        fail = any('harness_fail' in str(v['inputs'].get('prompt', '')).lower() for v in api.values() if v['class_type'] == 'MiniMaxH3ReferenceToVideo')
        steps = int(os.environ.get('HARNESS_STEPS', '8'))
        async def run():
            async with QUEUE_LOCK:                                  # one job at a time, like ComfyUI
                PENDING.remove(item); RUNNING.append(item)
                await send(cid, 'execution_start', {'prompt_id': pid})
                for k in range(1, steps + 1):
                    await asyncio.sleep(0.4); await send(cid, 'progress', {'value': k, 'max': steps, 'prompt_id': pid, 'node': '130'})
                if fail:
                    HISTORY[pid] = {'status': {'status_str': 'error', 'messages': [['execution_error', {'node_type': 'MiniMaxH3ReferenceToVideo',
                                    'exception_message': 'CUDA out of memory (harness)'}]]}, 'outputs': {}}
                    await send(cid, 'execution_error', {'prompt_id': pid, 'node_type': 'MiniMaxH3ReferenceToVideo', 'exception_message': 'CUDA out of memory (harness)'})
                else:
                    await asyncio.to_thread(subprocess.run, ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src), '-map_metadata', '-1', '-c', 'copy',
                        '-metadata', 'prompt=' + json.dumps(api), '-metadata', 'workflow=' + json.dumps(b['extra_data']['extra_pnginfo']['workflow']),
                        '-movflags', '+faststart+use_metadata_tags', str(out)], check=True)
                    HISTORY[pid] = {'status': {'status_str': 'success', 'messages': []}, 'outputs': {'221': {}}}
                    await send(cid, 'executing', {'node': None, 'prompt_id': pid})
                RUNNING.remove(item)
        asyncio.get_running_loop().create_task(run())
        return web.json_response({'prompt_id': pid, 'node_errors': {}})
    app = web.Application(client_max_size=2 * 1024 ** 3); app.add_routes(r)
    return app, mod

if __name__ == '__main__':
    port = int(sys.argv[1]); root = Path(sys.argv[2])
    (root / 'ComfyUI' / 'input').mkdir(parents=True, exist_ok=True); (root / 'ComfyUI' / 'output').mkdir(parents=True, exist_ok=True)
    app, _ = build(port, root / 'ComfyUI', root / 'projects')
    web.run_app(app, host='127.0.0.1', port=port, print=lambda *a: print('HARNESS_READY', flush=True))
