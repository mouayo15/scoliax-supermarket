from fastapi import APIRouter

router = APIRouter(prefix="/categories", tags=["categories"])

CATEGORIES = [
    {"slug": "produits_laitiers",  "label": "Produits laitiers", "icon": "🥛"},
    {"slug": "boulangerie",        "label": "Boulangerie",        "icon": "🥖"},
    {"slug": "viandes_poissons",   "label": "Viandes & Poissons", "icon": "🥩"},
    {"slug": "fruits_legumes",     "label": "Fruits & Légumes",   "icon": "🥦"},
    {"slug": "boissons",           "label": "Boissons",           "icon": "🧃"},
    {"slug": "epicerie",           "label": "Épicerie",           "icon": "🛒"},
    {"slug": "surgeles",           "label": "Surgelés",           "icon": "❄️"},
    {"slug": "hygiene_beaute",     "label": "Hygiène & Beauté",   "icon": "🧴"},
    {"slug": "entretien",          "label": "Entretien",          "icon": "🧹"},
    {"slug": "bebe",               "label": "Bébé",               "icon": "👶"},
]


@router.get("/")
def list_categories():
    return CATEGORIES
