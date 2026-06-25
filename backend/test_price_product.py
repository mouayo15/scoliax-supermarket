import httpx

# Find a product that has prices
r = httpx.get("http://localhost:8000/products/search?q=nutella&lat=43.6&lng=1.44&radius=50")
products = r.json()
if not products:
    r = httpx.get("http://localhost:8000/products/search?q=&lat=43.6&lng=1.44&radius=50")
    products = r.json()

if products:
    pid = products[0]["id"]
    r2 = httpx.get(f"http://localhost:8000/products/{pid}/prices?lat=43.6&lng=1.44")
    print("Status:", r2.status_code)
    data = r2.json()
    if data:
        p = data[0]
        print("product_name:", p.get("product_name"))
        print("product_brand:", p.get("product_brand"))
        print("product_image_url:", p.get("product_image_url"))
        print("nutriscore_grade:", p.get("nutriscore_grade"))
        print("store:", p.get("store", {}).get("chain_name"))
    else:
        print("No price data for product", pid)
else:
    print("No products found")
