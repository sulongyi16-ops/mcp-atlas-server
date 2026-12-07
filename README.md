# MCP Atlas Server

An MCP server for discovering, comparing, and recommending MCP tools.

Directories show people which projects exist. MCP Atlas lets an assistant query the same catalog as structured data, compare archived evidence, and point back to the original pages. The project grew out of City University of Hong Kong's COM5507 course. It is an independent course project.

<!-- mcp-name: io.github.sulongyi16-ops/mcp-atlas-server -->

| Tool | Purpose |
| --- | --- |
| `search_mcp` | Search or filter by category, connection, authentication and pricing. Names and common English and Chinese task terms are supported. |
| `get_mcp_details` | Resolve an exact name or Atlas ID and display its source records. |
| `compare_mcp` | Compare two to five profiles with the same fields and source links. |
| `recommend_mcp` | Find profiles for a task using matching terms and documented filters, with reasons. |

## Data

The minimized dataset has 1,973 comparison profiles and 2,000 linked source pages from 13 base directories. Counts for seven supplementary directories are retained as aggregate metadata. Profiles are point-in-time records and some may refer to the same underlying project. Tags and category labels are used to generate compact descriptions. The [data scope](docs/DATA_PROVENANCE.md) lists published and withheld fields.

Recorded costs and authentication modes reflect archived evidence. Unknown costs remain unknown. Some tools offer a conditional trial or only one unauthenticated path. Relevance scores reflect matching terms, category and evidence coverage. Runtime performance and security require separate testing.

## Run locally

Python 3.11+ is required. From this checkout:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install .
python scripts/unpack_public_database.py --out data/mcp_atlas_public.sqlite
mcp-atlas --db data/mcp_atlas_public.sqlite
```

On Windows activate using `.venv\Scripts\Activate.ps1`. Stdio clients launch the command themselves. Configure the absolute executable and database paths for clients running in a different directory. You can also install a release wheel and supply the unpacked database with `--db` or `MCP_ATLAS_DB`.

## Public Streamable HTTP endpoint

- MCP endpoint: `https://mcp-atlas-server.onrender.com/mcp`
- Health check: [`/healthz`](https://mcp-atlas-server.onrender.com/healthz)
- [Independent HTTPS protocol verification](https://github.com/sulongyi16-ops/mcp-atlas-server/actions/runs/47818647543)

Set the MCP server URL to the endpoint above and select Streamable HTTP in your client. No Atlas API key is needed. In Codex CLI:

```sh
codex mcp add mcp-atlas --url https://mcp-atlas-server.onrender.com/mcp
```

Try asking the client to use Atlas to compare Tavily and Exa, including the original source links. The independent SDK client verified the four tools in both tested protocol modes. Render's Free service can take longer to respond after inactivity.

## Local Streamable HTTP

```sh
mcp-atlas --transport streamable-http --host 127.0.0.1 --port 8000 --db data/mcp_atlas_public.sqlite
python scripts/smoke_test_http.py http://127.0.0.1:8000/mcp
```

The endpoint is `/mcp` and readiness is `/healthz`. For deployment, the Docker image opens the SQLite file read-only and listens on the host's `PORT`, or a port set via `MCP_ATLAS_PORT`. Render supplies its public hostname. On other hosts set `MCP_ATLAS_PUBLIC_HOSTS` to the exact comma-separated HTTPS hostnames and terminate TLS at the reverse proxy. Use the deployed HTTPS URL ending in `/mcp` when configuring a remote client. Verified public addresses, if available, are listed on the repository's Releases page.

## Example queries

- Search in Chinese with `{"query":"网页搜索","limit":5}`.
- Compare with `{"names":["Tavily","Exa"]}`. The Atlas records link Tavily to two source pages and Exa to three.
- Look up `{"name":"Blender"}`. Its merged record links to the Blender MCP GitHub repository and two directory entries.
- Ask for free and unauthenticated entries with `{"task":"web search","prefer_free":true,"prefer_no_auth":true}`. Both filters require affirmative evidence.

## Rebuild and validate

Install `.[build-data,test]` for data preparation or development. To recreate the minimized SQLite file from a formally built course index, use `python scripts/build_public_database.py --formal-db /path/to/formal-atlas.sqlite --out /path/to/new-public.sqlite`. The original workbooks and source snapshots are course artifacts. Tests that depend on the archived course data use an explicitly supplied path. The public protocol checks use the public index in this repository.

The MIT license covers the server and accompanying release code. Third-party projects, links and catalog data have separate provenance and terms. See [DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md).
