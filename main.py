import asyncio
from connection_manager import ConnectionManager
from audio_stream import AudioStream
from webrtc_client import WebRTCClient


async def main():
    manager = ConnectionManager()

    stream = AudioStream()

    client = WebRTCClient("ws://localhost:8765")

    await client.connect()

    await manager.create_connection()

    await stream.start()

    input("Pressione ENTER para encerrar...")

    await stream.stop()

    await manager.close_connection()

    await client.close()


if __name__ == "__main__":
    asyncio.run(main())
