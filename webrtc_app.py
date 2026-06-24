import asyncio
from aiortc import RTCPeerConnection


class WebRTCApp:
    def __init__(self, signaling):
        self.signaling = signaling
        self.pc = None

    async def setup(self):
        self.pc = RTCPeerConnection()

        @self.pc.on("Connectionstatechange")
        async def state():
            print("Estado:", self.pc.connectionState)

            if self.pc.connectionState == "failed":
                print("Reconectando...")
            await self.reconnect()

    # SDP OFFER/ANSWER

    async def criando_offer(self):
        offer = await self.pc.createOffer()
        await self.pc.setLocalDescription(offer)

        await self.signaling.send(
            {"type": "offer", "sdp": self.pc.localDescription.sdp}
        )

    async def handle_answer(self, data):

        await self.pc.setRemoteDescription(data["sdp"])

    async def add_ice(self, candidate):
        await self.pc.addIceCandidate(candidate)

    async def run(self):
        while True:
            msg = await self.signaling.receive()

            if msg["type"] == "answer":
                await self.handle_answer(msg)

            elif msg["type"] == "candidate":
                await self.add_ice(msg["candidate"])

    async def reconnect(self):

        try:
            await self.pc.close()
        except:
            pass

        self.pc = RTCPeerConnection()

        print("Reconectado")
