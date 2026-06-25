import httpx

r = httpx.get("http://localhost:8000/stores/nearby?lat=43.6&lng=1.44&radius=50")
print("Status:", r.status_code)
stores = r.json()
print("Stores returned:", len(stores))
for s in stores:
    print(f"  {s['chain_name']} | {s['name']} | dist={s['distance_km']}km")
