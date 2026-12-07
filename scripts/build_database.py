#!/usr/bin/env python3
"""Build a new query database from the formal COM5507 workbooks and archive.

The comparison worksheet supplies the profile fields. Source URL membership is
validated against both the detail worksheet and saved SQLite. The website is
used only to interpret historical enrichment IDs. The import never opens a
network connection and never writes to a source archive.
"""
import argparse
import hashlib
import json
import re
import os
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

from openpyxl import load_workbook

from mcp_atlas.config import TAXONOMY, normalize
from mcp_atlas.database import connect_readonly

ROOT = Path(__file__).resolve().parents[1]
CLEAN = "COM5507_MCP_Cleaned.xlsx"
COMPARE = "COM5507_MCP_Tool_Comparison.xlsx"
CODEBOOK = "COM5507_MCP_Codebook.xlsx"
ENRICHMENT = "COM5507_MCP_Classification_Enrichment.xlsx"
DATASET = "com5507-formal-2026-11-16"
ENRICHMENT_VERSION = "com5507-classification-review-2026-11-17"
SCHEMA = """
PRAGMA foreign_keys=ON;
PRAGMA user_version=1;
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE tools (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL,
    base_category TEXT NOT NULL, search_name TEXT NOT NULL, search_body TEXT NOT NULL,
    auth_status TEXT NOT NULL, pricing_status TEXT NOT NULL, details TEXT NOT NULL
);
CREATE INDEX tool_name_index ON tools(name_key);
CREATE INDEX tool_category_index ON tools(base_category);
CREATE TABLE facets (
    tool_id TEXT REFERENCES tools(id), kind TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY (tool_id, kind, value)
);
CREATE INDEX facet_lookup ON facets(kind, value, tool_id);
CREATE TABLE tool_sources (
    url TEXT PRIMARY KEY, tool_id TEXT NOT NULL REFERENCES tools(id),
    platform TEXT NOT NULL, source_record_id TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE INDEX tool_sources_by_id ON tool_sources(tool_id, platform, url);
CREATE TABLE source_inventory (
    name TEXT PRIMARY KEY, total INTEGER NOT NULL, baseline INTEGER NOT NULL,
    cards INTEGER NOT NULL, rechecked INTEGER NOT NULL
);
"""

NO_VALUE = {"待核对", "待核验", "待补", "未知", "未采到用途标签", "未采到额外收录说明"}
MODE = {
    "本地命令 / stdio": "stdio", "远程 URL": "remote",
    "本机 URL": "loopback", "本地桥接": "local_bridge",
    "自托管 HTTP": "self_hosted", "自托管 HTTP / SSE": "self_hosted",
    "自托管 SSE": "self_hosted", "目录连接入口": "directory_link",
    "server.json 记录": "registry_record", "安装参考": "installation_reference",
    "未检出明确接入方式": "unknown", "配置形式未明": "unknown",
    "源站暂缺服务详情": "unknown",
}


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def rows(path, sheet, header=5):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        stream = book[sheet].iter_rows(min_row=header, values_only=True)
        columns = next(stream)
        return [(number, dict(zip(columns, row))) for number, row in enumerate(stream, header + 1) if row[0] is not None]
    finally:
        book.close()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def as_text(value):
    return str(value).strip() if value is not None else ""


def field(value):
    """Preserve the difference between field omission and explicit evidence states."""
    text = as_text(value)
    if not text:
        return {"state": "not_collected", "value": None}
    if text in NO_VALUE:
        return {"state": "unverified", "value": None, "source_label": text}
    if text in {"本来源未采此字段", "未采集此字段"}:
        return {"state": "not_collected", "value": None, "source_label": text}
    if text.startswith(("未检出", "页面未检出", "解析未检出", "网页字段缺失")):
        return {"state": "not_detected", "value": None, "source_label": text}
    if text.startswith(("网页明确未提供", "未作声明", "未提供")):
        return {"state": "not_provided", "value": None, "source_label": text}
    return {"state": "recorded", "value": text}


def url(value):
    text = as_text(value)
    parsed = urlsplit(text)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        return None
    return text


def members(value):
    pairs = []
    for entry in as_text(value).splitlines():
        platform, delimiter, link = entry.partition(" · ")
        if not delimiter or not url(link):
            raise ValueError(f"Invalid workbook source membership: {entry!r}")
        pairs.append((platform, link))
    if not pairs or len({link for _, link in pairs}) != len(pairs):
        raise ValueError("Missing or repeated links in a profile")
    return sorted(pairs)


def stable_id(prefix, value):
    return prefix + hashlib.sha256(dump(value).encode("utf-8")).hexdigest()[:24]


def key_rows(items, key):
    out = {}
    for item in items:
        token = key(item)
        if token in out:
            raise ValueError(f"Duplicate stable key: {token}")
        out[token] = item
    return out


def parse_enrichment(workbook, archive, profiles):
    with ZipFile(archive) as zipped:
        original = zipped.read("catalog.js").decode("utf-8-sig")
    prefix = re.match(r"\s*window\.MCP_ATLAS_DATA\s*=\s*", original)
    if prefix is None:
        raise ValueError("Unrecognized archived website data format")
    payload, _ = json.JSONDecoder().raw_decode(original, prefix.end())
    website = key_rows(payload["profiles"], lambda row: row["id"])
    if {tuple(sorted(source["url"] for source in row["sources"])) for row in website.values()} != profiles.keys():
        raise ValueError("Archived website profile memberships differ from the formal workbook")
    verified = {}
    for line, row in rows(workbook, "370条复核记录", 1):
        original_profile = website[row["图鉴 ID"]]
        links = tuple(sorted(source["url"] for source in original_profile["sources"]))
        formal_profile = profiles[links][1]
        label = row["本轮主类"]
        if (row["工具"] != formal_profile["对比选项"] or original_profile["name"] != row["工具"]
                or formal_profile["主分类"] != row["原主类"] or row["原主类"] != "待分类"
                or row["原目录链接"] not in links or label not in TAXONOMY or links in verified
                or ({ "已补主类": label != "待分类", "仍待分类": label == "待分类" }.get(row["结论"]) is not True)):
            raise ValueError(f"Unverified enrichment row {line}")
        verified[links] = {
            "version": ENRICHMENT_VERSION, "label": TAXONOMY[label], "label_zh": label,
            "state": "pending" if label == "待分类" else "reviewed",
            "archive_profile_id": row["图鉴 ID"], "source_url": row["原目录链接"],
            "evidence": as_text(row["依据"]), "registry_url": url(row["Registry 入口"]),
            "workbook": ENRICHMENT, "worksheet": "370条复核记录", "row": line,
        }
    if verified.keys() != {key for key, (_, row) in profiles.items() if row["主分类"] == "待分类"}:
        raise ValueError("Enrichment does not reconcile to the formal unclassified cohort")
    return verified


def auth_facets(row):
    label = field(row["认证筛选（官方）"])["value"]
    evidence = field(row["认证要求（官方）"])
    if not label or evidence["state"] != "recorded":
        return "unknown", ["unknown"]
    folded = normalize(label)
    for negative in ("免登录", "免账号", "无需登录", "无需账号"):
        folded = folded.replace(negative, "")
    methods = [key for key, pattern in {
        "oauth": r"oauth", "api_key": r"api key",
        "token": r"token|\bpat\b", "account": r"账号|登录|授权",
        "database_credentials": r"数据库凭据",
    }.items() if re.search(pattern, folded)]
    # Path-specific opt-outs are not sufficient for globally unauthenticated use.
    if "免登录" in label or "无独立 MCP 认证" in label:
        return "conditional_no_auth", [*methods, "conditional_no_auth"]
    if label in {"无需认证", "无认证", "免认证"}:
        return "no_auth", ["no_auth"]
    return "recorded", methods or ["other_recorded"]


def pricing_status(value):
    # Deliberately narrow: weak clues such as "no payment card" do not establish a free plan.
    if field(value)["state"] != "recorded":
        return "unknown"
    text = normalize(value)
    if any(phrase in text for phrase in (
        "free 和 pro 均可接入", "free 每月含",
        "免费及付费账户均可连接", "mcp 接入和 dns 设置免费", "连接和调用 mcp 工具免费",
        "免费档每月 3,000 封",
    )):
        return "known_free"
    if "确需要付费套餐" in text:
        return "paid_required"
    if ("试用" in text or "trial" in text) and "天" in text:
        return "trial_recorded"
    if any(phrase in text for phrase in ("待核实", "未明确", "未找到", "未列", "未检出")):
        return "unknown"
    return "terms_recorded"


def make_source(line, row, clean):
    link = row["采集页面 URL"]
    license_value = field(row["许可证原值"])
    if row["许可证状态"] == "两处值冲突":
        license_value.update(state="conflict", evidence_note="Different license statements in archived source")
    elif license_value["value"] is None:
        license_value = field(row["许可证状态"])
    details = {
        "platform": row["来源目录"], "url": link, "original_name": row["目录原名称"],
        "source_record_id": stable_id("src-", link), "collected_at_utc": as_text(row["采集时间（UTC）"]),
        "original_category": field(row["原站分类"]), "archived_description": field(row["来源简介"]),
        "documentation_url": url(row["文档 URL"]), "documentation_state": field(row["文档链接状态"]),
        "repository_url": url(row["仓库 URL"]), "repository_key": as_text(row["规范仓库键"]) or None,
        "license": license_value, "license_source_label": row["许可证状态"],
        "installation": field(row["安装状态"]), "connection_evidence": field(row["目录网页接入证据"]),
        "configuration_auth_field_names": field(row["目录示例认证字段"]),
        "repository_subpath": as_text(clean["仓库子路径"]) or None,
        "tool_count_reported": row["页面工具数"] if isinstance(row["页面工具数"], (int, float)) else None,
        "identity_evidence": field(row["跨站同项目核对依据"]),
        "evidence": {"workbook": COMPARE, "worksheet": "来源详情", "row": line,
                     "snapshot_member": row["网页快照路径"]},
    }
    return details


def import_assets(args, destination):
    inputs = {filename: args.workbooks / filename for filename in (CLEAN, COMPARE, CODEBOOK)}
    for path in inputs.values():
        if not path.is_file():
            raise ValueError(f"Missing formal input: {path}")
    if not rows(inputs[CODEBOOK], "变量字典"):
        raise ValueError("Codebook variable dictionary is empty")
    workbook_profiles = rows(inputs[COMPARE], "工具目录")
    profiles = key_rows(workbook_profiles, lambda item: tuple(sorted(link for _, link in members(item[1]["来源页面 URL"]))))
    detail_rows = key_rows(rows(inputs[COMPARE], "来源详情"), lambda item: item[1]["采集页面 URL"])
    cleaned = key_rows(rows(inputs[CLEAN], "清洗表"), lambda item: item[1]["档案来源 URL"])
    if set(cleaned) != set(detail_rows):
        raise ValueError("Formal cleaned and source detail workbooks have different URL keys")
    with closing(connect_readonly(args.database)) as official:
        expected = {(r["source"], r["url"]) for r in official.execute("SELECT source,url FROM web_directory_discovery")}
        inventory = [tuple(r) for r in official.execute("SELECT * FROM web_source_inventory ORDER BY source")]
        count = official.execute("SELECT count(*) FROM web_research_corpus").fetchone()[0]
    actual = {(row["来源目录"], link) for link, (_, row) in detail_rows.items()}
    flat_links = [link for group in profiles for link in group]
    if actual != expected or set(flat_links) != detail_rows.keys() or len(flat_links) != len(detail_rows):
        raise ValueError("Formal workbooks and SQLite disagree on one-to-one source coverage")
    enhanced = {}
    if args.web_archive:
        inputs[ENRICHMENT] = args.workbooks / ENRICHMENT
        inputs[args.web_archive.name] = args.web_archive
        enhanced = parse_enrichment(inputs[ENRICHMENT], args.web_archive, profiles)
    inputs[args.database.name] = args.database

    with closing(sqlite3.connect(destination)) as db:
        db.executescript(SCHEMA)
        try:
            db.execute("""CREATE VIRTUAL TABLE tool_search USING fts5(
                tool_id UNINDEXED, names, body, tokenize='unicode61', prefix='2 3 4')""")
            fts_enabled = True
        except sqlite3.OperationalError as exc:
            if "no such module" not in str(exc):
                raise
            fts_enabled = False

        for links, (line, row) in profiles.items():
            tool_id = stable_id("mcp-", links)
            label = row["主分类"]
            sources = []
            for platform, link in members(row["来源页面 URL"]):
                source_line, source_row = detail_rows[link]
                source = make_source(source_line, source_row, cleaned[link][1])
                if (source["platform"] != platform or source_row["对比选项"] != row["对比选项"]
                        or as_text(source_row["统一项目 ID"]) != as_text(row["统一项目 ID"])):
                    raise ValueError(f"Disagreeing membership for {link}")
                sources.append(source)
            aliases = list(dict.fromkeys(source["original_name"] for source in sources
                                         if source["original_name"] != row["对比选项"]))
            auth_status, methods = auth_facets(row)
            cost = pricing_status(row["额度或费用（官方）"])
            raw_connection = as_text(row["接入方式筛选"])
            connections = list(dict.fromkeys(MODE[part] for part in raw_connection.split(" · ")))
            tags = [tag.strip() for tag in re.split(r"[、\n]", field(row["细分用途"])["value"] or "") if tag.strip()]
            official_fields = {
                "authentication": field(row["认证要求（官方）"]),
                "auth_label": field(row["认证筛选（官方）"]),
                "pricing": field(row["额度或费用（官方）"]),
                "setup": field(row["接入说明（官方）"]),
                "clients": field(row["客户端示例（官方）"]),
                "conditional_trial": field(row["免登录试用（官方）"]),
                "remote_endpoint": field(row["远程 MCP URL（官方）"]),
            }
            license_summary = field(row["目录许可证"])
            if any(s["license"]["state"] == "conflict" for s in sources):
                license_summary["state"] = "conflict"
            profile = {
                "tool_id": tool_id, "name": row["对比选项"], "aliases": aliases,
                "summary": as_text(row["任务简介"]), "category": TAXONOMY[label],
                "category_zh": label, "category_basis": field(row["主分类依据"]),
                "classification_version": DATASET, "enriched_category": enhanced.get(links),
                "tags": tags, "connection_types": connections, "connection_label_original": raw_connection,
                "connection_status": "unknown" if connections == ["unknown"] else (
                    "directory_evidence" if set(connections) & {"directory_link", "registry_record", "installation_reference"}
                    else "recorded"),
                "connection_basis": field(row["接入判断来源"]),
                "auth_status": auth_status, "auth_methods": methods, "pricing_status": cost,
                "repository_url": url(row["仓库 URL"]), "license": license_summary,
                "official_documentation_url": url(row["官方接入指南"]),
                "pricing_evidence_url": url(row["额度说明来源"]), "trial_evidence_url": url(row["试用说明来源"]),
                "official_review_date": as_text(row["官方核对日期"]) if field(row["官方核对日期"])["value"] else None,
                "official_fields": official_fields, "recorded_installation": field(row["各站安装资料状态"]),
                "configuration_examples": field(row["MCP.so 配置示例"]),
                "identity_status": row["跨站身份核对状态"], "confirmed_project_id": as_text(row["统一项目 ID"]) or None,
                "collected_at_utc": sorted({s["collected_at_utc"] for s in sources if s["collected_at_utc"]}),
                "evidence": {"workbook": COMPARE, "worksheet": "工具目录", "row": line},
            }
            names = normalize(" ".join([profile["name"], *aliases]))
            repo = urlsplit(profile["repository_url"] or "").path.replace("/", " ").replace("-", " ")
            body = normalize(" ".join([profile["summary"], label, TAXONOMY[label], *tags, repo,
                                      *(s["archived_description"]["value"] or "" for s in sources)]))
            db.execute("INSERT INTO tools VALUES (?,?,?,?,?,?,?,?,?)", (
                tool_id, profile["name"], normalize(profile["name"]), label, names, body, auth_status, cost, dump(profile)))
            db.executemany("INSERT INTO tool_sources VALUES (?,?,?,?,?)",
                           [(s["url"], tool_id, s["platform"], s["source_record_id"], dump(s)) for s in sources])
            db.executemany("INSERT INTO facets VALUES (?,?,?)",
                           [(tool_id, kind, value) for kind, values in (("connection", connections), ("auth", methods))
                            for value in set(values)])
            if fts_enabled:
                db.execute("INSERT INTO tool_search VALUES (?,?,?)", (tool_id, names, body))
        db.executemany("INSERT INTO source_inventory VALUES (?,?,?,?,?)", inventory)
        metadata = {
            "dataset_version": DATASET, "classification_version": DATASET,
            "enrichment_version": ENRICHMENT_VERSION if enhanced else None,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tool_profiles": len(profiles), "baseline_details": len(detail_rows),
            "baseline_sources": sum(bool(row[2]) for row in inventory), "supplement_sources": sum(not row[2] for row in inventory),
            "all_sources": len(inventory), "supplement_records": sum(row[3] + row[4] for row in inventory),
            "combined_source_records": count, "base_categories": len(TAXONOMY) - 1,
            "baseline_unclassified": sum(row["主分类"] == "待分类" for _, row in profiles.values()),
            "enrichment_linked": len(enhanced), "enrichment_classified": sum(v["state"] == "reviewed" for v in enhanced.values()),
            "fts5": fts_enabled, "inputs_sha256": {name: sha(path) for name, path in inputs.items()},
            "limitations": ["Comparison profiles can represent unresolved duplicate projects.",
                            "Archived observations and official notes may age. Directory entry does not attest security."],
        }
        db.executemany("INSERT INTO metadata VALUES (?,?)", [(key, dump(value)) for key, value in metadata.items()])
        if db.execute("PRAGMA foreign_key_check").fetchall() or db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("New database failed the SQLite integrity checks")
        db.commit()
        return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbooks", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True, help="Final MCP_catalog.sqlite from the extension ZIP")
    parser.add_argument("--web-archive", type=Path, help="Original MCP_Tool_Atlas_Web_Publish.zip, enable verified enrichment")
    parser.add_argument("--out", type=Path, default=ROOT / "data/mcp_atlas.sqlite")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output path. Existing databases are preserved.")
    if args.out.suffix != ".sqlite":
        parser.error("Output database must end in .sqlite")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="atlas-import-", dir=args.out.parent) as folder:
        staged = Path(folder) / "built.sqlite"
        metadata = import_assets(args, staged)
        # Exclusive publication keeps a concurrent process from replacing an existing output.
        os.link(staged, args.out)
    print(json.dumps(metadata, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
