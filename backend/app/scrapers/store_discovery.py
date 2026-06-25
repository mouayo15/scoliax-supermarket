"""Discover and populate stores from OpenStreetMap Overpass API."""
import httpx
from sqlalchemy.orm import Session

from app.models import Store

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
TARGET_CHAINS = ["Lidl", "Carrefour"]


async def discover_stores_france(db: Session) -> dict[str, int]:
    """
    Fetch all Lidl and Carrefour stores in France from OpenStreetMap.
    Inserts only stores that don't already exist (by coordinates).
    Returns dict of {chain_name: new_stores_added}.
    """
    brand_regex = "|".join(f"^{c}" for c in TARGET_CHAINS)
    query = f"""
[out:json][timeout:120];
area["ISO3166-1"="FR"]["admin_level"="2"]->.fr;
(
  node["shop"="supermarket"]["brand"~"{brand_regex}",i](area.fr);
  node["shop"="supermarket"]["name"~"{brand_regex}",i](area.fr);
);
out body;
"""
    print("[OSM] Querying Overpass API for stores in France…")
    async with httpx.AsyncClient(timeout=150) as client:
        resp = await client.post(OVERPASS_URL, data={"data": query})
        resp.raise_for_status()
        elements = resp.json().get("elements", [])

    print(f"[OSM] Got {len(elements)} elements from Overpass")

    stats: dict[str, int] = {c: 0 for c in TARGET_CHAINS}
    for el in elements:
        tags = el.get("tags", {})
        lat = el.get("lat")
        lng = el.get("lon")
        if lat is None or lng is None:
            continue

        brand = tags.get("brand") or tags.get("name", "")
        chain_name = next(
            (c for c in TARGET_CHAINS if c.lower() in brand.lower()), None
        )
        if not chain_name:
            continue

        # Skip duplicate (within ~100m)
        exists = (
            db.query(Store)
            .filter(
                Store.chain_name == chain_name,
                Store.lat.between(lat - 0.001, lat + 0.001),
                Store.lng.between(lng - 0.001, lng + 0.001),
            )
            .first()
        )
        if exists:
            continue

        addr_num = tags.get("addr:housenumber", "")
        addr_street = tags.get("addr:street", "")
        address = f"{addr_num} {addr_street}".strip() or "—"
        city = tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village") or "—"
        postal_code = tags.get("addr:postcode", "")
        name = tags.get("name") or f"{chain_name} {city}"

        store = Store(
            chain_name=chain_name,
            name=name,
            address=address,
            city=city,
            postal_code=postal_code,
            lat=lat,
            lng=lng,
            location=f"SRID=4326;POINT({lng} {lat})",
        )
        db.add(store)
        stats[chain_name] += 1

    db.commit()
    print(f"[OSM] New stores added: {stats}")
    return stats
