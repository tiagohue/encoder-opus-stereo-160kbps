class TransmissionController:
    def __init__(self):
        self.running = False

    def start(self):
        self.running = True
        print("Transmissão iniciada")

    def stop(self):
        self.running = False
        print("Transmissão parada")

    def rodando(self):
        return self.running
