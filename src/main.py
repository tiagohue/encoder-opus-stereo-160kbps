#!/usr/bin/env python3
"""
Encoder Opus Stereo 160kbps — Ponto de entrada principal.

Uso:
  python3 main.py [--device DEVICE] [--server URL] [--room ROOM] [--bitrate BPS]

Exemplos:
  # Encoder com device virtual (desenvolvimento)
  python3 main.py

  # Encoder com placa USB (produção na Orange Pi)
  python3 main.py --device alsa_input.usb-XXXX.analog-stereo

  # Conectar a servidor de sinalização remoto
  python3 main.py --server ws://192.168.1.100:8443 --room studio-1
"""

import argparse
import logging
import sys

from signaling_client import SignalingClient
from encoder import OpusEncoder

# Listar devices PulseAudio disponíveis
HELP_DEVICES = """
Para listar devices PulseAudio disponíveis:
  pactl list short sources

Para criar um device virtual de teste:
  pactl load-module module-null-sink sink_name=virtual_stereo
"""


def main():
    parser = argparse.ArgumentParser(
        description="Encoder Opus Stereo 160kbps via WebRTC (GStreamer webrtcbin)",
        epilog=HELP_DEVICES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--device",
        default="virtual_stereo.monitor",
        help="PulseAudio source device (default: virtual_stereo.monitor)",
    )
    parser.add_argument(
        "--server",
        default="ws://localhost:8443",
        help="URL do servidor de sinalização WebSocket (default: ws://localhost:8443)",
    )
    parser.add_argument(
        "--room",
        default="radio-encoder",
        help="Nome da sala de sinalização (default: radio-encoder)",
    )
    parser.add_argument(
        "--bitrate",
        type=int,
        default=160000,
        help="Bitrate do Opus em bps (default: 160000)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Ativar logs de debug detalhados",
    )
    parser.add_argument(
        "--test-src",
        action="store_true",
        help="Usar fonte de teste (440Hz L / 880Hz R) em vez de PulseAudio",
    )
    parser.add_argument(
        "--mp3-file",
        help="Caminho para um arquivo MP3 para usar como fonte de áudio estéreo",
    )
    parser.add_argument(
        "--disable-fec",
        action="store_true",
        help="Desativar o Forward Error Correction (FEC) do Opus para testes A/B de rede",
    )
    args = parser.parse_args()

    # Configure logging
    log_level = logging.DEBUG if args.debug else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(name)-18s] %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )

    log = logging.getLogger("main")

    log.info("=" * 60)
    log.info("Encoder Opus Stereo 160kbps — WebRTC")
    log.info("=" * 60)
    log.info("Device:   %s", "TEST SOURCE" if args.test_src else args.device)
    log.info("Server:   %s", args.server)
    log.info("Room:     %s", args.room)
    log.info("Bitrate:  %d bps (%d kbps)", args.bitrate, args.bitrate // 1000)
    log.info("="  * 60)

    # Create signaling client
    signaling = SignalingClient(
        server_url=args.server,
        room=args.room,
    )

    # Create encoder
    encoder = OpusEncoder(
        signaling=signaling,
        device=args.device,
        bitrate=args.bitrate,
        test_source=args.test_src,
        mp3_file=args.mp3_file,
        disable_fec=args.disable_fec,
    )

    # Start (blocks until Ctrl+C)
    try:
        encoder.start()
    except KeyboardInterrupt:
        log.info("Encerrando...")
    except Exception as e:
        log.error("Erro fatal: %s", e, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
