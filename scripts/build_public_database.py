#!/usr/bin/env python3
"""Build the minimized public index from a read-only formal Atlas index."""
import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit, urlunsplit

from build_database import SCHEMA, dump
from mcp_atlas.config import normalize
from mcp_atlas.database import connect_readonly

WITHHELD = "Archived detail omitted from the minimized release; consult the cited public source."
RELEASE = "com5507-public-minimized-2026-12-07"
PLAIN = re.compile(r"[\w .+&()'’/·:!?,@#-]{1,180}", re.UNICODE)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z))?")
SECRET_SEGMENT = re.compile(r"(?i)(?:ghp_|github_pat_|npm_|sk-live|sk-proj-|password=|token=|api[_-]?key=)")
REPO = re.compile(r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?")


def text_label(value):
    if not isinstance(value, str) or EMAIL.search(value) or SECRET_SEGMENT.search(value):
        return ""
    # A label can contain Unicode names, but never markup, control characters, or URL schemes.
    if len(value) > 180 or "://" in value or any(not char.isprintable() or char in "<>{}" for char in value):
        return ""
    return value.strip()


def url(value, *, github=False):
    if not value:
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (parts.scheme not in {"https", "http"} or parts.username or parts.password
                or parts.port or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host)
                or host.endswith((".example", ".invalid", ".local", ".internal"))
                or SECRET_SEGMENT.search(unquote(parts.path)) or EMAIL.search(unquote(parts.path))):
            return None
    except ValueError:
        return None
    if github and (host not in {"github.com", "www.github.com"} or not REPO.fullmatch(parts.path)):
        return None
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def archive_status(field, value=None):
    result = {"state": field["state"], "value": value}
    if field["value"] is not None and value is None:
        result["evidence_note"] = WITHHELD
    return result


def dated(value):
    return value if isinstance(value, str) and DATE.fullmatch(value) else None


def profile_record(profile):
    names = [clean for name in profile["aliases"] if (clean := text_label(name))]
    name = text_label(profile["name"]) or profile["tool_id"]
    tags = [tag for tag in profile["tags"] if len(tag) <= 64 and PLAIN.fullmatch(tag) and text_label(tag)]
    summary = " · ".join([profile["category"], *tags])
    result = {key: profile[key] for key in (
        "tool_id", "category", "category_zh", "connection_types", "connection_status",
        "auth_status", "auth_methods", "pricing_status",
    )}
    result.update(
        name=name, aliases=names, tags=tags, summary=summary, classification_version=RELEASE,
        enriched_category=None, connection_label_original=" · ".join(profile["connection_types"]),
        repository_url=url(profile["repository_url"], github=True),
        official_documentation_url=url(profile["official_documentation_url"]),
        pricing_evidence_url=url(profile["pricing_evidence_url"]),
        trial_evidence_url=url(profile["trial_evidence_url"]),
        official_review_date=dated(profile["official_review_date"]),
        collected_at_utc=[date for value in profile["collected_at_utc"] if (date := dated(value))],
        identity_status="confirmed_shared_project" if profile["confirmed_project_id"] else "archived_profile",
        confirmed_project_id=None, evidence={"release": RELEASE},
    )
    for key in ("category_basis", "connection_basis", "license", "recorded_installation", "configuration_examples"):
        result[key] = archive_status(profile[key])
    facets = {
        "authentication": ", ".join(profile["auth_methods"]) if profile["auth_status"] != "unknown" else None,
        "pricing": profile["pricing_status"] if profile["pricing_status"] != "unknown" else None,
    }
    result["official_fields"] = {
        key: archive_status(field, facets.get(key))
        for key, field in profile["official_fields"].items()
    }
    return result


def source_record(source, link):
    result = {
        "platform": source["platform"], "url": link,
        "original_name": text_label(source["original_name"]), "source_record_id": source["source_record_id"],
        "collected_at_utc": dated(source["collected_at_utc"]) or "",
        "documentation_url": url(source["documentation_url"]),
        "repository_url": url(source["repository_url"], github=True), "repository_key": None,
        "license_source_label": "", "repository_subpath": None,
        "tool_count_reported": source["tool_count_reported"], "evidence": {"source_url": link},
    }
    for key in (
        "original_category", "archived_description", "documentation_state", "license", "installation",
        "connection_evidence", "configuration_auth_field_names", "identity_evidence",
    ):
        result[key] = archive_status(source[key])
    return result


def build(formal, destination):
    """Use a fresh database so private text cannot survive in SQLite or FTS pages."""
    with closing(connect_readonly(formal)) as orig, closing(sqlite3.connect(destination)) as db:
        db.executescript(SCHEMA)
        db.execute("""CREATE VIRTUAL TABLE tool_search USING fts5(
                     tool_id UNINDEXED, names, body, tokenize='unicode61', prefix='2 3 4')""")
        for (payload,) in orig.execute("SELECT details FROM tools ORDER BY id"):
            item = profile_record(json.loads(payload))
            key = item["tool_id"]
            names = normalize(" ".join([item["name"], *item["aliases"]]))
            repo = (item["repository_url"] or "").rsplit("/", 1)[-1].replace("-", " ")
            body = normalize(" ".join([item["summary"], item["category_zh"], repo]))
            db.execute("INSERT INTO tools VALUES (?,?,?,?,?,?,?,?,?)", (
                key, item["name"], normalize(item["name"]), item["category_zh"], names, body,
                item["auth_status"], item["pricing_status"], dump(item)))
            db.execute("INSERT INTO tool_search VALUES (?,?,?)", (key, names, body))
            db.executemany("INSERT INTO facets VALUES (?,?,?)", [
                (key, kind, value) for kind, values in (
                    ("auth", item["auth_methods"]), ("connection", item["connection_types"]))
                for value in sorted(set(values))
            ])
        for raw, key, payload in orig.execute("SELECT url,tool_id,payload FROM tool_sources ORDER BY url"):
            link = url(raw)
            if link != raw:
                raise ValueError("A provenance URL needs a separate publication decision")
            item = source_record(json.loads(payload), link)
            db.execute("INSERT INTO tool_sources VALUES (?,?,?,?,?)",
                       (link, key, item["platform"], item["source_record_id"], dump(item)))
        inventory = [tuple(row) for row in orig.execute("SELECT * FROM source_inventory ORDER BY name")]
        db.executemany("INSERT INTO source_inventory VALUES (?,?,?,?,?)", inventory)
        meta = {
            "dataset_version": RELEASE, "classification_version": RELEASE, "release_scope": "public-minimized",
            "fts5": True,
            "tool_profiles": db.execute("SELECT count(*) FROM tools").fetchone()[0],
            "baseline_details": db.execute("SELECT count(*) FROM tool_sources").fetchone()[0],
            "baseline_sources": sum(bool(row[2]) for row in inventory), "all_sources": len(inventory),
            "supplement_records_aggregate_only": sum(row[3] + row[4] for row in inventory),
            "combined_source_records_aggregate_only": sum(row[1] for row in inventory),
        }
        db.executemany("INSERT INTO metadata VALUES (?,?)", [(key, dump(value)) for key, value in meta.items()])
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Public database failed integrity checks")
        db.commit()
    return meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--formal-db", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a fresh output path")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent) as work:
        temp = Path(work) / "atlas.sqlite"
        meta = build(args.formal_db, temp)
        temp.rename(args.out)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
