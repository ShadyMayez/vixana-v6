"""A small extension inside Vixana's VS Code that lets Vixana open an agent's own panel (Claude Code, Codex).

The extension listens on a private unix socket (mode 600, its path is given to VS Code in ``VX_BRIDGE_SOCKET``) and
runs one of a few fixed commands when Vixana asks. It cannot run anything else, and nothing outside this computer
reaches it. It is built here as a ``.vsix`` and installed with ``code-server --install-extension``; Vixana asks for
a command through ``VsCode.command``.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

VERSION = "0.1.0"
ID = "vixana.bridge"
# what Vixana may ask for: the agents' own panels, and nothing else
COMMANDS = {
    "claude-code": ["claude-vscode.editor.openLast"],
    "codex": ["chatgpt.openSidebar"],
}
ALLOWED = sorted({c for cmds in COMMANDS.values() for c in cmds} | {"workbench.action.closeAllEditors"})
AGENT_EXTENSIONS = {"claude-code": "Anthropic.claude-code", "codex": "openai.chatgpt"}

PACKAGE = {
    "name": "bridge", "displayName": "Vixana bridge", "publisher": "vixana", "version": VERSION,
    "description": "Lets Vixana open the coding agents' own panels.", "engines": {"vscode": "^1.80.0"},
    "main": "./extension.js", "activationEvents": ["onStartupFinished"], "extensionKind": ["workspace"],
    "license": "PolyForm-Noncommercial-1.0.0", "categories": ["Other"],
}

SOURCE = """\
const vscode = require('vscode');
const http = require('http');
const fs = require('fs');
const ALLOWED = %s;
const AGENTS = %s;

exports.activate = function (context) {
  const socket = process.env.VX_BRIDGE_SOCKET;
  if (!socket) return;
  const server = http.createServer((req, res) => {
    const send = (code, body) => { res.statusCode = code; res.setHeader('content-type', 'application/json'); res.end(JSON.stringify(body)); };
    if (req.method === 'GET') {
      const out = {};
      for (const [name, id] of Object.entries(AGENTS)) out[name] = !!vscode.extensions.getExtension(id);
      return send(200, { agents: out });
    }
    if (req.method !== 'POST') return send(405, { error: 'method' });
    let body = '';
    req.on('data', (c) => { body += c; if (body.length > 4096) req.destroy(); });
    req.on('end', async () => {
      try {
        const { command } = JSON.parse(body);
        if (!ALLOWED.includes(command)) return send(403, { error: 'not allowed' });
        await vscode.commands.executeCommand(command);
        send(200, { ok: true });
      } catch (e) {
        send(500, { error: String(e && e.message || e) });
      }
    });
  });
  try { fs.unlinkSync(socket); } catch (e) { /* none */ }
  server.listen(socket, () => { try { fs.chmodSync(socket, 0o600); } catch (e) { /* kept as is */ } });
  context.subscriptions.push({ dispose: () => server.close() });
};
exports.deactivate = function () {};
""" % (json.dumps(ALLOWED), json.dumps(AGENT_EXTENSIONS))

MANIFEST = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="bridge" Version="{VERSION}" Publisher="vixana"/>
    <DisplayName>Vixana bridge</DisplayName>
    <Description xml:space="preserve">Lets Vixana open the coding agents' own panels.</Description>
    <Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="^1.80.0"/></Properties>
  </Metadata>
  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
  <Dependencies/>
  <Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>
"""
CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/Content_Types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""


def build_vsix(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("extension.vsixmanifest", MANIFEST)
        z.writestr("extension/package.json", json.dumps(PACKAGE, indent=2))
        z.writestr("extension/extension.js", SOURCE)
    return path
