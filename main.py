import asyncio
from signaling_client import SignalingClient
from webrtc_app import WebRTCApp
from transmission_controller import TransmissionController


async def main():

    signaling = SignalingClient("ws://localhost:8765")
    await signaling.connect()

    controller = TransmissionController()
    webrtc = WebRTCApp(signaling)

    controller.start()

    await webrtc.start()

    controller.stop()


if __name__ == "__main__":
    asyncio.run(main())
