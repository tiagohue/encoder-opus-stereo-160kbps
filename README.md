# Encoder Opus Stereo 160kbps

## Simular a entrada em estereo:

Como alguns membros do trabalho não possuem dispositivo de entrada de audio estereo, ele será simulado da seguinte forma:

1. Instale o pavucontrol:
```
sudo apt install pavucontrol
```
2. Crie um dispositivo virtual para poder redirecionar o áudio:
```
pactl load-module module-null-sink sink_name=virtual_stereo
```

3. Verifique se o dispositivo virtual "virtual_stereo" foi criado:
```
pactl list short sources
```

4. Abra a interface do Pavucontrol e mude o dispositivo de saída para o virtual_stereo.

5. Toque a música em "8D" no arquivo 7 Nation Army 8D.mp3. E note, visualmente, no Pavucontrol se o áudio está saindo pelo dispositivo certo.

## Testar captura em arquivos: 

Após ter configurado o dispositivo de saída com sucesso, pode-se testar uma captura de audio simples direcionando-a para um arquivo teste.wav, para evitar microfonia.

OBS: cheque se tem o gst-launch-1.0 com ```gst-launch-1.0 --version```. Se não o tiver, instale-o.


### Testar captura simples em .wav (opcional)

1. Digite o comando:
```
gst-launch-1.0 \
pulsesrc device=virtual_stereo.monitor \
! audioconvert \
! wavenc \
! filesink location=teste.wav
```

2. Grave o que quizer e depois pare a gravação com Ctrl + C.

3. Altere o dispositivo de saída para um que consiga ouvir e toque o arquivo teste.wav.

### Testar captura em .opus 160 kbps estereo

1. Digite o comando:
```
gst-launch-1.0 \
pulsesrc device=virtual_stereo.monitor \
! audioconvert \
! audioresample \
! audio/x-raw,rate=48000,channels=2 \
! opusenc bitrate=160000 \
! oggmux \
! filesink location=teste.opus
```

2. Grave o que quizer e depois pare a gravação com Ctrl + C.

3. Você pode conferir se deu tudo certo checando se tem "bitrate: 160kb/s", "Audio: opus" e "stereo" ao executar o comando:
```
ffprobe teste.opus
```

4. Altere o dispositivo de saída para um que consiga ouvir e toque o arquivo teste.opus.
