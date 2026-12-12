"""Offline/optional LLM query extraction and cosine-similarity advisory search."""
import math
import os
from dotenv import load_dotenv

from advisories import ADVISORIES
from mock_llm import mock_embed, mock_parse_trip_request
from schemas import TripQuery

load_dotenv()


def extract_trip_query(text: str) -> TripQuery:
    """Parse free-text trip search into a validated TripQuery."""
    mode = os.getenv("LLM_MODE", "mock").strip().lower()
    if mode == "mock":
        raw_json = mock_parse_trip_request(text)
        if not raw_json or not raw_json.strip():
            raise ValueError("Model returned an empty response")
        return TripQuery.model_validate_json(raw_json)

    raise ValueError(f"Unsupported LLM_MODE: {mode}")


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Return cosine similarity between two numeric vectors (0.0 if either is zero)."""
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(y * y for y in b))
    if mag_a == 0.0 or mag_b == 0.0:
        return 0.0
    return dot / (mag_a * mag_b)


def search_advisories(query_text: str, top_k: int = 3) -> list[dict]:
    """Rank passenger advisories by cosine similarity using mock_embed."""
    query_vec = mock_embed(query_text)
    scored: list[dict] = []
    for adv in ADVISORIES:
        doc_vec = mock_embed(f"{adv['title']} {adv['text']}")
        score = round(cosine_similarity(query_vec, doc_vec), 4)
        scored.append({"id": adv["id"], "title": adv["title"], "score": score})

    scored.sort(key=lambda item: (-item["score"], item["id"]))
    return scored[:top_k]
