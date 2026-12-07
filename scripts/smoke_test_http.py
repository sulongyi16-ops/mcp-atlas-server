"""Exercise a running Streamable HTTP service through an official SDK client."""
import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

from jsonschema import validate
from mcp import Client


async def run(endpoint, mode="legacy"):
    evidence = {"endpoint": endpoint, "client_mode": mode, "calls": []}
    started = perf_counter()
    async with Client(endpoint, mode=mode, read_timeout_seconds=100) as client:
        evidence["protocol"] = client.session.protocol_version
        evidence["initialized_ms"] = round((perf_counter() - started) * 1000, 1)
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert set(tools) == {"search_mcp", "get_mcp_details", "compare_mcp", "recommend_mcp"}
        evidence["tools"] = sorted(tools)

        async def invoke(name, args, *, schema_error=False):
            before = perf_counter()
            result = await client.call_tool(name, args)
            payload = result.structured_content
            evidence["calls"].append({"tool": name, "arguments": args,
                                      "elapsed_ms": round((perf_counter() - before) * 1000, 1),
                                      "is_error": result.is_error, "result": payload})
            if schema_error:
                assert result.is_error
                return None
            assert not result.is_error and payload is not None
            validate(instance=payload, schema=tools[name].output_schema)
            return payload

        en = await invoke("search_mcp", {"query": "web search", "limit": 5})
        zh = await invoke("search_mcp", {"query": "网页搜索", "limit": 5})
        assert en["returned_count"] and zh["returned_count"]
        assert en["results"] == zh["results"]
        detail = await invoke("get_mcp_details", {"name": "Blender"})
        assert detail["tool"]["repository_url"] == "https://github.com/ahujasid/blender-mcp"
        assert len(detail["tool"]["sources"]) == 2
        compare = await invoke("compare_mcp", {"names": ["Tavily", "Exa"]})
        assert [(item["name"], item["source_count"]) for item in compare["tools"]] == [("Tavily", 2), ("Exa", 3)]
        assert all(source["url"].startswith("https://") for item in compare["tools"] for source in item["sources"])
        rec = await invoke("recommend_mcp", {"task": "I need to search the web and collect news articles."})
        assert any(item["name"] in {"Exa", "Tavily"} for item in rec["results"])
        strict = await invoke("recommend_mcp", {"task": "web search", "prefer_free": True, "prefer_no_auth": True})
        assert strict["applied_filters"] == {"pricing": "known_free", "auth": "no_auth"}
        assert all(item["pricing_status"] == "known_free" and item["auth_status"] == "no_auth" for item in strict["results"])
        assert strict["returned_count"] or strict["insufficient_results"]
        missing = await invoke("get_mcp_details", {"name": "No COM5507 tool should have this exact name"})
        assert not missing["ok"] and missing["error"]["code"] == "not_found"
        await invoke("search_mcp", {"query": "Exa", "limit": 51}, schema_error=True)

    async with Client(endpoint, mode=mode, read_timeout_seconds=30) as reconnected:
        assert len((await reconnected.list_tools()).tools) == 4
        evidence["reconnected"] = True
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint")
    parser.add_argument("--mode", choices=("legacy", "auto"), default="legacy")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = asyncio.run(run(args.endpoint, args.mode))
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({**{k: v for k, v in result.items() if k != "calls"}, "calls": len(result["calls"])}, ensure_ascii=False))
