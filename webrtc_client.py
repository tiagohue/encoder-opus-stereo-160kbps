import json
import websockets


class WebRTCClient:

    def __init__(self, signaling_url):
        self.signaling_url = signaling_url
        self.websocket = None

    async def connect(self):
        self.websocket = await websockets.connect(self.signaling_url)

        print("Conectado ao servidor")

    async def send_offer(self, offer):
        await self.websocket.send(json.dumps({"type": "offer", "sdp": offer}))

    async def send_answer(self, answer):
        await self.websocket.send(json.dumps({"type": "answer", "sdp": answer}))

    async def send_candidate(self, candidate):
        await self.websocket.send(
            json.dumps({"type": "candidate", "candidate": candidate})
        )

    async def receive(self):
        return await self.websocket.recv()

    async def close(self):
        await self.websocket.close()
