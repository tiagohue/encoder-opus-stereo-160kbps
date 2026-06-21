import asyncio
import websockets

clientes = set()


async def handler(websocket):
    clientes.add(websocket)
    print("Conectado")

    try:
        async for mensagem in websocket:
            for cliente in clientes:
                if cliente != websocket:
                    await cliente.send(mensagem)

    except Exception as erro:
        print(f"Erro: {erro}")

    finally:
        clientes.remove(websocket)
        print("Desconectado")


async def main():
    servidor = await websockets.serve(handler, "0.0.0.0", 8765)

    print("Servidor de sinalização iniciado")
    await servidor.wait_closed()


if __name__ == "__main__":
    asyncio.run(main())
