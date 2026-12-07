import os
from pathlib import Path

import pytest

from mcp_atlas.database import Atlas

DB = Path(os.environ.get("MCP_ATLAS_TEST_FORMAL_DB", Path(__file__).resolve().parents[1] / "data" / "mcp_atlas.sqlite"))


@pytest.fixture
def atlas():
    if not DB.is_file():
        pytest.skip("Set MCP_ATLAS_TEST_FORMAL_DB to run the original course-data suite")
    return Atlas(DB)
