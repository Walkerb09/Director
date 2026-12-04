"""ComfyUI-DirectorStudio: H3 Director Studio served inside ComfyUI at  /director

Install: put this folder in ComfyUI/custom_nodes/ and restart ComfyUI. Then open your
usual ComfyUI address with /director at the end (same port, same Vast link).
No nodes are added to the graph; no models are downloaded.
"""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path: sys.path.insert(0, _HERE)

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
WEB_DIRECTORY = './web_ext'

try:                      # only the CPU cores this container really gets (Vast: 46 of 384 visible -> everything crawled)
    import studio_threads_v0918 as _thr
    _thr.apply(); print('[DirectorStudio] ' + _thr.describe())
except Exception as _e: print('[DirectorStudio] CPU thread cap skipped:', type(_e).__name__, _e)

try:
    from server import PromptServer
    import folder_paths
    import studio_routes_v080 as _routes
    _input = folder_paths.get_input_directory()
    _output = folder_paths.get_output_directory()
    _routes.register(PromptServer.instance.routes,
                     projects_root=os.environ.get('DIRECTOR_STUDIO_ROOT', '/workspace/DirectorStudio'),
                     comfy_root=os.path.dirname(_input), input_dir=_input, output_dir=_output,
                     port_fn=lambda: getattr(PromptServer.instance, 'port', 8188))
    print('[DirectorStudio] ready at /director')
    try:                  # 📚 V0.9.76 the place library: its own routes (studio_routes_v080.py may carry your edits)
        import studio_library_v0976 as _lib, studio_v080 as _sv
        from pathlib import Path as _P
        _proot = os.environ.get('DIRECTOR_STUDIO_ROOT', '/workspace/DirectorStudio')
        def _mk(slug):
            p = _P(_proot) / slug
            if not (p / 'studio.sqlite3').is_file(): raise _lib.LibraryError('NO_SUCH_PROJECT: open the project first')
            return _sv.Studio(p, os.path.dirname(_input), input_dir=_input, output_dir=_output)
        _lib.register(PromptServer.instance.routes, projects_root=_proot, make_studio=_mk, project_lock=getattr(_routes, '_LOCK', None))
    except Exception as _e: print('[DirectorStudio] place library skipped:', type(_e).__name__, _e)
    try:                  # 🎞 V0.9.77 the motion clip's 👁 preview: its own routes too
        import studio_motionclip_v0977 as _mc
        _mc.register(PromptServer.instance.routes, make_studio=_mk, project_lock=getattr(_routes, '_LOCK', None))
    except Exception as _e: print('[DirectorStudio] motion clip preview skipped:', type(_e).__name__, _e)
    try:                  # 🔁 V0.9.116 replace a person in your video: its own routes too
        import studio_replace_v09116 as _rp
        _rp.register(PromptServer.instance.routes, make_studio=_mk, project_lock=getattr(_routes, '_LOCK', None))
    except Exception as _e: print('[DirectorStudio] replace a person skipped:', type(_e).__name__, _e)
except Exception as _e:   # never break ComfyUI startup
    print('[DirectorStudio] not loaded:', type(_e).__name__, _e)

__all__ = ['NODE_CLASS_MAPPINGS', 'NODE_DISPLAY_NAME_MAPPINGS', 'WEB_DIRECTORY']
