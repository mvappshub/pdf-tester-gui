import asyncio
from src.openrouter_client import OpenRouterClient

async def test_json():
    client = OpenRouterClient()
    prompt = """You are an expert AI assistant. Return a JSON object with tracks. Example: {"tracks": [{"side": "A", "position": 1, "title": "Test", "duration": "01:23"}]}

Text: Side A: 1. Test Track - 01:23"""
    
    print("Testing with JSON prompt...")
    result = await client.get_completion('mistralai/mistral-7b-instruct:free', prompt)
    print('Result:', result)

if __name__ == "__main__":
    asyncio.run(test_json())
