"""The protocol suite uses a subprocess and the official MCP Client."""
import asyncio
import sys
from pathlib import Path

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters


def test_protocol_initialize_schema_compare_and_close(atlas):
    async def check():
        params = StdioServerParameters(command=sys.executable,
                                       args=["-m", "mcp_atlas", "--db", str(Path(atlas.path))])
        async with Client(params, mode="legacy", read_timeout_seconds=20) as client:
            assert client.session.initialize_result.server_info.name == "mcp-atlas"
            listed = await client.list_tools()
            assert {t.name for t in listed.tools} == {
                "search_mcp", "get_mcp_details", "compare_mcp", "recommend_mcp"
            }
            for tool in listed.tools:
                assert tool.input_schema["type"] == tool.output_schema["type"] == "object"
            response = await client.call_tool("compare_mcp", {"names": ["Tavily", "Exa"]})
            assert not response.is_error
            assert [t["name"] for t in response.structured_content["tools"]] == ["Tavily", "Exa"]
            invalid = await client.call_tool("search_mcp", {"query": "Exa", "limit": 100})
            assert invalid.is_error
    asyncio.run(check())
