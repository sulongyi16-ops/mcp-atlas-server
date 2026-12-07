#!/usr/bin/env python3
"""Record actual JSON-RPC initialization, discovery, calls and shutdown via stdio."""
import argparse
import asyncio
import json
import sys
from importlib.metadata import version
from pathlib import Path

from jsonschema import validate
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

TOOLS = {"search_mcp", "get_mcp_details", "compare_mcp", "recommend_mcp"}


async def run(db):
    params = StdioServerParameters(command=sys.executable,
                                   args=["-m", "mcp_atlas", "--db", str(db.resolve())],
                                   env={"PYTHONDONTWRITEBYTECODE": "1"},
                                   cwd=db.parent.resolve())
    report = {"sdk": version("mcp"), "transport": "stdio", "calls": []}
    async with Client(params, mode="legacy", read_timeout_seconds=20) as client:
        initialization = client.session.initialize_result
        assert initialization is not None and initialization.server_info.name == "mcp-atlas"
        report["initialize"] = initialization.model_dump(mode="json", by_alias=True, exclude_none=True)
        report["negotiated_protocol"] = client.session.protocol_version
        listed = await client.list_tools()
        report["tools_list"] = listed.model_dump(mode="json", by_alias=True, exclude_none=True)
        tools = {tool.name: tool for tool in listed.tools}
        assert set(tools) == TOOLS
        for tool in tools.values():
            assert tool.input_schema["type"] == "object" and tool.output_schema["type"] == "object"
            assert tool.annotations.read_only_hint

        async def call(scenario, tool, arguments, *, schema_error=False):
            result = await client.call_tool(tool, arguments)
            wire = result.model_dump(mode="json", by_alias=True, exclude_none=True)
            # Preserve the actual structured response. The compatibility text block
            # duplicates successful structured payloads in the Python SDK.
            if "structuredContent" in wire:
                wire.pop("content", None)
            report["calls"].append({"scenario": scenario, "tool": tool, "arguments": arguments, "result": wire})
            if schema_error:
                assert result.is_error, (tool, arguments, wire)
                return wire
            assert not result.is_error and result.structured_content is not None, (tool, arguments, wire)
            validate(instance=result.structured_content, schema=tools[tool].output_schema)
            return result.structured_content

        for query in ("web search", "网页搜索"):
            response = await call("A web research", "search_mcp", {"query": query, "limit": 5})
            assert response["ok"] and response["returned_count"] > 0
            assert any(r["category"] == "Search & Research" for r in response["results"])
        web = await call("A web and news task", "recommend_mcp", {"task": "I need to search the web and collect news articles."})
        assert any(r["name"] in {"Tavily", "Exa"} for r in web["results"])
        files = await call("A Chinese filesystem task", "recommend_mcp", {"task": "我希望让AI读取本地文件并处理文档"})
        assert any("filesystem" in r["name"].lower() for r in files["results"])
        db_results = await call("A database discovery", "search_mcp", {"query": "database", "limit": 5})
        assert db_results["returned_count"] == 5

        tool_ids = []
        for name in ("Tavily", "Exa"):
            response = await call("B resolve comparison item", "search_mcp", {"query": name, "limit": 1})
            assert response["results"][0]["name"] == name
            tool_ids.append(response["results"][0]["tool_id"])
            detail = await call("B read archived details", "get_mcp_details", {"tool_id": tool_ids[-1]})
            assert detail["tool"]["official_fields"]["authentication"]["state"] == "recorded"
            assert "remote" in detail["tool"]["connection_types"]
        comparison = await call("B compare curated sources", "compare_mcp", {"tool_ids": tool_ids})
        assert [x["name"] for x in comparison["tools"]] == ["Tavily", "Exa"]
        assert [x["source_count"] for x in comparison["tools"]] == [2, 3]
        assert all(tool["pricing_status"] == "terms_recorded" for tool in comparison["tools"])

        blender = await call("C verified multi-source Blender", "get_mcp_details", {"name": "Blender"})
        assert {s["platform"] for s in blender["tool"]["sources"]} == {"MCP Catalog", "MCP.so"}
        assert blender["tool"]["confirmed_project_id"] == "GH:ahujasid/blender-mcp"
        github = await call("C Github search", "search_mcp", {"query": "GitHub", "limit": 4})
        assert github["results"][0]["name"] == "GitHub"
        task = await call("C Github task discovery", "recommend_mcp", {"task": "Find tools for searching GitHub repositories"})
        assert task["results"][0]["name"] == "GitHub"

        missing = await call("D missing", "get_mcp_details", {"name": "Atlas no such MCP 5507"})
        assert not missing["ok"] and missing["error"]["code"] == "not_found"
        blank = await call("D empty", "search_mcp", {"query": " "})
        assert not blank["ok"] and blank["error"]["code"] == "invalid_query"
        await call("D invalid stable ID", "get_mcp_details", {"tool_id": "whatever"}, schema_error=True)
        unknown_id = await call("D valid shape but unknown ID", "get_mcp_details", {"tool_id": "mcp-" + "0" * 24})
        assert not unknown_id["ok"]
        await call("D length limit", "search_mcp", {"query": "x" * 241}, schema_error=True)
        await call("D pagination limit", "search_mcp", {"query": "database", "limit": 51}, schema_error=True)
        await call("D negative offset", "search_mcp", {"query": "database", "offset": -1}, schema_error=True)
        repeated = await call("D repeated comparison item", "compare_mcp", {"tool_ids": [tool_ids[0]], "names": ["Tavily"]})
        assert not repeated["ok"] and repeated["error"]["code"] == "duplicate_tool"
        punctuation = await call("D literal query metacharacters", "search_mcp", {"query": "\"'; -- ( )%"})
        assert punctuation["ok"] and punctuation["total_matches"] == 0
        constrained = await call("D empty combination", "search_mcp",
                                 {"query": "Blender", "category": "数据库", "connection_type": "remote", "auth_requirement":"no_auth"})
        assert constrained["ok"] and not constrained["results"]
        catalog = await call("D browse with filter and pagination", "search_mcp", {"category": "数据库", "limit": 2, "offset": 1})
        assert catalog["returned_count"] == 2 and catalog["next_offset"] == 3

        assert blender["tool"]["auth_status"] == "unknown" and blender["tool"]["pricing_status"] == "unknown"
        strict = await call("E free and no-auth constraints", "recommend_mcp",
                            {"task": "web search", "prefer_free": True, "prefer_no_auth": True})
        assert strict["insufficient_results"] and strict["suggestions"]
        assert all(item["auth_status"] == "no_auth" and item["pricing_status"] == "known_free" for item in strict["results"])
        known = await call("E explicit free pricing", "search_mcp", {"pricing": "known_free", "limit": 15})
        assert known["results"] and all(item["pricing_status"] == "known_free" for item in known["results"])
        unknown = await call("E unknown is independent", "search_mcp", {"pricing": "unknown", "auth_requirement":"unknown", "limit": 5})
        assert unknown["results"] and all(item["pricing_status"] == "unknown" and item["auth_status"] == "unknown"
                                          for item in unknown["results"])
        conflict = await call("E license conflict", "get_mcp_details", {"name": "AOCI CODE MCP Server"})
        assert conflict["tool"]["license"]["state"] == "conflict"
        overlay = await call("E separate enrichment", "get_mcp_details", {"name": "12306 MCP Server"})
        assert overlay["tool"]["category"] == "Unclassified" and overlay["tool"]["enriched_category"]["label"] == "Location & Maps"
    report["connection_closed"] = True
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/mcp_atlas.sqlite"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    evidence = asyncio.run(run(args.db))
    if args.out:
        args.out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"sdk": evidence["sdk"], "negotiated_protocol": evidence["negotiated_protocol"],
                      "tools": len(evidence["tools_list"]["tools"]), "calls": len(evidence["calls"]),
                      "connection_closed": evidence["connection_closed"]}, indent=2))
