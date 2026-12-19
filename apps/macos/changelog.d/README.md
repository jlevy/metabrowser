# Native App Changelog Fragments

Put each user-visible change to the macOS app in its own `<bead>.md` file here.
Use the
[same bullet format as CLI fragments](../../../changelog.d/README.md#writing-a-fragment).
Use links relative to the repository root so they can be resolved when assembling the
notes. Use full public URLs in the assembled release notes so the links work on GitHub.

During app release preparation, read the entries present in the candidate and use the
previous app tag to check the published difference.
Fold the released entries into the [app release notes](../README.md#release-notes) and
remove their fragments in that preparation pull request.
Leave pending entries that the candidate does not ship.
`make lint-check` checks this queue’s bullet format.
CLI changelog assembly reads only the CLI queue.

For changes to behavior supplied by the separately installed runtime, write the entry in
the [CLI queue](../../../changelog.d/README.md).
A desktop note can link the runtime’s release notes when the change affects
compatibility or introduces an optional capability.
See [Release Notes](../../../docs/dev-publishing.md#release-notes).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
