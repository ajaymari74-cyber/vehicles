"""Small standalone WebSocket test client script for manual Daphne testing."""
import asyncio
import json
import sys

import websockets


async def main(token: str, url: str = "ws://127.0.0.1:8000/ws/updates/") -> None:
    full_url = f"{url}?token={token}"
    print(f"Connecting to {full_url} ...")
    async with websockets.connect(full_url) as ws:
        await ws.send(json.dumps({"action": "ping"}))
        while True:
            msg = await ws.recv()
            print("EVENT:", msg)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/ws_test_client.py <JWT_ACCESS_TOKEN>")
        sys.exit(1)
    asyncio.run(main(sys.argv[1]))
