# Hosted Browser Timing Campaign

The setup stage reproduces the public fixture and installs both wheels before timing.
The candidate build comes from the frozen source, and its resulting wheel must match
the exact hash recorded by the release comparison. The control comes from PyPI with
its archived SHA-256. Python and JavaScript use the committed dependency locks. The
launcher independently attests the installed wheels and locked runtime dependencies.

The timing stage consumes those staged inputs. It pins the complete Chrome revision
from the independent capability capture and checks native input support again on the
campaign runner before starting the fixed eight server arms. The same renderer,
viewport, and corpus apply to each arm. Evidence retains incomplete runs and refuses
missing joins. If every native gesture falls below the stock observer threshold, the
observer replay preserves the valid empty population and the independent receipt
replay retains all gestures.

This is an attribution experiment. The release comparison and its hold remain in
force.

- [Authenticated browser capability run](https://github.com/jlevy/metabrowser/actions/runs/47443168435)
- [Fixed experiment protocol](PROTOCOL.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
