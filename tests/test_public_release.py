"""Verify the data shipped in a public source checkout."""
import hashlib
import importlib.util
from pathlib import Path

import pytest

from mcp_atlas.database import Atlas


def test_public_catalog_and_provenance(tmp_path):
    root = Path(__file__).resolve().parents[1]
    parts = root / "data"
    if not (parts / "atlas-public.sha256").is_file():
        pytest.skip("Public index parts are shipped with the source checkout")
    spec = importlib.util.spec_from_file_location("unpack_public", root / "scripts/unpack_public_database.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    target = tmp_path / "atlas.sqlite"
    module.unpack(parts, target)
    assert hashlib.sha256(target.read_bytes()).hexdigest() == (parts / "atlas-public.sha256").read_text().strip()
    atlas = Atlas(target)
    assert atlas.metadata["release_scope"] == "public-minimized"
    assert atlas.metadata["tool_profiles"] == 1973
    assert atlas.metadata["baseline_details"] == 2000
    item = atlas.resolve(name="Blender")[0]
    sources = atlas.sources_for([item["tool_id"]])[item["tool_id"]]
    assert len(sources) == 2
    assert item["pricing_status"] == item["auth_status"] == "unknown"
    assert all(s["archived_description"]["value"] is None for s in sources)
    assert all("snapshot_member" not in s["evidence"] for s in sources)
