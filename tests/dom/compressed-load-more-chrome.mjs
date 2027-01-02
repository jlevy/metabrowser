// Real-browser verification of compressed Load more error recovery (A1) and
// unknown-to-known uncompressed-size header progression (A10).
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     node tests/dom/compressed-load-more-chrome.mjs <server base URL>
import { launchChrome } from "./chrome-session.mjs";

const [base] = process.argv.slice(2);
const profiles = process.env.CHROME_PROFILES;
if (!base || !process.env.CHROME_BIN || !profiles) {
  throw new Error("usage: CHROME_BIN CHROME_PROFILES compressed-load-more-chrome.mjs <URL>");
}

const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(
      `${label}${detail ? `: ${typeof detail === "string" ? detail : JSON.stringify(detail)}` : ""}`,
    );
  }
};

const ACTIVE_HOST = `(() => {
  const pane = document.querySelector(".preview-pane");
  if (!pane || pane.querySelector(":scope > .preview-file-stage")) {
    return null;
  }
  return pane.querySelector(':scope > .preview-surface-host[data-surface-state="active"]') ?? pane;
})()`;

async function waitFor(chrome, expression, ms = 20000) {
  try {
    await chrome.waitFor(expression, ms);
    return true;
  } catch {
    return false;
  }
}

async function openFile(chrome, path) {
  await chrome.send("Page.navigate", { url: `${base}/view/${path}` });
  await waitFor(
    chrome,
    `Boolean((${ACTIVE_HOST})?.querySelector("pre.code-block > code")?.textContent?.length > 0)`,
  );
}

const chrome = await launchChrome(process.env.CHROME_BIN, {
  profiles,
  width: 1280,
  height: 840,
});

try {
  await chrome.send("Page.enable");
  // ── 1. Damaged second frame: Load more hits HTTP 200 {type:"error"} (A1) ──
  await openFile(chrome, "damaged_tail.txt.zst");
  const beforeErr = await chrome.evaluate(`(() => {
    const host = ${ACTIVE_HOST};
    const code = host?.querySelector("pre.code-block > code");
    const topWarn = host?.querySelector(".metabrowser-source-truncation-warning");
    const btns = [...(host?.querySelectorAll(".metabrowser-load-more") ?? [])];
    return {
      textLen: code?.textContent?.length ?? 0,
      startsWithMarker: code?.textContent?.startsWith("PREFIX-LINE-000000") ?? false,
      topWarnText: topWarn?.textContent ?? "",
      buttonCount: btns.length,
    };
  })()`);
  check(
    "damaged_tail opens with valid first chunk rendered",
    beforeErr.startsWithMarker && beforeErr.textLen > 100_000,
    beforeErr,
  );
  check(
    "damaged_tail partial banner does not lie with compressed disk size",
    beforeErr.topWarnText.includes("loaded."),
    beforeErr,
  );
  check(
    "damaged_tail renders top and bottom Load more controls",
    beforeErr.buttonCount === 2,
    beforeErr,
  );

  // Click the top Load more button; server returns HTTP 200 {type:"error", error:"..."}
  await chrome.evaluate(`(() => {
    const host = ${ACTIVE_HOST};
    host?.querySelector(".metabrowser-load-more")?.click();
  })()`);
  const errorShown = await waitFor(
    chrome,
    `Boolean((${ACTIVE_HOST})?.querySelector('.metabrowser-source-truncation-warning .notice[data-severity="error"]'))`,
  );
  const afterErr = await chrome.evaluate(`(() => {
    const host = ${ACTIVE_HOST};
    const code = host?.querySelector("pre.code-block > code");
    const topNotice = host?.querySelector(".metabrowser-source-truncation-warning .notice");
    const footNotice = host?.querySelector(".metabrowser-source-more-footer .notice");
    const btns = [...(host?.querySelectorAll(".metabrowser-load-more") ?? [])];
    return {
      textLen: code?.textContent?.length ?? 0,
      startsWithMarker: code?.textContent?.startsWith("PREFIX-LINE-000000") ?? false,
      topSeverity: topNotice?.getAttribute("data-severity") ?? "",
      topRole: topNotice?.getAttribute("role") ?? "",
      topText: topNotice?.textContent ?? "",
      footSeverity: footNotice?.getAttribute("data-severity") ?? "",
      buttonCount: btns.length,
    };
  })()`);
  check(
    "late decode error displays error notice on top banner",
    errorShown && afterErr.topSeverity === "error" && afterErr.topRole === "alert",
    afterErr,
  );
  check(
    "late decode error displays error notice on bottom footer too",
    afterErr.footSeverity === "error",
    afterErr,
  );
  check(
    "late decode error names failure and keeps retry guidance",
    afterErr.topText.includes("Could not load more content.") &&
      afterErr.topText.includes("Select Load more to try again."),
    afterErr,
  );
  check(
    "late decode error preserves previously rendered prefix verbatim",
    afterErr.startsWithMarker && afterErr.textLen === beforeErr.textLen,
    { before: beforeErr.textLen, after: afterErr.textLen },
  );
  check(
    "late decode error keeps both Load more retry buttons intact",
    afterErr.buttonCount === 2,
    afterErr,
  );

  // ── 2. Valid multi-chunk compressed file: Load more reaches EOF & updates header (A10) ──
  await openFile(chrome, "complete_two_chunks.txt.zst");
  const beforeComplete = await chrome.evaluate(`(() => {
    const host = ${ACTIVE_HOST};
    const header = host?.querySelector(".file-header");
    const uncomp = header?.querySelector(".file-header-uncompressed");
    const topWarn = host?.querySelector(".metabrowser-source-truncation-warning");
    return {
      hasUncompBefore: Boolean(uncomp),
      topWarnText: topWarn?.textContent ?? "",
      textLen: host?.querySelector("pre.code-block > code")?.textContent?.length ?? 0,
    };
  })()`);
  check(
    "large compressed file omits unknown uncompressed size before EOF",
    beforeComplete.hasUncompBefore === false,
    beforeComplete,
  );
  check(
    "large compressed file shows honest loaded-only readout before EOF",
    beforeComplete.topWarnText.includes("2.0 MB loaded."),
    beforeComplete,
  );

  await chrome.evaluate(`(() => {
    const host = ${ACTIVE_HOST};
    host?.querySelector(".metabrowser-load-more")?.click();
  })()`);
  const eofReached = await waitFor(
    chrome,
    `Boolean(!(${ACTIVE_HOST})?.querySelector(".metabrowser-source-truncation-warning") && (${ACTIVE_HOST})?.querySelector(".file-header .file-header-uncompressed"))`,
  );
  const afterComplete = await chrome.evaluate(`(() => {
    const host = ${ACTIVE_HOST};
    const code = host?.querySelector("pre.code-block > code");
    const uncomp = host?.querySelector(".file-header .file-header-uncompressed");
    return {
      hasWarning: Boolean(host?.querySelector(".metabrowser-source-truncation-warning")),
      hasFooter: Boolean(host?.querySelector(".metabrowser-source-more-footer")),
      uncompText: uncomp?.textContent ?? "",
      endsWithTail: code?.textContent?.endsWith("END-OF-COMPRESSED-FILE\\n") ?? false,
      textLen: code?.textContent?.length ?? 0,
    };
  })()`);
  check(
    "completing Load more removes partial controls and reveals uncompressed size in header",
    eofReached && !afterComplete.hasWarning && !afterComplete.hasFooter,
    afterComplete,
  );
  check(
    "header uncompressed size reflects discovered total after EOF",
    afterComplete.uncompText.includes("MB"),
    afterComplete,
  );
  check(
    "completing Load more appends remaining text through EOF",
    afterComplete.endsWithTail && afterComplete.textLen > beforeComplete.textLen,
    afterComplete,
  );
} finally {
  await chrome.close();
}

if (failures.length) {
  console.error(
    `compressed-load-more-chrome FAILURES (${failures.length}/${checks}):\n- ${failures.join("\n- ")}`,
  );
  process.exit(1);
}
console.log(JSON.stringify({ ok: true, checks }));
