class AudioStream:
    def __init__(self):
        self.running = False

    async def start(self):
        self.running = True
        print("Transmissão iniciada")

    async def stop(self):
        self.running = False
        print("Transmissão encerrada")

    def is_running(self):
        return self.running
