import os
_BASE = os.environ['STUB_COMFY_ROOT']
def get_input_directory(): return os.path.join(_BASE, 'input')
def get_output_directory(): return os.path.join(_BASE, 'output')
