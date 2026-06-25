import httpx

BASE = "http://localhost:8000"
tests = [
    f"{BASE}/categories/",
    f"{BASE}/stores/nearby?lat=43.6&lng=1.44&radius=50",
    f"{BASE}/products/search?q=nutella&lat=43.6&lng=1.44&radius=50",
    f"{BASE}/products/search?q=&lat=43.6&lng=1.44&radius=50",
]
for url in tests:
    r = httpx.get(url)
    path = url.replace(BASE, "")[:50]
    body = r.json()
    if isinstance(body, list):
        print(f"{r.status_code}  {path}  -> {len(body)} items")
        if body:
            first = body[0]
            if "name" in first:
                print(f"     first: {first['name']} | {first.get('cheapest_price','?')} EU | img={bool(first.get('image_url'))}")
    else:
        print(f"{r.status_code}  {path}  -> {str(body)[:80]}")
