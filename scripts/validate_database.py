#!/usr/bin/env python3
"""Check the built database and optionally compare every formal profile and source."""
import argparse
import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from mcp_atlas.database import Atlas, connect_readonly


def verify(path, workbooks=None):
    atlas = Atlas(path)
    with closing(connect_readonly(path)) as db:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = db.execute("PRAGMA foreign_key_check").fetchall()
        tools = [json.loads(row[0]) for row in db.execute("SELECT details FROM tools")]
        ids = [row["tool_id"] for row in tools]
        sources = atlas.sources_for(ids)
        source_count = db.execute("SELECT count(*) FROM tool_sources").fetchone()[0]
        fts_count = db.execute("SELECT count(*) FROM tool_search").fetchone()[0] if atlas.fts5 else None
        signals = dict(db.execute("SELECT pricing_status,count(*) FROM tools GROUP BY 1"))
        auth = dict(db.execute("SELECT auth_status,count(*) FROM tools GROUP BY 1"))

    memberships = {tuple(sorted(s["url"] for s in sources[tool["tool_id"]])): tool for tool in tools}
    assert all(memberships) and len(memberships) == len(tools)
    assert integrity == "ok" and not foreign_keys
    assert len(tools) == atlas.metadata["tool_profiles"] and source_count == atlas.metadata["baseline_details"]
    assert sum(len(items) for items in sources.values()) == source_count
    assert fts_count is None or fts_count == len(tools)
    assert sum(t["category_zh"] == "待分类" for t in tools) == atlas.metadata["baseline_unclassified"]
    assert sum(t["enriched_category"] is not None for t in tools) == atlas.metadata["enrichment_linked"]
    assert sum(bool(t["enriched_category"] and t["enriched_category"]["state"] == "reviewed") for t in tools) == atlas.metadata["enrichment_classified"]
    baseline = Counter(tool["category_zh"] for tool in tools)
    match_count = source_matches = 0
    field_differences = []
    if workbooks:
        # Import the offline-only workbook helpers only for external parity verification.
        from build_database import COMPARE, as_text, members, rows, url
        for _, row in rows(workbooks / COMPARE, "工具目录"):
            key = tuple(sorted(link for _, link in members(row["来源页面 URL"])))
            item = memberships[key]
            match_count += 1
            for field, want in (
                ("name", row["对比选项"]), ("summary", as_text(row["任务简介"])),
                ("connection_label_original", as_text(row["接入方式筛选"])),
                ("category_zh", row["主分类"]), ("official_documentation_url", url(row["官方接入指南"])),
            ):
                if item[field] != want:
                    field_differences.append({"tool_id": item["tool_id"], "field": field})
        expected = {row["采集页面 URL"]: (row["来源目录"], row["目录原名称"])
                    for _, row in rows(workbooks / COMPARE, "来源详情")}
        for group in sources.values():
            for source in group:
                assert expected.pop(source["url"]) == (source["platform"], source["original_name"])
                source_matches += 1
        assert not expected and match_count == len(tools) and not field_differences

    report = {"integrity": integrity, "foreign_key_errors": len(foreign_keys), "tool_profiles": len(tools),
              "source_pages": source_count, "fts_rows": fts_count, "category_counts": baseline,
              "formal_profiles_verified": match_count, "formal_source_rows_verified": source_matches,
              "formal_profile_field_differences": field_differences,
              "authentication_status_counts": auth, "pricing_status_counts": signals,
              "dataset_version": atlas.version}
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, required=True)
    cli.add_argument("--workbooks", type=Path)
    args = cli.parse_args()
    print(json.dumps(verify(args.db, args.workbooks), ensure_ascii=False, indent=2))
