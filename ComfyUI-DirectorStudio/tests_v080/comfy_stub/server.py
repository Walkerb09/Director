"""Stand-in for ComfyUI's server module: PromptServer.instance.routes is an aiohttp RouteTableDef."""
from aiohttp import web
class PromptServer:
    instance = None
    def __init__(self, port):
        self.routes = web.RouteTableDef(); self.port = port; PromptServer.instance = self
