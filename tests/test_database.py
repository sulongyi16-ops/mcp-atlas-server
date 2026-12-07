from contextlib import closing
import sqlite3

import pytest

from mcp_atlas.database import connect_readonly


def test_release_scope_and_provenance(atlas):
    assert atlas.metadata["tool_profiles"] == 1973
    assert atlas.metadata["baseline_details"] == 2000
    assert atlas.metadata["baseline_sources"] == 13
    assert atlas.metadata["supplement_sources"] == 7
    assert atlas.metadata["supplement_records"] == 150
    assert atlas.metadata["combined_source_records"] == 2150
    assert atlas.metadata["baseline_unclassified"] == 370
    assert atlas.metadata["enrichment_classified"] == 328
    with closing(connect_readonly(atlas.path)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_readonly_database(atlas):
    with closing(connect_readonly(atlas.path)) as db:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.execute("UPDATE metadata SET value=? WHERE key=?", ("x", "dataset_version"))


def test_details_and_full_source_membership(atlas):
    blender = atlas.resolve(name="Blender")[0]
    sources = atlas.sources_for([blender["tool_id"]])[blender["tool_id"]]
    assert blender["confirmed_project_id"] == "GH:ahujasid/blender-mcp"
    assert {s["url"] for s in sources} == {
        "https://mcpcatalog.dev/servers/blender", "https://mcp.so/servers/blender-mcp"
    }
    assert atlas.resolve(tool_id=blender["tool_id"], name="Exa") == []


def test_historical_enrichment_is_separate(atlas):
    result = atlas.resolve(name="12306 MCP Server")[0]
    assert result["category_zh"] == "待分类"
    assert result["enriched_category"]["label_zh"] == "位置与地图"
    assert result["enriched_category"]["source_url"] in {
        s["url"] for s in atlas.sources_for([result["tool_id"]])[result["tool_id"]]
    }
