# MCP Atlas Server 中文说明

这个工具把课程图鉴的搜寻和比较功能开放给支持 MCP 的客户端。可按中英文关键词查工具，读取来源证据，并比较接入方式、认证及费用状态。

公开版整理 1,973 个对比条目与 2,000 条原目录关系。另保存七个补充来源的汇总。费用或认证未知时保留未知。推荐依据是档案关键词、类别和字段覆盖，实际运行表现需要另行验证。

使用 Python 3.11 以上版本，安装 `python -m pip install .`，然后运行 `python scripts/unpack_public_database.py --out data/mcp_atlas_public.sqlite`。在客户端中使用 `mcp-atlas --db 数据库绝对路径` 配置 stdio。HTTP 模式运行 `mcp-atlas --transport streamable-http --db 数据库绝对路径`，本机 MCP 地址为 `http://127.0.0.1:8000/mcp`，健康检查为 `/healthz`。

四项工具是 `search_mcp`、`get_mcp_details`、`compare_mcp`、`recommend_mcp`。实际查询可以试「找网页搜索工具」「比较 Tavily 与 Exa 并给出原始链接」「查 Blender 的项目和来源」。公网地址以仓库 Releases 的实际验证记录为准。

本项目源于香港城市大学 COM5507 课程项目。数据口径与证据保留规则见 [数据来源说明](docs/DATA_PROVENANCE.md)。
