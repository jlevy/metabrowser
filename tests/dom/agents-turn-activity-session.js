// Run the production activity panel's range and indexing state without a browser.
const assert = require("node:assert/strict");
const { FakeDocument } = require("./key-reveal-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

async function run() {
  const { mountTurnActivity } = await import(
    "../../src/metabrowser/builtin_plugins/agents/turn-activity.js"
  );
  const document = new FakeDocument();
  const host = document.createElement("div");
  document.body.append(host);
  const requests = [];
  const timers = new Set();
  const { renderIndexProgress } = createSdkSandbox().metabrowser;
  const clock = {
    now: () => 0,
    isVisible: () => true,
    subscribeVisibility: () => () => {},
    setTimer(callback) {
      timers.add(callback);
      return callback;
    },
    clearTimer(callback) {
      timers.delete(callback);
    },
  };
  const sdk = {
    fetchPluginData(plugin, route, params, { signal }) {
      assert.deepEqual([plugin, route], ["agents", "turn-activity"]);
      return new Promise((resolve) => requests.push({ params, signal, resolve }));
    },
    renderIndexProgress,
    tooltip: { show() {}, hide() {} },
    escapeHtml: String,
    formatInteger: String,
  };
  const panel = mountTurnActivity(host, sdk, "both", clock);
  const settle = () => new Promise(setImmediate);
  const describe = () => host.querySelector(".agents-turn-description").textContent;
  const rowLabels = () =>
    [...host.querySelectorAll(".agents-meter-bin")].map((node) => node.getAttribute("aria-label"));
  panel.show({ range: "15m", now: 100 }, true);
  assert.equal(requests.length, 0);
  panel.enable(true);
  panel.show({ range: "15m", now: 100 }, true);
  const status = host.querySelector(".agents-turn-description");
  const spinner = status.querySelector(".index-progress-spinner");
  assert.ok(spinner);
  assert.equal(spinner.getAttribute("aria-hidden"), "true");
  assert.equal(status.getAttribute("role"), "status");
  assert.equal(status.getAttribute("aria-live"), "polite");
  assert.ok(status.classList.contains("mb-delayed-loading"));
  assert.deepEqual(requests[0].params, { folder: "both", range: "15m" });
  requests[0].resolve({ coverage: { state: "indexing" } });
  await settle();
  assert.equal(timers.size, 1);
  const firstStatus = describe();
  const tick = [...timers][0];
  timers.delete(tick);
  tick();
  await settle();
  assert.equal(status.querySelector(".index-progress-spinner"), spinner);
  panel.show({ range: "6h", now: 107 }, false);
  assert.ok(requests[1].signal.aborted);
  assert.deepEqual(requests[2].params, { folder: "both", range: "6h", now: 107 });
  requests[1].resolve({ coverage: { state: "unavailable", notes: ["stale"] } });
  requests[2].resolve({
    range: "6h",
    bucket_seconds: 300,
    coverage: { state: "ready", partial: false },
    buckets: [{ start: 0, end: 300, peak: 5, agent_seconds: 1200 }],
  });
  await settle();
  assert.equal(timers.size, 0);
  assert.equal(status.querySelector(".index-progress-spinner"), null);
  assert.ok(!status.classList.contains("mb-delayed-loading"));
  const drawn = describe();
  const labels = rowLabels();
  assert.equal(labels.length, 1);
  assert.match(labels[0], /Peak 5, Mean 4\.0$/);
  panel.show({ range: "7d", now: 111 }, false);
  assert.equal(describe(), drawn);
  assert.equal(status.querySelector(".index-progress-spinner"), null);
  panel.dispose();
  assert.ok(requests[3].signal.aborted);
  assert.equal(timers.size, 0);
  for (const failed of [false, true]) {
    const probe = document.createElement("div");
    document.body.append(probe);
    let finish;
    const pending = new Promise((resolve, reject) => {
      finish = () =>
        failed
          ? reject(new Error("request failed"))
          : resolve({ coverage: { state: "unavailable", notes: ["No recorded turns."] } });
    });
    const candidate = mountTurnActivity(
      probe,
      { ...sdk, fetchPluginData: () => pending },
      "both",
      clock,
    );
    candidate.enable(true);
    candidate.show({ range: "15m", now: 100 }, true);
    const notice = probe.querySelector(".agents-turn-description");
    assert.ok(notice.querySelector(".index-progress-spinner"));
    finish();
    await settle();
    assert.equal(notice.querySelector(".index-progress-spinner"), null);
    assert.ok(!notice.classList.contains("mb-delayed-loading"));
    assert.ok(notice.textContent);
    candidate.dispose();
    probe.remove();
  }
  assert.equal(timers.size, 0);
  console.log(
    JSON.stringify(
      {
        firstStatus,
        drawn,
        labels,
        requests: requests.map(({ params, signal }) => ({ ...params, cancelled: signal.aborted })),
      },
      null,
      2,
    ),
  );
}
run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
