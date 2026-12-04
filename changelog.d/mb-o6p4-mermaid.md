- Render Mermaid diagrams in pull request and stack Markdown comparisons, including Docs
  and Changes. Changed diagrams render whole on each side through the shared isolated
  renderer; Source remains available for the exact textual diff.
- **App contract:** `metab --plugins --json` lists Markdown as a dependency of the
  built-in Diff plugin so rendered comparisons can load the shared Mermaid renderer.
