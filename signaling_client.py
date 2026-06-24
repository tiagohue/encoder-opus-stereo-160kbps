import json
import websockets


class SignalingClient:

    def __init__(self, url):
        self.url = url
        self.ws = None

    async def connect(self):
        self.ws = await websockets.connect(self.url)
        print("Conectado ao servidor de sinalização")

    async def send(self, data):
        await self.ws.send(json.dumps(data))

    async def receive(self):
        return json.loads(await self.ws.recv())

    async def close(self):
        await self.ws.close()
