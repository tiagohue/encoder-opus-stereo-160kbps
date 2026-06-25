#!/usr/bin/env python3
"""
Encoder Opus Stereo 160kbps via GStreamer webrtcbin.

Pipeline:
  pulsesrc → audioconvert → audioresample → opusenc → rtpopuspay → webrtcbin

O webrtcbin cuida de DTLS-SRTP, ICE e empacotamento RTP internamente.
A sinalização SDP/ICE é feita via WebSocket (signaling_client.py).
"""

import logging

import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstSdp", "1.0")
gi.require_version("GstWebRTC", "1.0")
from gi.repository import Gst, GstSdp, GstWebRTC, GLib

log = logging.getLogger("encoder")

# STUN server público do Google para NAT traversal
STUN_SERVER = "stun://stun.l.google.com:19302"


class OpusEncoder:
    """GStreamer pipeline encoder with WebRTC output."""

    def __init__(self, signaling, device="virtual_stereo.monitor", bitrate=160000,
                 test_source=False, mp3_file=None, disable_fec=False):
        """
        Args:
            signaling: SignalingClient instance
            device: PulseAudio source device name
            bitrate: Opus bitrate in bps (default 160000)
            test_source: if True, use audiotestsrc instead of pulsesrc (for testing)
            mp3_file: Path to an MP3 file to use as audio source
            disable_fec: If True, do not use inband FEC for Opus encoding
        """
        self.signaling = signaling
        self.device = device
        self.bitrate = bitrate
        self.test_source = test_source
        self.mp3_file = mp3_file
        self.disable_fec = disable_fec
        self.pipeline = None
        self.webrtcbin = None
        self.loop = None
        self._negotiation_done = False

    def _build_pipeline(self):
        """Construct the GStreamer pipeline."""
        if self.mp3_file:
            source_str = (
                f"filesrc location=\"{self.mp3_file}\" "
                f"! decodebin "
                f"! audioconvert "
                f"! audioresample "
                f"! audio/x-raw,rate=48000,channels=2,format=S16LE"
            )
            log.info(f"Usando arquivo MP3: {self.mp3_file}")
        elif self.test_source:
            # Test source: true stereo (440Hz L, 880Hz R) to prove no cross-talk
            source_str = (
                "audiotestsrc wave=sine freq=440 is-live=true volume=0.8 ! audiopanorama panorama=-1.0 ! mix. "
                "audiotestsrc wave=sine freq=880 is-live=true volume=0.2 ! audiopanorama panorama=1.0 ! mix. "
                "audiomixer name=mix "
                "! audioconvert "
                "! audioresample "
                "! audio/x-raw,rate=48000,channels=2,format=S16LE"
            )
            log.info("Usando fonte de teste Estéreo Real (440Hz L / 880Hz R)")
        else:
            source_str = (
                f"pulsesrc device={self.device} "
                f"! audioconvert "
                f"! audioresample "
                f"! audio/x-raw,rate=48000,channels=2,format=S16LE"
            )

        fec_str = "" if self.disable_fec else "inband-fec=true packet-loss-percentage=25 "
        
        pipeline_str = (
            f"{source_str} "
            f"! opusenc bitrate={self.bitrate} audio-type=generic {fec_str}"
            f"! rtpopuspay pt=111 "
            f"! application/x-rtp,media=audio,encoding-name=OPUS,payload=111,clock-rate=48000 "
            f"! webrtcbin name=sendrecv bundle-policy=max-bundle "
            f"  stun-server={STUN_SERVER}"
        )

        log.info("Construindo pipeline: %s", pipeline_str)
        self.pipeline = Gst.parse_launch(pipeline_str)

        if not self.pipeline:
            raise RuntimeError("Falha ao criar pipeline GStreamer")

        self.webrtcbin = self.pipeline.get_by_name("sendrecv")
        if not self.webrtcbin:
            raise RuntimeError("Falha ao encontrar webrtcbin na pipeline")

        # --- Connect webrtcbin signals ---

        # Called when webrtcbin needs to negotiate (create SDP offer)
        self.webrtcbin.connect("on-negotiation-needed", self._on_negotiation_needed)

        # Called when a new ICE candidate is found
        self.webrtcbin.connect("on-ice-candidate", self._on_ice_candidate)

        # Monitor ICE connection state
        self.webrtcbin.connect("notify::ice-connection-state", self._on_ice_state)

        # Monitor ICE gathering state
        self.webrtcbin.connect("notify::ice-gathering-state", self._on_ice_gathering_state)

        # Monitor pipeline errors
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", self._on_bus_error)
        bus.connect("message::warning", self._on_bus_warning)
        bus.connect("message::eos", self._on_bus_eos)
        bus.connect("message::state-changed", self._on_bus_state_changed)

        log.info("Pipeline construída com sucesso")

    def _on_negotiation_needed(self, webrtcbin):
        """Called when webrtcbin needs to negotiate — create SDP offer."""
        if self._negotiation_done:
            log.debug("Negociação já realizada, ignorando")
            return
        
        log.info("Negociação necessária — criando SDP offer")
        self._negotiation_done = True
        promise = Gst.Promise.new_with_change_func(self._on_offer_created)
        self.webrtcbin.emit("create-offer", None, promise)

    def _on_offer_created(self, promise):
        """Callback when SDP offer is created by GStreamer."""
        reply = promise.get_reply()
        offer = reply.get_value("offer")
        
        promise = Gst.Promise.new()
        self.webrtcbin.emit("set-local-description", offer, promise)
        
        sdp_text = offer.sdp.as_text()
        
        # SDP Mangling: Forçar stereo=1, sprop-stereo=1 e useinbandfec=1 para Opus
        import re
        # Substitui sprop-stereo=0 por 1 se existir
        sdp_text = re.sub(r'sprop-stereo=0', 'sprop-stereo=1', sdp_text)
        
        # Parâmetros Opus obrigatórios para o nosso pipeline
        opus_params = "stereo=1; sprop-stereo=1; useinbandfec=1"
        
        if "stereo=1" not in sdp_text:
            if "a=fmtp:111" in sdp_text:
                sdp_text = re.sub(r'(a=fmtp:111[^\r\n]*)', r'\1; ' + opus_params, sdp_text)
            else:
                sdp_text = re.sub(r'(a=rtpmap:111 opus/48000/2\r?\n)', r'\1a=fmtp:111 ' + opus_params + r'\r\n', sdp_text)
        elif "useinbandfec=1" not in sdp_text:
            # stereo já está mas FEC não — adicionar useinbandfec
            sdp_text = re.sub(r'(a=fmtp:111[^\r\n]*)', r'\1; useinbandfec=1', sdp_text)

        log.info("SDP Offer criado (%d bytes)", len(sdp_text))
        log.debug("SDP Offer:\n%s", sdp_text)
        
        self.signaling.send_sdp("offer", sdp_text)

    def _on_ice_candidate(self, webrtcbin, mlineindex, candidate):
        """Called when a new ICE candidate is discovered."""
        log.info("ICE candidate encontrado: %s", candidate[:60] if candidate else "empty")
        
        self.signaling.send_ice_candidate(mlineindex, candidate)

        # Workaround for WSL2 local testing:
        if candidate and " typ host " in candidate and " UDP " in candidate:
            parts = candidate.split()
            if len(parts) >= 6:
                parts[0] = "candidate:999"  # fake foundation
                parts[4] = "127.0.0.1"      # force localhost
                local_cand = " ".join(parts)
                log.info("Injetando candidato localhost para WSL: %s", local_cand[:60])
                self.signaling.send_ice_candidate(mlineindex, local_cand)

    def _on_ice_state(self, webrtcbin, pspec):
        """Monitor ICE connection state changes."""
        state = webrtcbin.get_property("ice-connection-state")
        state_name = GstWebRTC.WebRTCICEConnectionState(state).value_nick
        log.info("ICE connection state: %s", state_name)

        if state == GstWebRTC.WebRTCICEConnectionState.FAILED:
            log.error("ICE falhou — verificar conectividade de rede e STUN/TURN")
        elif state == GstWebRTC.WebRTCICEConnectionState.CONNECTED:
            log.info("✅ ICE conectado — áudio deve estar fluindo")

    def _on_ice_gathering_state(self, webrtcbin, pspec):
        """Monitor ICE gathering state."""
        state = webrtcbin.get_property("ice-gathering-state")
        state_name = GstWebRTC.WebRTCICEGatheringState(state).value_nick
        log.info("ICE gathering state: %s", state_name)

    def _on_bus_error(self, bus, msg):
        """Handle pipeline errors."""
        err, debug = msg.parse_error()
        log.error("Pipeline erro: %s\nDebug: %s", err.message, debug)
        if self.loop:
            self.loop.quit()

    def _on_bus_warning(self, bus, msg):
        """Handle pipeline warnings."""
        warn, debug = msg.parse_warning()
        log.warning("Pipeline aviso: %s\nDebug: %s", warn.message, debug)

    def _on_bus_eos(self, bus, msg):
        """Handle end-of-stream."""
        log.info("End of stream")
        if self.loop:
            self.loop.quit()

    def _on_bus_state_changed(self, bus, msg):
        """Log pipeline state changes (only for the pipeline itself)."""
        if msg.src == self.pipeline:
            old, new, pending = msg.parse_state_changed()
            log.info("Pipeline state: %s → %s", old.value_nick, new.value_nick)

    # --- Handle incoming signaling messages ---

    def handle_sdp_answer(self, sdp_text: str):
        """Process received SDP answer from remote peer."""
        log.info("SDP Answer recebido (%d bytes)", len(sdp_text))
        log.debug("SDP Answer:\n%s", sdp_text)

        res, sdpmsg = GstSdp.SDPMessage.new()
        GstSdp.sdp_message_parse_buffer(bytes(sdp_text, "utf-8"), sdpmsg)
        answer = GstWebRTC.WebRTCSessionDescription.new(
            GstWebRTC.WebRTCSDPType.ANSWER, sdpmsg
        )

        promise = Gst.Promise.new()
        self.webrtcbin.emit("set-remote-description", answer, promise)
        promise.interrupt()

        self._negotiation_done = True
        log.info("✅ SDP Answer aplicado — negociação completa")

    def handle_ice_candidate(self, ice: dict):
        """Process received ICE candidate from remote peer."""
        candidate = ice.get("candidate", "")
        sdp_mline_index = ice.get("sdpMLineIndex", 0)
        log.info("ICE candidate remoto recebido: %s", candidate[:60] if candidate else "empty")
        self.webrtcbin.emit("add-ice-candidate", sdp_mline_index, candidate)

    def _idle_create_offer(self, trigger_name):
        """Executes in GLib MainLoop to build pipeline and trigger a fresh negotiation."""
        log.info("Sinal recebido (trigger: %s)", trigger_name)
        log.info("Construindo pipeline para nova conexão WebRTC...")
        
        # Stop and destroy old pipeline if it exists
        if self.pipeline:
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = None
            self.webrtcbin = None
            
        self._negotiation_done = False
        
        # Rebuild pipeline completely to guarantee a 100% fresh WebRTC state
        self._build_pipeline()
        
        log.info("Iniciando pipeline (ON-DEMAND)...")
        self.pipeline.set_state(Gst.State.PLAYING)
        return False

    def _idle_peer_left(self):
        """Executes in GLib MainLoop when a peer leaves."""
        log.info("Peer saiu da sala. Destruindo pipeline para economizar recursos...")
        if self.pipeline:
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = None
            self.webrtcbin = None
        return False

    def _idle_handle_answer(self, sdp):
        """Executes in GLib MainLoop to handle SDP answer."""
        self.handle_sdp_answer(sdp)
        return False

    def _idle_handle_candidate(self, ice):
        """Executes in GLib MainLoop to handle ICE candidate."""
        self.handle_ice_candidate(ice)
        return False

    def start(self):
        """Start the GLib main loop and wait for connections."""
        Gst.init(None)

        # Register signaling callbacks (called from signaling thread)
        # We use GLib.idle_add to safely run the actual handlers in the GLib MainLoop thread
        self.signaling.on_answer(
            lambda sdp: GLib.idle_add(self._idle_handle_answer, sdp)
        )
        self.signaling.on_candidate(
            lambda ice: GLib.idle_add(self._idle_handle_candidate, ice)
        )
        self.signaling.on_ready(
            lambda: GLib.idle_add(self._idle_create_offer, "ready")
        )
        self.signaling.on_peer_left(
            lambda: GLib.idle_add(self._idle_peer_left)
        )

        # Start the signaling client (background thread)
        self.signaling.start()

        log.info("Serviço iniciado. Aguardando conexão do navegador (Sinal 'ready')...")
        if self.test_source:
            log.info("Fonte: TESTE (440Hz Sine Wave)")
        else:
            log.info("Device de captura: %s", self.device)
        log.info("Bitrate Opus: %d bps", self.bitrate)

        # Run GLib main loop
        self.loop = GLib.MainLoop()
        try:
            self.loop.run()
        except KeyboardInterrupt:
            log.info("Interrompido pelo usuário")
        finally:
            self.stop()

    def stop(self):
        """Stop pipeline and cleanup."""
        log.info("Parando encoder...")
        if self.pipeline:
            self.pipeline.set_state(Gst.State.NULL)
        if self.signaling:
            self.signaling.stop()
        if self.loop and self.loop.is_running():
            self.loop.quit()
        log.info("Encoder parado")
