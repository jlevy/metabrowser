// The document's keep of rendered files (builtin_plugins/diff/rendered-keep.js): an ask made
// ahead of the reader is the one the tab finds, a second ask joins the first, only a ready
// answer is kept, an asker that leaves ends only its own wait, and the keep is bounded.

const path = require("node:path");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(process.argv[2]);
const failures = [];

function check(label, condition, detail = "") {
  if (!condition) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
}

async function main() {
  const { createRenderedKeep, renderedKey } = await import(
    pathToFileURL(path.join(repoRoot, "src/metabrowser/builtin_plugins/diff/rendered-keep.js")).href
  );
  const ready = (name) => ({ status: "ready", name });
  const ask = { number: "974", left: "a", right: "b", store: "s", file: "f1", view: "prefer-full" };

  check(
    "prefetch is not part of the key",
    renderedKey("github", "pull-rendered-diff", { ...ask, prefetch: "1" }) ===
      renderedKey("github", "pull-rendered-diff", ask),
  );
  check(
    "the view is part of the key",
    renderedKey("github", "pull-rendered-diff", ask) !==
      renderedKey("github", "pull-rendered-diff", { ...ask, view: "concise" }),
  );
  check(
    "parameters in any order are one key",
    renderedKey("p", "h", { a: "1", b: "2" }) === renderedKey("p", "h", { b: "2", a: "1" }),
  );

  // Ahead of the reader, then the tab: one request.
  const keep = createRenderedKeep();
  let sent = 0;
  let answer;
  const load = () => {
    sent += 1;
    return new Promise((resolve) => {
      answer = resolve;
    });
  };
  const ahead = keep.read("k", load);
  const reader = keep.read("k", load);
  check("a second ask on its way joins the first", sent === 1, `sent ${sent}`);
  answer(ready("one"));
  check(
    "both askers get the answer",
    (await ahead).name === "one" && (await reader).name === "one",
  );
  const again = await keep.read("k", load);
  check(
    "a later ask is answered from the keep",
    sent === 1 && again.name === "one",
    `sent ${sent}`,
  );

  // A refusal is handed on, and asked again.
  const refusals = createRenderedKeep();
  let refused = 0;
  const refuse = () => {
    refused += 1;
    return Promise.resolve({ status: "refused", reason: "stopped" });
  };
  await refusals.read("r", refuse);
  await refusals.read("r", refuse);
  check("a refusal is not kept", refused === 2, `sent ${refused}`);

  // A failed request is not kept, and the next ask sends again.
  let failing = 0;
  const failed = createRenderedKeep();
  const fail = () => {
    failing += 1;
    return Promise.reject(Object.assign(new Error("busy"), { status: 429 }));
  };
  await failed.read("e", fail).catch(() => {});
  await failed.read("e", fail).catch(() => {});
  check("a failure is not kept", failing === 2, `sent ${failing}`);

  // An asker that leaves ends its own wait; the request runs on and is kept.
  const leaving = createRenderedKeep();
  let finish;
  let leftSent = 0;
  const slow = () => {
    leftSent += 1;
    return new Promise((resolve) => {
      finish = resolve;
    });
  };
  const controller = new AbortController();
  const gone = leaving.read("l", slow, controller.signal);
  const staying = leaving.read("l", slow);
  controller.abort();
  const goneOutcome = await gone.then(
    () => "answered",
    (error) => error.name,
  );
  check("the asker that left is told so", goneOutcome === "AbortError", goneOutcome);
  finish(ready("late"));
  check("one that stayed is answered", (await staying).name === "late");
  check(
    "and the answer is kept for the next",
    (await leaving.read("l", slow)).name === "late" && leftSent === 1,
    `sent ${leftSent}`,
  );
  const preAborted = new AbortController();
  preAborted.abort();
  const late = await leaving.read("other", slow, preAborted.signal).then(
    () => "answered",
    (error) => error.name,
  );
  check("an asker already gone is told so", late === "AbortError", late);

  // Bounded by characters, the least recently used out first, and a large answer not kept.
  const bounded = createRenderedKeep({ maxChars: 30, entryChars: 20, measure: () => 10 });
  for (const key of ["a", "b", "c"]) {
    await bounded.read(key, () => Promise.resolve(ready(key)));
  }
  await bounded.read("a", () => Promise.resolve(ready("a")));
  await bounded.read("d", () => Promise.resolve(ready("d")));
  check(
    "the least recently used goes first",
    bounded.snapshot().kept.join() === "c,a,d",
    bounded.snapshot().kept.join(),
  );
  const large = createRenderedKeep({ maxChars: 30, entryChars: 5, measure: () => 10 });
  await large.read("big", () => Promise.resolve(ready("big")));
  check("an answer over the entry bound is not kept", large.snapshot().kept.length === 0);

  // Cleared, an answer on its way is not kept.
  const cleared = createRenderedKeep();
  let release;
  const pending = cleared.read("p", () => new Promise((resolve) => (release = resolve)));
  cleared.clear();
  release(ready("p"));
  await pending;
  check("an answer on its way at a clear is not kept", cleared.snapshot().kept.length === 0);

  if (failures.length > 0) {
    console.error(failures.join("\n"));
    process.exit(1);
  }
  console.log("rendered keep OK");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
