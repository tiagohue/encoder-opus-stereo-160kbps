#!/usr/bin/env python3
"""
Servidor de sinalização WebSocket para WebRTC.

Relay simples de mensagens SDP/ICE entre peers na mesma sala.
Uso: python3 signaling_server.py [--host 0.0.0.0] [--port 8443]
"""

import argparse
import asyncio
import json
import logging

import websockets

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("signaling")

# room_id -> set of websocket connections
rooms: dict[str, set] = {}

# websocket -> room_id (reverse lookup)
peer_rooms: dict = {}


async def handler(ws):
    """Handle a single WebSocket connection."""
    peer_id = id(ws)
    log.info("Peer %s conectado", peer_id)

    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                log.warning("Peer %s enviou mensagem inválida", peer_id)
                continue

            msg_type = msg.get("type")

            # --- Join a room ---
            if msg_type == "join":
                room = msg.get("room", "default")

                # Leave previous room if any
                if peer_id in peer_rooms:
                    old_room = peer_rooms[peer_id]
                    rooms.get(old_room, set()).discard(ws)

                # Join new room
                if room not in rooms:
                    rooms[room] = set()
                rooms[room].add(ws)
                peer_rooms[peer_id] = room

                peer_count = len(rooms[room])
                log.info("Peer %s entrou na sala '%s' (%d peers)", peer_id, room, peer_count)

                # Notify the peer about the join
                await ws.send(json.dumps({
                    "type": "joined",
                    "room": room,
                    "peers": peer_count,
                }))

                # Notify other peers in the room
                for other in rooms[room]:
                    if other is not ws:
                        try:
                            await other.send(json.dumps({
                                "type": "peer-joined",
                                "room": room,
                                "peers": peer_count,
                            }))
                        except websockets.ConnectionClosed:
                            pass

            # --- Relay SDP / ICE / ready messages ---
            elif msg_type in ("offer", "answer", "candidate", "ready"):
                room = peer_rooms.get(peer_id)
                if not room:
                    log.warning("Peer %s tentou enviar %s sem estar em uma sala", peer_id, msg_type)
                    continue

                log.info("Relay %s de peer %s na sala '%s'", msg_type, peer_id, room)

                # Relay to all other peers in the room
                for other in rooms.get(room, set()):
                    if other is not ws:
                        try:
                            await other.send(raw)
                        except websockets.ConnectionClosed:
                            pass

            else:
                log.warning("Tipo de mensagem desconhecido: %s", msg_type)

    except websockets.ConnectionClosed:
        pass
    finally:
        # Cleanup on disconnect
        room = peer_rooms.pop(peer_id, None)
        if room and room in rooms:
            rooms[room].discard(ws)
            remaining = len(rooms[room])
            log.info("Peer %s desconectou da sala '%s' (%d restantes)", peer_id, room, remaining)

            # Notify remaining peers
            for other in rooms[room]:
                try:
                    await other.send(json.dumps({
                        "type": "peer-left",
                        "room": room,
                        "peers": remaining,
                    }))
                except websockets.ConnectionClosed:
                    pass

            if not rooms[room]:
                del rooms[room]
                log.info("Sala '%s' removida (vazia)", room)


async def main(host: str, port: int):
    log.info("Servidor de sinalização iniciando em ws://%s:%d", host, port)
    async with websockets.serve(handler, host, port):
        log.info("Aguardando conexões...")
        await asyncio.Future()  # run forever


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Servidor de sinalização WebRTC")
    parser.add_argument("--host", default="0.0.0.0", help="Host para escutar (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8443, help="Porta (default: 8443)")
    args = parser.parse_args()

    try:
        asyncio.run(main(args.host, args.port))
    except KeyboardInterrupt:
        log.info("Servidor encerrado")
