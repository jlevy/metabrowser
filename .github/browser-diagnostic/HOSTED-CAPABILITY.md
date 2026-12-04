# Hosted Browser Capability Check

This workflow runs one synthetic browser check on an ephemeral Linux runner. It checks
whether Chrome exposes the native input and presentation timing needed by the separate
experiment. `PROTOCOL.md` describes that later experiment and its launcher inputs.
The commands in that document assume an already prepared environment.

This workflow downloads Chrome for Testing 158.0.8127.88 from Google and verifies the
pinned archive hash before extraction. Google lists revision position 1727472 and the
Linux x64 archive. The initial verification fetched generation 1795320956174850 over
HTTPS directly from Google. Its SHA-256 is
`59e3b43f8b3aaa292238fbdcfb36a93127debd53e212510dcdc2cc8812b4b57e`.
The capability capture records the full browser revision returned by the browser.

The browser opens only the synthetic loopback page with a fresh profile. The workflow
runs with read-only repository access and uploads evidence even if the check fails.
The gate requires 12 trusted click receipts, a native timing endpoint, and a native
event absent from the thresholded observer stream. There are no product or corpus
captures in this workflow.

- [Google's version metadata](https://googlechromelabs.github.io/chrome-for-testing/158.0.8127.88.json)
- [Pinned Google archive](https://storage.googleapis.com/chrome-for-testing-public/158.0.8127.88/linux64/chrome-linux64.zip?generation=1795320956174850)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
