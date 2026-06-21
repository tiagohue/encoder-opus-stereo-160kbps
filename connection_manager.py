from aiortc import RTCPeerConnection


class ConnectionManager:
    def __init__(self):
        self.peer_connection = None

    async def create_connection(self):
        self.peer_connection = RTCPeerConnection()

        @self.peer_connection.on("connectionstatechange")
        async def on_connection_state_change():
            print("Estado:", self.peer_connection.connectionState)

        return self.peer_connection

    async def close_connection(self):
        if self.peer_connection:
            await self.peer_connection.close()
            print("Conexão encerrada")
