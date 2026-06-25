# Encoder Opus Stereo 160kbps — WebRTC (Grupo 1)

Este repositório contém a implementação do **Encoder de Rádio via WebRTC**, focado em transmitir áudio (Opus, estéreo a 160 kbps)

Toda a captação, codificação e negociação WebRTC roda nativamente em CLI Linux via GStreamer e Python (PyGObject), sem necessidade de um navegador.

## Requisitos e Instalação

1. Instale o Python 3.
2. Instale o GStreamer e os plugins necessários:
   ```bash
   sudo apt-get update
   sudo apt-get install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-gstreamer-1.0 gir1.2-gst-plugins-base-1.0 gstreamer1.0-tools gstreamer1.0-x gstreamer1.0-alsa gstreamer1.0-gl gstreamer1.0-gtk3 gstreamer1.0-qt5 gstreamer1.0-pulseaudio gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav libgirepository1.0-dev gcc libcairo2-dev pkg-config python3-dev
   ```
3. Instale as dependências Python:
   ```bash
   pip install -r requirements.txt
   ```

## 🚀 Como Executar

O sistema funciona em 3 etapas que podem ser executadas na mesma máquina ou em máquinas diferentes na rede:

### Passo 1: Iniciar o Servidor de Sinalização
Este servidor conecta o encoder aos receptores e intermedeia as mensagens de SDP e ICE.
```bash
python3 src/signaling_server.py
```
*(Ele ficará escutando na porta 8443).*

### Passo 2: Iniciar o Encoder
❗CUIDADO: som alto. 

Em um outro terminal, inicie o codificador principal, que conecta ao servidor de sinalização e começa a injetar o áudio.
```bash
python3 src/main.py --test-src
```
*(Por padrão, ele capta o áudio do PulseAudio).*

### Passo 3: Abrir o Receptor
Abra o arquivo `frontend/index.html` em qualquer navegador compatível (como Chrome ou Firefox) e clique em **Conectar**.
Você ouvirá o áudio e as barras de volume começarão a reagir instantaneamente.

## 🎤 Trabalhando com Dispositivos de Áudio (PulseAudio/ALSA)

O script permite direcionar exatamente de onde você quer captar o áudio. Útil para capturar de placas de som USB externas em vez do microfone padrão.

1. Liste seus dispositivos de entrada de áudio:
   ```bash
   pactl list short sources
   ```
2. Inicie o encoder apontando especificamente para o seu dispositivo (ex: seu microfone):
   ```bash
   python3 src/main.py --device RDPSource
   ```

**Dica para testes em ambiente local (Dispositivo Virtual)**:
Se quiser testar no seu PC sem vazar o som do microfone ambiente, crie uma "placa virtual":
```bash
pactl load-module module-null-sink sink_name=virtual_stereo
```
Depois inicie a música no seu PC e aponte a saída de áudio do aplicativo para o `virtual_stereo` pelo `pavucontrol`. Feito isso, rode o encoder capturando deste dispositivo:
```bash
python3 src/main.py --device virtual_stereo.monitor
```

## 🧪 Testes e Avaliações para Apresentação

Nosso projeto possui modos especiais focados em provar a funcionalidade para a avaliação em bancada:

### 1. Testar Estéreo Verdadeiro (Sem Downgrade de Fase)
Gera internamente tons de frequências completamente diferentes (440Hz na esquerda e 880Hz na direita). Serve para provar que a configuração WebRTC não está misturando os canais L/R.
```bash
python3 src/main.py --test-src
```

### 2. Transmitir Arquivo MP3 (Qualidade e Latência)
Se quiser testar sem configurar entradas do PC, passe um MP3 e injete-o na pipeline GStreamer localmente. Ideal para conferir a alta latência alvo de menos de 150ms.
```bash
python3 src/main.py --mp3-file "media/7 Nation Army  8D.mp3"
```

### 3. Teste de Estresse de Rede (Prova de Vida do FEC)
Criamos um script que simula uma rede danificada (5% de perda de pacotes `tc qdisc / netem`) para provar que a redundância `inband-fec` do Opus no GStreamer evita engasgos no áudio do receptor.

1. Inicie a música (passo 2 acima).
2. Em outro terminal, aplique o estresse na sua interface de rede:
   ```bash
   sudo scripts/network_stress_test.sh start 5
   ```
3. *Com a flag de FEC ativada na nossa pipeline, o ouvinte não sofrerá engasgos.*
4. Após o teste, normalize sua rede:
   ```bash
   sudo scripts/network_stress_test.sh stop
   ```
Caso queira provar que o teste funciona e o áudio falharia sem nossa correção, basta iniciar o encoder com:
```bash
python3 src/main.py --mp3-file "media/7 Nation Army  8D.mp3" --disable-fec
   ```
