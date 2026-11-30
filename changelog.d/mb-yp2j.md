- `/_debug/inventory` reports `discovery`, when the served root’s first discovery ended
  as the server observed it: its index status and phase, and how long the inventory
  provider’s open and then its discovery took, along with `files_indexed`.
  `devtools/bench_serving.py` and the performance loop time discovery from it instead of
  the Python provider’s log line, so any provider is timed the same way, and the
  benchmark’s cold-scan row is now “cold scan, discovery (ms)”.
