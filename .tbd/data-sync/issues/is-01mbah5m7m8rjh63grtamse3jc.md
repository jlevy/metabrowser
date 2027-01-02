---
type: is
id: is-01mbah5m7m8rjh63grtamse3jc
title: "Flake/race on main CI (53258698474): test_api_catalog_coalesces_concurrent_requests_and_caches_pre_gzipped_body failed with assert read_calls == 1 (got 2)"
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2027-01-02T06:25:09.874Z
updated_at: 2027-01-02T06:25:09.874Z
---
Observed on main push CI run 53258698474 (commit e3cd76bf1, job unit 3.13 2/3 id 164932573869): tests/test_catalog_feed_server.py:645 failed with AssertionError (assert 2 == 1 on read_calls) while Python 3.12, 3.14, and 3.14t passed. Likely a single-tick asyncio.sleep(0) scheduling race or concurrent revision bump during the test; masked on the subsequent main push run 53259369306 which skipped unit tests.
