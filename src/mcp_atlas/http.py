"""Streamable HTTP for the existing read-only Atlas tools."""
import re
import sqlite3
from contextlib import closing

from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from . import __version__
from .database import connect_readonly
from .server import make_server

LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")
DNS_NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+")


def http_app(atlas, public_hosts=()):
    """Apply the official SDK HTTP transport to the same tool registration."""
    hosts = list(LOCAL_HOSTS)
    origins = [f"http://{host}:*" for host in LOCAL_HOSTS]
    origins.extend(f"http://{host}" for host in LOCAL_HOSTS)
    for host in public_hosts:
        if not DNS_NAME.fullmatch(host):
            raise ValueError(f"Expected an exact lowercase DNS host, got {host!r}")
        hosts.extend((host, f"{host}:443"))
        origins.append(f"https://{host}")

    server = make_server(atlas)

    @server.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def health(_request):
        try:
            with closing(connect_readonly(atlas.path)) as db:
                if db.execute("SELECT 1 FROM tools LIMIT 1").fetchone() is None:
                    return JSONResponse({"status": "unavailable"}, status_code=503)
        except sqlite3.Error:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({
            "status": "ok", "version": __version__, "dataset_version": atlas.version,
            "tool_profiles": atlas.metadata["tool_profiles"],
            "source_pages": atlas.metadata["baseline_details"],
        }, headers={"Cache-Control": "no-store"})

    return server.streamable_http_app(
        streamable_http_path="/mcp", json_response=True, stateless_http=True,
        max_request_body_size=64 * 1024,
        transport_security=TransportSecuritySettings(
            allowed_hosts=[*hosts, *(f"{host}:*" for host in LOCAL_HOSTS)],
            allowed_origins=origins,
        ),
    )
