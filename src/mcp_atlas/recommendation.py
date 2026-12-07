"""Deterministic task recommendations from archived capability evidence."""
import re

from .config import normalize
from .search import filters_for, find_candidates, short_result

FREE = re.compile(r"\b(?:only free|free (?:tools?|servers?|plan|tier|only|web search|mcp)|at no cost|without paying)\b|免费")
NO_AUTH = re.compile(r"\b(?:no auth(?:entication)?|no login|without (?:auth(?:entication)?|logging in|signing in))\b|无需(?:认证|登录)|免(?:登录|认证)")


def recommend(atlas, task, preferred_category=None, preferred_connection_type=None,
              prefer_free=False, prefer_no_auth=False, limit=5):
    text = normalize(task)
    if not text:
        raise ValueError("Describe the task you want the tool to perform.")
    explicit_free = prefer_free or bool(FREE.search(text))
    explicit_no_auth = prefer_no_auth or bool(NO_AUTH.search(text))
    topics = NO_AUTH.sub(" ", FREE.sub(" ", text))
    filters = filters_for(category=preferred_category, connection=preferred_connection_type,
                          auth="no_auth" if explicit_no_auth else None, pricing="known_free" if explicit_free else None)
    ranked = find_candidates(atlas, filters, topics, task=True) if topics.strip() else []
    selection = ranked[:limit]
    sources = atlas.sources_for([item["tool_id"] for item, _, _ in selection])
    relax = [
        "Remove the " + key + " constraint to see more candidates."
        for key in filters
    ] if len(selection) < limit else []
    if not selection:
        relax.append("Try a concrete capability, such as web search, filesystem or database.")
    return {
        "total_matches": len(ranked), "returned_count": len(selection), "applied_filters": filters,
        "results": [
            {**short_result(item, sources[item["tool_id"]], reasons), "relevance_score": score}
            for item, reasons, score in selection
        ],
        "insufficient_results": len(selection) < limit, "suggestions": relax,
        "ranking_basis": "Archived text, task keywords, category alignment and availability of recorded fields. "
                         "Relevance does not measure runtime quality, security, speed or accuracy.",
        "dataset_version": atlas.version,
    }
