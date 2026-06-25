import httpx, asyncio

async def main():
    async with httpx.AsyncClient() as c:
        r = await c.get("http://localhost:8000/products/search",
                        params={"q": "", "lat": 43.6047, "lng": 1.4442, "radius": 50})
        d = r.json()
        print("Total products:", len(d))
        for p in d[:8]:
            print(f"  {p['name']} | {p['cheapest_price']}€ at {p['cheapest_store']}")

        r2 = await c.get("http://localhost:8000/products/search",
                         params={"q": "lait", "lat": 43.6047, "lng": 1.4442, "radius": 50})
        d2 = r2.json()
        print(f"\nSearch 'lait': {len(d2)} results")
        for p in d2:
            print(f"  {p['name']} | {p['cheapest_price']}€ at {p['cheapest_store']}")

asyncio.run(main())
