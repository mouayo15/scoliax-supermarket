import google.generativeai as genai
from app.config import settings

genai.configure(api_key=settings.gemini_api_key)

# Force dynamic retrieval so search always fires
tool = genai.protos.Tool(
    google_search_retrieval=genai.protos.GoogleSearchRetrieval(
        dynamic_retrieval_config=genai.protos.DynamicRetrievalConfig(
            mode=genai.protos.DynamicRetrievalConfig.Mode.MODE_DYNAMIC,
            dynamic_threshold=0.0,  # always search
        )
    )
)

model = genai.GenerativeModel("gemini-2.5-flash", tools=[tool])

response = model.generate_content(
    'Cherche le prix actuel du Nutella 400g sur le site carrefour.fr et lidl.fr. '
    'Donne-moi juste les prix trouvés en euros.'
)
print("Response:", response.text[:500])

cand = response.candidates[0]
if hasattr(cand, "grounding_metadata") and cand.grounding_metadata:
    gm = cand.grounding_metadata
    print("\nGrounding sources:")
    if hasattr(gm, "grounding_chunks"):
        for chunk in gm.grounding_chunks[:5]:
            print(" -", chunk)
    if hasattr(gm, "web_search_queries"):
        print("Search queries used:", gm.web_search_queries)
