from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

SCOPES = {"memory", "memory:write", "personas"}


def load_config(config_path: Path, token: str) -> tuple[str, set[str], dict[str, str], str]:
    if not token:
        raise ValueError("Authentication failed")
    data = json.loads(config_path.read_text(encoding="utf-8"))
    digest = hashlib.sha256(token.encode()).hexdigest()
    selected = None
    seen: set[str] = set()
    clients = data.get("clients")
    persona_catalog = data.get("persona")
    if not isinstance(clients, dict) or not isinstance(persona_catalog, dict):
        raise ValueError("Invalid MCP configuration")
    if any(not isinstance(text, str) for text in persona_catalog.values()):
        raise ValueError("Invalid persona catalog")
    for client, spec in clients.items():
        if not isinstance(spec, dict):
            raise ValueError("Invalid client entry")
        expected = spec.get("token_sha256", "")
        if not isinstance(expected, str) or len(expected) != 64 or expected in seen:
            raise ValueError("Invalid client token digest")
        seen.add(expected)
        scopes = set(spec.get("scopes", []))
        aliases = spec.get("persona", [])
        if not scopes <= SCOPES or not isinstance(aliases, list):
            raise ValueError("Invalid client permissions")
        if any(alias not in persona_catalog for alias in aliases):
            raise ValueError("Invalid client persona allowlist")
        if hmac.compare_digest(expected, digest):
            selected = (str(client), scopes, {alias: persona_catalog[alias] for alias in aliases}, expected)
    if selected is None:
        raise ValueError("Authentication failed")
    return selected


def load_memory_route(config_path: Path, client: str) -> dict[str, str] | None:
    """Select a route only after load_config authenticates this instance's client."""
    data = json.loads(config_path.read_text(encoding="utf-8"))
    spec = data["clients"].get(client)
    if not isinstance(spec, dict):
        raise ValueError("Unknown authenticated client")
    if "memory_route" not in spec:
        return None
    route = spec["memory_route"]
    if (not isinstance(route, dict) or set(route) != {"name", "workspace", "observer", "observed"}
            or any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value)
                   for value in route.values())):
        raise ValueError("Invalid memory route")
    return route


class HonchoHTTPStore:
    """Minimal provider adapter for the Honcho v3 conclusions API."""
    def __init__(self, base_url: str, workspace: str, observer: str, observed: str):
        self.base_url = base_url.rstrip("/")
        self.workspace = workspace
        self.observer = observer
        self.observed = observed
        self.base = f"{self.base_url}/v3/workspaces/{self.workspace}/conclusions"
        self.timeout = 30

    def _post(self, url: str, body: dict[str, Any], timeout: int | None = None) -> Any:
        request = urllib.request.Request(
            url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Honcho API returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError(f"Honcho API unavailable ({type(exc).__name__})") from None

    @property
    def pair_filter(self) -> dict[str, str]:
        return {"observer_id": self.observer, "observed_id": self.observed}

    @staticmethod
    def _record(row: dict[str, Any]) -> dict[str, Any]:
        content = str(row.get("content", ""))
        source = "unknown"
        prefix = "[mnemosyne source="
        if content.startswith(prefix) and ";" in content:
            source = content[len(prefix):content.index(";")]
        return {
            "id": str(row.get("id", "")),
            "source": source,
            "timestamp": row.get("created_at"),
            "conclusion": content,
        }

    def search(self, query: str, limit: int) -> list[dict[str, Any]]:
        response = self._post(
            self.base + "/query",
            {"query": query, "top_k": min(max(limit, 1), 50), "filters": self.pair_filter},
        )
        if not isinstance(response, list):
            raise RuntimeError("Unexpected Honcho query response")
        return [self._record(row) for row in response if isinstance(row, dict)]

    def read(self, record_id: str) -> dict[str, Any]:
        filters = {**self.pair_filter, "id": {"in": [record_id]}}
        response = self._post(self.base + "/list?page=1&size=1", {"filters": filters})
        items = response.get("items", []) if isinstance(response, dict) else []
        row = next((item for item in items if item.get("id") == record_id), None)
        if row is None:
            raise ValueError("Conclusion not found in the authorized Hermes memory scope")
        return self._record(row)

    def find_sync(self, source: str, payload: str) -> list[dict[str, Any]]:
        """Bounded exact scan, never semantic search or evidence authorizing a retry."""
        from mnemosyne.sync import matches_payload
        matches = []
        for page in range(1, 21):
            response = self._post(self.base + f"/list?page={page}&size=100", {"filters": self.pair_filter})
            items = response.get("items") if isinstance(response, dict) else None
            if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                raise RuntimeError("Unexpected Honcho list response")
            for item in items:
                record = self._record(item)
                if matches_payload(record, source, payload):
                    matches.append(record)
            if len(items) < 100:
                return matches
        raise RuntimeError("Reconciliation scan incomplete; operator review required")

    def conclude(self, source: str, conclusion: str) -> dict[str, Any]:
        if not conclusion.strip() or len(conclusion) > 16000:
            raise ValueError("Conclusion must contain 1-16000 characters")
        stamped_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        stamped = (f"[mnemosyne source={source}; channel=mnemosyne; "
                   f"timestamp={stamped_at}] {conclusion.strip()}")
        response = self._post(self.base, {"conclusions": [{
            "content": stamped,
            "observer_id": self.observer,
            "observed_id": self.observed,
        }]})
        if not isinstance(response, list) or not response:
            raise RuntimeError("Honcho did not confirm creating the conclusion")
        row = response[0]
        if not isinstance(row, dict) or not row.get("id"):
            raise RuntimeError("Honcho returned an invalid created conclusion")
        return self._record(row)


class StaticClient:
    def __init__(self, client: str, scopes: set[str], expected_digest: str):
        self.client = client
        self.scopes = sorted(scopes)
        self.expected_digest = expected_digest

    async def verify_token(self, token: str) -> AccessToken | None:
        if not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), self.expected_digest):
            return None
        return AccessToken(token=token, client_id=self.client, scopes=self.scopes)


def build_server(client: str, scopes: set[str], personas: dict[str, str], store: Any,
                 verifier: StaticClient, resource_url: str, *, sync: Any = None) -> MCPServer:
    auth = AuthSettings(issuer_url=resource_url, resource_server_url=resource_url,
                        validate_token_resource=False)
    server = MCPServer(name="Mnemosyne", version="0.1.0",
                       token_verifier=verifier, auth=auth)
    if "memory" in scopes:
        @server.tool()
        def memory_search(query: str, limit: int = 10) -> dict[str, Any]:
            """Search Honcho conclusions within this client's authorized memory scope."""
            if not query.strip() or not 1 <= limit <= 50:
                raise ToolError("Invalid query or limit")
            try:
                return {"results": store.search(query, limit)}
            except RuntimeError as exc:
                raise ToolError(str(exc)) from None

        @server.tool()
        def memory_read(id: str) -> dict[str, Any]:
            """Read a conclusion by ID within the authorized Hermes memory scope."""
            try:
                return store.read(id)
            except (RuntimeError, ValueError) as exc:
                raise ToolError(str(exc)) from None

    if "memory:write" in scopes:
        @server.tool()
        def memory_conclude(conclusion: str) -> dict[str, Any]:
            """Append an agent-sourced conclusion to Hermes Honcho memory."""
            try:
                return store.conclude(client, conclusion)
            except (RuntimeError, ValueError) as exc:
                raise ToolError(str(exc)) from None

    if sync is not None and {"memory", "memory:write"} <= scopes:
        @server.tool()
        def memory_sync(request_id: str, conclusion: str) -> dict[str, Any]:
            """Submit approved content once; retry reconciles uncertain writes, never reposts.

            Only state=verified is a historical exact-readback receipt, not a queue ACK.
            Identity and memory route are fixed by authenticated server configuration.
            """
            try:
                return sync.submit(request_id, conclusion)
            except (RuntimeError, ValueError, OSError) as exc:
                raise ToolError(str(exc)) from None

    if "personas" in scopes:
        @server.tool()
        def persona_read(file: str) -> dict[str, str]:
            """Read a specific allowlisted shared persona excerpt."""
            if file not in personas:
                raise ToolError("Persona alias unavailable")
            return {"text": personas[file]}
    return server


def main() -> int:
    config_path = Path(os.environ.get("MNEMOSYNE_CONFIG", "/etc/mnemosyne/config.json"))
    token_path = os.environ.pop("MNEMOSYNE_TOKEN_FILE", "")
    try:
        token = Path(token_path).read_text(encoding="utf-8").strip() if token_path else os.environ.pop("MNEMOSYNE_TOKEN", "")
        client, scopes, personas, digest = load_config(config_path, token)
        base_url = os.environ.get("HONCHO_BASE_URL", "http://honcho-api-1:8000")
        workspace = os.environ.get("HONCHO_WORKSPACE", "abdhilabs-homelab")
        observer = os.environ.get("HONCHO_OBSERVER", "zann")
        observed = os.environ.get("HONCHO_OBSERVED", "abdhi")
        bind = os.environ.get("MNEMOSYNE_BIND", "0.0.0.0")
        port = int(os.environ.get("MNEMOSYNE_PORT", "19080"))
        resource_url = os.environ.get("MNEMOSYNE_RESOURCE_URL", f"http://127.0.0.1:{port}")
        route = load_memory_route(config_path, client)
        if route is not None:
            workspace, observer, observed = (route["workspace"], route["observer"], route["observed"])
        store = HonchoHTTPStore(base_url, workspace, observer, observed)
        sync = None
        ledger_path = os.environ.get("MNEMOSYNE_SYNC_LEDGER", "")
        if ledger_path:
            if route is None:
                raise ValueError("Sync requires an explicit authenticated memory route")
            from mnemosyne.sync import SyncLedger
            sync = SyncLedger(Path(ledger_path), client, {**route, "base_url": base_url}, store)
        verifier = StaticClient(client, scopes, digest)
        server = build_server(client, scopes, personas, store, verifier, resource_url, sync=sync)
    except Exception as exc:
        print(f"Mnemosyne: initialization failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    server.run(transport="streamable-http", host=bind, port=port,
               streamable_http_path="/mcp", stateless_http=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
