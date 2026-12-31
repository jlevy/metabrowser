- Added `/api/plugin/code-analysis/report` and `/api/plugin/code-analysis/graph` backend
  routes for the built-in Code Analysis plugin, running bounded `fdu.report/14` metrics
  and streaming `fdu.graph/1` code-structure extraction with default `ignored=exclude`,
  64-bit integer normalization, multi-language edge resolution, Tarjan SCC cycle
  detection, blast-radius analytics, and private cache isolation.
