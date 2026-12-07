"""Load the versioned search vocabulary and scoring configuration."""
import json
import re
import unicodedata
from importlib.resources import files


def load(name):
    return json.loads(files("mcp_atlas").joinpath("config", name).read_text(encoding="utf-8"))


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def has_term(text, term):
    """Apply token boundaries to Latin words and substring matching to CJK."""
    if not term:
        return False
    if any(ord(letter) >= 0x3400 for letter in term):
        return term in text
    return bool(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text))


TAXONOMY = load("taxonomy.json")
KEYWORDS = load("keyword_mapping.json")
WEIGHTS = load("ranking_config.json")
CATEGORY_KEYS = {normalize(label): key for key, label in TAXONOMY.items()}
CATEGORY_KEYS.update({normalize(key): key for key in TAXONOMY})
CATEGORY_KEYS.update({"database": "数据库", "development": "开发工具", "search": "搜索与研究"})


def concept_rules(text):
    return {topic: rule for topic, rule in KEYWORDS.items()
            if any(has_term(text, trigger) for trigger in rule["triggers"])}
