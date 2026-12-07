"""Stage a remote-only Registry manifest using a live, tested HTTPS endpoint."""
import argparse
import asyncio
import json
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

from jsonschema.validators import validator_for

from smoke_test_http import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint")
    parser.add_argument("--manifest", type=Path, default=Path("server.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    endpoint = urlsplit(args.endpoint)
    if (endpoint.scheme != "https" or not endpoint.hostname or "." not in endpoint.hostname
            or endpoint.username or endpoint.password or endpoint.path != "/mcp"
            or endpoint.query or endpoint.fragment):
        parser.error("Provide the deployed HTTPS /mcp URL")
    if args.out.resolve() == args.manifest.resolve():
        parser.error("Use a separate output path")
    asyncio.run(run(args.endpoint))
    manifest = json.loads(args.manifest.read_text())
    manifest["remotes"] = [{"type": "streamable-http", "url": args.endpoint}]
    schema_url = manifest["$schema"]
    if not schema_url.startswith("https://static.modelcontextprotocol.io/schemas/"):
        raise ValueError("Use an official Registry schema")
    with urlopen(schema_url, timeout=20) as response:
        schema = json.load(response)
    validator_for(schema)(schema).validate(manifest)
    args.out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
