#!/usr/bin/env python3
"""
Cliente de sinalização WebSocket para integração com GStreamer webrtcbin.

Conecta ao signaling_server.py e troca mensagens SDP/ICE.
Thread-safe para uso com GLib MainLoop.
"""

import asyncio
import json
import logging
import threading

import websockets

log = logging.getLogger("signaling-client")


class SignalingClient:
    """WebSocket signaling client that runs in a background thread."""

    def __init__(self, server_url: str, room: str):
        self.server_url = server_url
        self.room = room
        self.ws = None
        self._loop = None
        self._thread = None
        self._on_offer = None
        self._on_answer = None
        self._on_candidate = None
        self._on_peer_joined = None
        self._on_peer_left = None
        self._on_ready = None
        self._connected = asyncio.Event()

    def on_offer(self, callback):
        """Register callback for received SDP offers: callback(sdp: str)"""
        self._on_offer = callback

    def on_answer(self, callback):
        """Register callback for received SDP answers: callback(sdp: str)"""
        self._on_answer = callback

    def on_candidate(self, callback):
        """Register callback for received ICE candidates: callback(ice: dict)"""
        self._on_candidate = callback

    def on_peer_joined(self, callback):
        """Register callback when a new peer joins the room: callback()"""
        self._on_peer_joined = callback

    def on_peer_left(self, callback):
        """Register callback when a peer leaves the room: callback()"""
        self._on_peer_left = callback

    def on_ready(self, callback):
        """Register callback when a peer signals it's ready: callback()"""
        self._on_ready = callback

    def start(self):
        """Start the signaling client in a background thread."""
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        log.info("Thread de sinalização iniciada")

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._connect_and_listen())

    async def _connect_and_listen(self):
        """Connect to signaling server and listen for messages."""
        retry_delay = 1
        max_retry = 10

        for attempt in range(max_retry):
            try:
                log.info("Conectando a %s (tentativa %d)", self.server_url, attempt + 1)
                async with websockets.connect(self.server_url) as ws:
                    self.ws = ws
                    retry_delay = 1  # reset on success

                    # Join the room
                    await ws.send(json.dumps({
                        "type": "join",
                        "room": self.room,
                    }))
                    log.info("Solicitou entrada na sala '%s'", self.room)

                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                        except json.JSONDecodeError:
                            continue

                        msg_type = msg.get("type")
                        log.debug("Recebido: %s", msg_type)

                        if msg_type == "joined":
                            log.info("Entrou na sala '%s' (%d peers)", msg["room"], msg["peers"])
                            self._connected.set()

                        elif msg_type == "peer-joined":
                            log.info("Novo peer na sala (%d peers)", msg["peers"])
                            if self._on_peer_joined:
                                self._on_peer_joined()

                        elif msg_type == "offer":
                            if self._on_offer:
                                self._on_offer(msg["sdp"])

                        elif msg_type == "answer":
                            if self._on_answer:
                                self._on_answer(msg["sdp"])

                        elif msg_type == "candidate":
                            if self._on_candidate:
                                self._on_candidate(msg["ice"])

                        elif msg_type == "ready":
                            log.info("Peer sinaliza pronto para receber")
                            if self._on_ready:
                                self._on_ready()

                        elif msg_type == "peer-left":
                            log.info("Peer saiu da sala (%d restantes)", msg["peers"])
                            if self._on_peer_left:
                                self._on_peer_left()

            except (websockets.ConnectionClosed, ConnectionRefusedError, OSError) as e:
                log.warning("Conexão perdida (%s). Reconectando em %ds...", e, retry_delay)
                self.ws = None
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 30)
            except Exception as e:
                log.error("Erro inesperado: %s", e, exc_info=True)
                break

        log.error("Máximo de tentativas de reconexão atingido")

    def send_sdp(self, sdp_type: str, sdp: str):
        """Send SDP offer or answer. Thread-safe."""
        self._send({
            "type": sdp_type,
            "sdp": sdp,
        })

    def send_ice_candidate(self, mlineindex: int, candidate: str):
        """Send an ICE candidate. Thread-safe."""
        self._send({
            "type": "candidate",
            "ice": {
                "sdpMLineIndex": mlineindex,
                "candidate": candidate,
            },
        })

    def _send(self, msg: dict):
        """Send a message via WebSocket. Thread-safe."""
        if self.ws and self._loop:
            asyncio.run_coroutine_threadsafe(
                self.ws.send(json.dumps(msg)),
                self._loop,
            )
        else:
            log.warning("Tentou enviar mensagem mas WebSocket não está conectado")

    def stop(self):
        """Stop the signaling client."""
        if self.ws and self._loop:
            asyncio.run_coroutine_threadsafe(self.ws.close(), self._loop)
        if self._loop:
            self._loop.call_soon_threadsafe(self._loop.stop)
        log.info("Cliente de sinalização encerrado")
