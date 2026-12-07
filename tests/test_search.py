import pytest

from mcp_atlas.search import search


@pytest.mark.parametrize("query,expected", (("Tavily", "Tavily"), ("exa", "Exa"), ("Blend", "Blender"), ("github", "GitHub")))
def test_formal_name_and_prefix(atlas, query, expected):
    result = search(atlas, query, limit=4)
    assert result["results"][0]["name"] == expected
    assert result["results"][0]["source_urls"]


def test_bilingual_search_and_fallback(atlas):
    en = search(atlas, "web search", limit=10)
    zh = search(atlas, "网页搜索", limit=10)
    assert en["results"] == zh["results"] and en["returned_count"] == 10
    atlas.fts5 = False
    fallback = search(atlas, "网页搜索", limit=10)
    assert fallback["results"] == zh["results"]


def test_filter_pagination_and_empty(atlas):
    first = search(atlas, "", category="数据库", limit=4)
    second = search(atlas, "", category="Databases", limit=4, offset=4)
    assert first["total_matches"] == second["total_matches"]
    assert first["next_offset"] == 4
    assert {x["tool_id"] for x in first["results"]}.isdisjoint(x["tool_id"] for x in second["results"])
    assert search(atlas, "Blender", category="database", connection_type="remote", auth_requirement="no_auth")["results"] == []
    assert search(atlas, "\\' \"% -- ( )")["results"] == []
    with pytest.raises(ValueError, match="keyword or a filter"):
        search(atlas, " ")
