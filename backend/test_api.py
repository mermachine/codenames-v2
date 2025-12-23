"""Quick API test."""
import httpx
import asyncio
import os

API_KEY = os.environ.get("OPENROUTER_API_KEY", "")

async def test():
    print("Testing OpenRouter API...")
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "mistralai/mistral-small-3.1-24b-instruct:free",
                    "messages": [
                        {"role": "user", "content": "Say 'hello' and nothing else."}
                    ],
                },
                timeout=30.0,
            )
            print(f"Status: {response.status_code}")
            print(f"Response: {response.text[:500]}")
        except Exception as e:
            print(f"Error: {type(e).__name__}: {e}")

asyncio.run(test())
