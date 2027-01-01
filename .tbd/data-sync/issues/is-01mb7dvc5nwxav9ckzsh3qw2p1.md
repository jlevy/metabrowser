---
type: is
id: is-01mb7dvc5nwxav9ckzsh3qw2p1
title: Optimize website load, font preloads, zero-CLS, View Transitions, and OpenGraph/SEO metadata
kind: task
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-30-metabrowser-website.md
labels: []
dependencies: []
parent_id: is-01mb5f3zghtpbhrdvdz94vtpkc
created_at: 2027-01-01T01:29:24.916Z
updated_at: 2027-01-01T01:29:24.916Z
---
Apply all measured findings from the website perf/OG audit: inline KPress host font tokens before style-tokens.css to prevent Source Sans 3 race downloads; preload critical woff2 fonts; add media=print on print CSS and omit syntax.css/theme.js on /; normalize KPress materialized asset permissions to 0644/0755; add width/height on images and min-height on .mb-command-bar for zero CLS; add @view-transition and speculationrules prefetch; emit sitemap.xml, robots.txt, and 404.html; add clean per-manual descriptions; unify homepage title/og_subtitle and re-capture og-image.png; fix dark theme-color (#15171e) and add twitter:creator.
