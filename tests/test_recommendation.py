from mcp_atlas.recommendation import recommend


def test_archived_task_matches(atlas):
    github = recommend(atlas, "Find tools for searching GitHub repositories")
    assert github["results"][0]["name"] == "GitHub"
    files = recommend(atlas, "我希望让AI读取本地文件并处理文档")
    assert "filesystem" in files["results"][0]["name"].lower()
    assert files["results"][0]["relevance_score"] > 0


def test_strict_cost_and_auth_are_explicit(atlas):
    result = recommend(atlas, "找一个无需认证的免费网页搜索工具")
    assert result["applied_filters"] == {"auth": "no_auth", "pricing": "known_free"}
    assert result["insufficient_results"] and result["suggestions"]
    assert all(row["auth_status"] == "no_auth" and row["pricing_status"] == "known_free" for row in result["results"])


def test_recommendations_are_not_padded(atlas):
    result = recommend(atlas, "qqqzxvmissing 5507", limit=20)
    assert result["insufficient_results"] and result["returned_count"] == 0
