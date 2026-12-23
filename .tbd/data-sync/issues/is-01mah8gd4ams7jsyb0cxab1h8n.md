---
type: is
id: is-01mah8gd4ams7jsyb0cxab1h8n
title: Design system audit for Pulse/Activity/Contributors headings and sort dropdown
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
labels: []
dependencies: []
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
created_at: 2026-12-23T10:52:45.065Z
updated_at: 2026-12-23T10:52:45.065Z
---
Fix design-system violations across Activity, Contributors, and Repository Pulse views: (1) remove gray box shading and needless borders around headings like 'Recent tags' and 'Active branches' in activity.css (.folder-activity-section / .folder-activity-section-toggle) so collapsible section headings use clean borderless small-caps .section-heading with chevron toggle matching overview.css and docs/design-system.md; audit all headings across Pulse/Activity/Contributors systematically; (2) replace the raw native <select class='field folder-contributors-sort'> ('Commits' dropdown in contributors-view.js:261) with the standard design-system FilterControls chip menu (select: 'one'), eliminating the mismatched OS chevron and control sizing.
