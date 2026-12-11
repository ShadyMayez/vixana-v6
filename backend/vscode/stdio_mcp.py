"""The MCP server a coding agent starts (stdio): passes each message to the running Vixana.

It holds no secret itself: the address and token are read from ``mcp.json`` beside it (mode 600), which Vixana
rewrites each time it starts. Standard library only, so any Python 3 runs it.
"""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path


def main() -> None:
    connection = Path(__file__).with_name("mcp.json")
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        try:
            cfg = json.loads(connection.read_text())
            request = urllib.request.Request(cfg["url"], data=json.dumps(message).encode(), method="POST", headers={
                "content-type": "application/json", "x-vixana-code-token": cfg["token"]})
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # always this computer
            with opener.open(request, timeout=300) as response:
                body = response.read()
        except (OSError, ValueError, KeyError, urllib.error.URLError) as exc:
            if "id" not in message:
                continue
            body = json.dumps({"jsonrpc": "2.0", "id": message["id"], "error": {
                "code": -32000, "message": f"Vixana did not answer (is it open?): {exc}"}}).encode()
        if body:
            sys.stdout.write(body.decode().strip() + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
