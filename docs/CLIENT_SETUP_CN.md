# Windows 接入 MCP Atlas

## 1. 安装并验证

安装 Python 3.11 或更新版本。打开 PowerShell 并进入解压后含 `pyproject.toml` 的目录。以下命令无需激活虚拟环境。

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe scripts\unpack_public_database.py --out data\mcp_atlas_public.sqlite
```

接下来由 MCP 客户端按下方配置启动服务。公开版压缩索引随源码提供，解包后即可查库。

手动启动可执行以下命令。进程会等待客户端从标准输入发送 MCP 协议消息，通常没有界面输出。按 Ctrl+C 结束手动启动。

```powershell
.\.venv\Scripts\python.exe -m mcp_atlas --db data\mcp_atlas_public.sqlite
```

## 2. 在支持 stdio 的客户端配置

以当前 VS Code Copilot 的原生工作区配置为例。如果界面支持该目标，运行 `MCP: Add Server`，选择 Command (stdio)，保存到工作区根目录的 `.mcp.json`。也可把下述内容合并进工作区已经存在的同名文件。把 `C:/YOUR/PATH` 替换为本机实际路径。便携配置使用 `mcpServers`。

```json
{
  "mcpServers": {
    "mcp-atlas": {
      "type": "stdio",
      "command": "C:/YOUR/PATH/MCP_Atlas_Server/.venv/Scripts/python.exe",
      "args": ["-m", "mcp_atlas", "--db", "C:/YOUR/PATH/MCP_Atlas_Server/data/mcp_atlas_public.sqlite"],
      "tools": ["*"]
    }
  }
}
```

在 VS Code 的 MCP Servers 管理界面启动该条目，查看是否有四个工具。若界面要求信任本地项目或批准调用，请核对启动命令和数据库路径。此示例依据当前官方配置文档。本次实际联调使用官方 Python 客户端和 Inspector CLI。未在 Windows 或 VS Code Copilot 中实测。官方设置说明见下方来源。

- [VS Code MCP 安装与调用说明](https://code.visualstudio.com/docs/agent-customization/mcp-servers)
- [VS Code / Copilot MCP 配置参考](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)

## 3. 自然语言演示

- “用 MCP Atlas 查找网页搜索工具，并给出原目录链接。”
- “用 MCP Atlas 比较 Tavily 和 Exa 的接入方式、认证和费用。未知的字段请明确标注。”
- “找能让 AI 读取本地文件、处理文档的 MCP 工具，并给出推荐依据。”

如果客户端连不上，可启动 HTTP 模式并用 README 中的官方 Python 客户端脚本复查。若报数据库找不到，使用完整 `--db` 路径。连接成功后，Atlas 的查库本身无需外部网络或 API Key。宿主 AI 应用可能仍需要自己的登录或模型服务。
