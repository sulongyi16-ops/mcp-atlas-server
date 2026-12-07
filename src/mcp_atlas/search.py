"""English and Chinese lexical discovery with conservative relevance rules."""
import json
import re

from .config import CATEGORY_KEYS, WEIGHTS, concept_rules, has_term, normalize

CONNECTIONS = {
    "remote": "remote", "remote url": "remote", "远程": "remote", "远程 url": "remote",
    "stdio": "stdio", "local": "stdio", "local / stdio": "stdio", "本地": "stdio",
    "本地命令 / stdio": "stdio", "loopback": "loopback", "local_bridge": "local_bridge",
    "self_hosted": "self_hosted", "directory_link": "directory_link",
    "registry_record": "registry_record", "installation_reference": "installation_reference", "unknown": "unknown",
}
AUTH = {
    key: key for key in ("oauth", "api_key", "token", "account", "database_credentials", "no_auth",
                         "conditional_no_auth", "unknown", "other_recorded", "recorded")
}
AUTH.update({"api key": "api_key", "none": "no_auth", "无需认证": "no_auth", "账号登录": "account"})
PRICING = {key: key for key in ("known_free", "paid_required", "trial_recorded", "terms_recorded", "unknown")}
PRICING.update({"free": "known_free", "免费": "known_free", "paid": "paid_required", "trial": "trial_recorded"})
FILTERS = {"category": CATEGORY_KEYS, "connection": CONNECTIONS, "auth": AUTH, "pricing": PRICING}


def filters_for(**filters):
    result = {}
    for key, value in filters.items():
        if value is None:
            continue
        table = FILTERS[key]
        canonical = table.get(normalize(value))
        if canonical is None:
            raise ValueError(f"Unknown {key} filter. Use one of: {', '.join(sorted(set(table.values())))}.")
        result[key] = canonical
    return result


def find_candidates(atlas, filters, query, *, task=False):
    """Rank only candidates with evidence of a name, keyword or mapped task match."""
    phrase = normalize(query)
    if not phrase:
        return [(json.loads(row["details"]), ["Matches requested filters"], 0)
                for row in sorted(atlas.candidates(filters), key=lambda r: (r["search_name"], r["details"]))]
    rules = concept_rules(phrase)
    if not task:
        rules = {topic: rule for topic, rule in rules.items() if phrase in rule["triggers"]}
    focus = list(dict.fromkeys(re.findall(r"[^\W_]+", phrase)))[:WEIGHTS["max_input_terms"]]
    if task:
        stop = {"a", "i", "the", "need", "help", "with", "for", "find", "to", "mcp", "tools", "tool",
                "want", "server", "servers", "my", "some", "that", "and", "can", "using", "please",
                "without", "free", "authentication", "use", "like", "prefer", "get", "work",
                "search", "collect", "read", "process", "docs", "access", "only", "support", "do"}
        focus = [word for word in focus if word not in stop and len(word) > 1]
    terms = list(dict.fromkeys([phrase, *focus, *(term for rule in rules.values() for term in rule["terms"])]))
    if not any(ch.isalnum() for ch in phrase):
        return []
    lexical = atlas.candidates(filters, terms)
    ranked = []
    for row in lexical:
        item = json.loads(row["details"])
        name = normalize(item["name"])
        aliases = {normalize(alias) for alias in item["aliases"]}
        corpus = row["search_body"]
        title = row["search_name"]
        score, reasons = 0, []
        if phrase == name:
            score += WEIGHTS["exact_name"]
            reasons.append("Exact formal name")
        elif phrase in aliases:
            score += WEIGHTS["exact_alias"]
            reasons.append("Exact archived alias")
        elif (name.startswith(phrase) or any(alias.startswith(phrase) for alias in aliases)) and len(phrase) >= 2:
            score += WEIGHTS["name_prefix"]
            reasons.append("Name or alias prefix")

        for topic, rule in rules.items():
            title_hits = [term for term in rule["terms"] if has_term(title, term)]
            content_hits = [term for term in rule["terms"] if has_term(corpus, term)]
            if title_hits or content_hits:
                score += min(WEIGHTS["concept_match_cap"],
                             WEIGHTS["name_match"] * len(title_hits) + WEIGHTS["content_match"] * len(content_hits))
                if item["category_zh"] in rule["categories"]:
                    score += WEIGHTS["category_match"]
                evidence = ", ".join((title_hits or content_hits)[:2])
                reasons.append(f"{topic}: archived matches for {evidence}")

        if not rules:
            term_hits = [word for word in focus if has_term(title, word) or has_term(corpus, word)]
            if has_term(title, phrase) or has_term(corpus, phrase):
                score += WEIGHTS["name_match"]
                reasons.append("Phrase occurs in archived title, scope or description")
            if focus and (len(term_hits) == len(focus) if not task else len(term_hits) >= min(2, len(focus))):
                score += WEIGHTS["content_match"] * min(len(term_hits), 3)
                reasons.append(f"Archived keyword matches: {', '.join(term_hits[:3])}")
            elif not task and len(focus) == 1 and len(phrase) >= 3 and phrase in title:
                score += WEIGHTS["content_match"]
                reasons.append("Partial match in tool name")
        if not reasons:
            continue
        if task:
            score += sum(field["state"] == "recorded" for field in item["official_fields"].values()) * WEIGHTS["official_field"]
        ranked.append((item, reasons, score))
    ranked.sort(key=lambda entry: (-entry[2], normalize(entry[0]["name"]), entry[0]["tool_id"]))
    return ranked


def short_result(item, sources, reasons):
    return {
        "tool_id": item["tool_id"], "name": item["name"], "summary": item["summary"][:300],
        "category": item["category"], "category_zh": item["category_zh"], "connection_types": item["connection_types"],
        "auth_status": item["auth_status"], "pricing_status": item["pricing_status"],
        "source_count": len(sources), "source_urls": [source["url"] for source in sources],
        "match_reason": reasons[:4],
    }


def search(atlas, query, category=None, connection_type=None, auth_requirement=None, pricing=None, limit=10, offset=0):
    filters = filters_for(category=category, connection=connection_type, auth=auth_requirement, pricing=pricing)
    if not normalize(query) and not filters:
        raise ValueError("Provide a search keyword or a filter. Use a category to browse.")
    ranked = find_candidates(atlas, filters, query)
    page = ranked[offset:offset + limit]
    sources = atlas.sources_for([item["tool_id"] for item, _, _ in page])
    return {
        "total_matches": len(ranked), "returned_count": len(page), "applied_filters": filters,
        "offset": offset, "next_offset": offset + len(page) if page and offset + len(page) < len(ranked) else None,
        "results": [short_result(item, sources[item["tool_id"]], why) for item, why, _ in page],
        "dataset_version": atlas.version,
    }
