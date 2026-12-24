"""Shared TypeScript-AST extractor for JS DOM session fixture objects."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]

_EXTRACTOR_SCRIPT = """
const fs = require("node:fs");
const ts = require("typescript");
const [sessionPath, propertyName] = process.argv.slice(1);
const src = fs.readFileSync(sessionPath, "utf8");
const sf = ts.createSourceFile("s.js", src, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
const out = [];
const errors = [];
function lit(node) {
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return node.text;
  if (ts.isNumericLiteral(node)) return Number(node.text);
  if (node.kind === ts.SyntaxKind.NullKeyword) return null;
  if (node.kind === ts.SyntaxKind.TrueKeyword) return true;
  if (node.kind === ts.SyntaxKind.FalseKeyword) return false;
  return undefined;
}
function visit(node) {
  if (
    ts.isPropertyAssignment(node) &&
    ts.isIdentifier(node.name) &&
    node.name.text === propertyName &&
    ts.isObjectLiteralExpression(node.initializer)
  ) {
    const obj = {};
    for (const prop of node.initializer.properties) {
      if (!ts.isPropertyAssignment(prop) || !ts.isIdentifier(prop.name)) {
        errors.push(`non-property entry in ${propertyName}: ${prop.getText(sf)}`);
        continue;
      }
      const v = lit(prop.initializer);
      if (v === undefined) {
        errors.push(`non-literal value for ${propertyName}.${prop.name.text}: ${prop.initializer.getText(sf)}`);
        continue;
      }
      obj[prop.name.text] = v;
    }
    out.push(obj);
  }
  ts.forEachChild(node, visit);
}
visit(sf);
if (errors.length > 0) {
  process.stderr.write(errors.join("\\n") + "\\n");
  process.exit(1);
}
process.stdout.write(JSON.stringify(out));
"""


def extract_object_literals(session_path: Path, property_name: str) -> list[dict[str, Any]]:
    """Extract literal ``<property_name>: { ... }`` objects via the TypeScript AST.

    Raises ``AssertionError`` if any matched object contains shorthand, spread, or
    non-literal properties so contract validation never silently drops fields.
    """
    require_node()
    result = subprocess.run(
        ["node", "-e", _EXTRACTOR_SCRIPT, str(session_path), property_name],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, (
        f"failed to extract literal {property_name} objects from {session_path}:\n{result.stderr}"
    )
    return json.loads(result.stdout)


def extract_last_refresh_literals(session_path: Path) -> list[dict[str, Any]]:
    """Extract literal ``last_refresh: { ... }`` objects from a DOM session script."""
    return extract_object_literals(session_path, "last_refresh")
