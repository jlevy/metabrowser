"""Derive the diagnostic module address with the exact installed production helpers."""
import hashlib
import json
from pathlib import Path
import sys

from metabrowser.asset_stamps import StampedTree
from metabrowser.plugin_loader.static_assets import plugin_asset_prefix

receipt = json.loads(Path(sys.argv[1]).read_text())
root = Path(receipt["site_packages"]) / "metabrowser/builtin_plugins/binary"
module = root / "bytes-view.js"
digest = hashlib.sha256(module.read_bytes()).hexdigest()
assert digest == receipt["overlay_sha256"]
stamp = StampedTree(root, live=False).stamp()
assert stamp is not None and stamp.holds("bytes-view.js", module.stat())
prefix = plugin_asset_prefix("binary", stamp)
print(json.dumps({"schema": "binary-module-stamp/v1", "stamp": stamp.digest,
                  "resource_path": prefix + "/bytes-view.js", "sha256": digest,
                  "derivation": "installed StampedTree + plugin_asset_prefix"}))
