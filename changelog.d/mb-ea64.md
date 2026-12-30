- Fixed oversized headings on commit pages whose bodies contain Git `# Conflicts:` or
  `#\t<path>` comment blocks by fencing Git comment blocks before Markdown rendering,
  and stepped embedded `.git-commit-body` Markdown headings down one tier on KPress’s
  ramp so even intentional `# Heading` lines stay smaller than the commit subject above
  them.
