- Reveal native macOS folder windows once the first view has rendered
  (`metabrowser:first-view-settled`) while keeping the WebView visible behind the opaque
  status cover so WebKit paints before reveal, prewarm WebKit helper processes at
  launch, set `inactiveSchedulingPolicy = .throttle` for background folder pages, and
  persist deterministic sticky loopback ports per root to keep `localStorage` and HTTP
  caches warm across relaunches (`mb-6qnx`).
