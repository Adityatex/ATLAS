import asyncio
from mcp.client.sse import sse_client
import httpx

async def run():
    print("Testing SSE...")
    try:
        async with sse_client('http://127.0.0.1:9000/mcp') as (read, write):
            print('connected via SSE!')
    except Exception as e:
        print(f"SSE Error: {e}")

    print("Testing GET...")
    try:
        r = httpx.get('http://127.0.0.1:9000/mcp')
        print("GET /mcp:", r.status_code, r.text)
    except Exception as e:
        print(f"GET Error: {e}")
        
    print("Testing POST...")
    try:
        r = httpx.post('http://127.0.0.1:9000/mcp', json={"jsonrpc": "2.0", "id": 0, "method": "tools/list"})
        print("POST /mcp:", r.status_code, r.text)
    except Exception as e:
        print(f"POST Error: {e}")

asyncio.run(run())
