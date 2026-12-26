---
type: is
id: is-01mapsx1zksgc75fd40pme0z5n
title: "Decision (tentative): GitHub snapshot envelopes report a refused refresh as a hold; views show loading only for work in flight"
kind: task
status: open
priority: 2
version: 2
labels: []
dependencies: []
parent_id: is-01mappvjykq0yf1sgjxap80h0n
created_at: 2026-12-25T14:32:57.586Z
updated_at: 2026-12-25T20:27:46.605Z
---
Tentative decision 2026-12-25, for the maintainer to review. A view must not infer that work is coming from absent data. The server already knows why it declines a refresh (rate hold, budget floor or ceiling), so the envelope carries that, and one shared client predicate decides in-flight, held or failed. Alternative considered: a client-side timeout on the skeleton, rejected because it guesses and would hide slow real work.

## Notes

Also tentative, from https://github.com/jlevy/metabrowser/pull/1233: while GitHub updates are held and nothing is saved, the root header shows nothing rather than saying so; the Pulse panel below it gives the reason and Retry.
