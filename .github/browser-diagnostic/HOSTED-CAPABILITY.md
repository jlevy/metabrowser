# Hosted Browser Capability Check

This workflow runs one synthetic browser check on an ephemeral Linux runner. It checks
whether Chrome exposes the native input and presentation timing needed by the separate
experiment. `PROTOCOL.md` describes that experiment and its launcher inputs.

The initial Chrome for Testing archive passed integrity checks, but the browser failed
to open a DevTools endpoint. The calibration now uses the same Google Chrome stable
build as the archived benchmark. It uses the runner installation if the version is
158.0.8127.88. Otherwise it verifies and installs Google's pinned stable Linux amd64
package through the runner's package manager. The package SHA-256 established directly
from Google's distribution server is
`a656b2db00a8cb7f13a1d754f6aad91f84014906452c6dfb7f3ead93035da03b`.
The browser sandbox stays enabled. The runner records the browser version, executable
hashes, and bounded startup diagnostics. The synthetic capture records the full
revision returned by the browser.

The browser opens one synthetic loopback page with a fresh profile. The workflow runs
with read-only repository access and uploads evidence even if calibration fails. The
check requires 12 trusted click receipts, a native timing endpoint, and a native event
absent from the thresholded observer stream. This workflow contains no product or
corpus captures.

- [Google's stable release announcement](https://chromereleases.googleblog.com/2026/11/stable-channel-update-for-desktop_01734282054.html)
- [Pinned Google stable package](https://dl.google.com/linux/chrome/deb/pool/main/g/google-chrome-stable/google-chrome-stable_158.0.8127.88-1_amd64.deb)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
