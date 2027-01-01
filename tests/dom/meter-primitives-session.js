// Browserless session: shared MenuMeters speedometer primitives (static/meter-primitives.js).
//
// Runs unmodified production `src/metabrowser/static/meter-primitives.js` in an isolated VM
// realm so V8 coverage exercises every exported function (`prefersReducedMotion`,
// `formatWindowDuration`, `applyDirectionalRate`, `snapConveyorOffsetPx`,
// `formatConveyorTransform`, `slideTrackElement`, `createConveyorClock`).
//
// `node tests/dom/meter-primitives-session.js` prints the deterministic JSON transcript;
// `tests/golden/cli-ui-meter-primitives.tryscript.md` pins it and
// `tests/test_meter_primitives.py` asserts its invariants.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const meterPrimitivesFile = path.join(repoRoot, "src/metabrowser/static/meter-primitives.js");
const meterPrimitivesSource = fs.readFileSync(meterPrimitivesFile, "utf8");

function loadPrimitives(globals = {}) {
  const context = vm.createContext({
    console,
    Math,
    Number,
    Object,
    ...globals,
  });
  context.window = context;
  vm.runInContext(meterPrimitivesSource, context, { filename: meterPrimitivesFile });
  return context.MetabrowserMeterPrimitives;
}

function makeFakeElement() {
  const calls = [];
  return {
    textContent: "",
    dataset: {},
    animate(keyframes, options) {
      calls.push({ keyframes, options });
      return { cancel() {}, onfinish: null, oncancel: null };
    },
    calls,
  };
}

function run() {
  const api = loadPrimitives();

  // 1. prefersReducedMotion safely inspects window.matchMedia.
  const reducedTrue = api.prefersReducedMotion({
    matchMedia: (q) => ({ matches: q === "(prefers-reduced-motion: reduce)" }),
  });
  const reducedFalse = api.prefersReducedMotion({
    matchMedia: () => ({ matches: false }),
  });
  const reducedMissing = api.prefersReducedMotion(null);
  const reducedThrows = api.prefersReducedMotion({
    matchMedia() {
      throw new Error("denied");
    },
  });
  assert.equal(reducedTrue, true);
  assert.equal(reducedFalse, false);
  assert.equal(reducedMissing, false);
  assert.equal(reducedThrows, false);

  // 2. formatWindowDuration formats compact bucket and rolling window labels.
  const durations = {
    5: api.formatWindowDuration(5),
    60: api.formatWindowDuration(60),
    90: api.formatWindowDuration(90),
    120: api.formatWindowDuration(120),
    240: api.formatWindowDuration(240),
    0: api.formatWindowDuration(0),
  };

  // 3. applyDirectionalRate writes directional data attributes and zero-muting cleanly.
  const upEl = makeFakeElement();
  api.applyDirectionalRate(upEl, { text: "↑ 420", zero: false, direction: "up" });
  const downZeroEl = makeFakeElement();
  api.applyDirectionalRate(downZeroEl, { text: "↓ 0", zero: true, direction: "down" });
  const neutralEl = makeFakeElement();
  neutralEl.dataset.direction = "up";
  api.applyDirectionalRate(neutralEl, { text: "—", zero: true, direction: null });

  // 4. snapConveyorOffsetPx & formatConveyorTransform snap to integer CSS px or DPR.
  const snapping = {
    integerPx: api.snapConveyorOffsetPx(0.37, 21, { mode: "integer" }),
    integerTransform: api.formatConveyorTransform(
      api.snapConveyorOffsetPx(0.37, 21, { mode: "integer" }),
    ),
    dpr2Px: api.snapConveyorOffsetPx(0.37, 3, { mode: "dpr", dpr: 2 }),
    dpr2Transform: api.formatConveyorTransform(
      api.snapConveyorOffsetPx(0.37, 3, { mode: "dpr", dpr: 2 }),
    ),
    zeroTransform: api.formatConveyorTransform(0),
  };

  // 5. slideTrackElement runs WAAPI when motion is enabled and skips cleanly under reduced motion.
  const slideEl = makeFakeElement();
  const animRan = api.slideTrackElement(slideEl, "translateX(100%)", {
    durationMs: 320,
    easing: "ease-out",
    reducedMotion: false,
  });
  const animSkipped = api.slideTrackElement(slideEl, "translateX(100%)", {
    durationMs: 320,
    reducedMotion: true,
  });
  assert.ok(animRan !== null);
  assert.equal(animSkipped, null);

  // 6. createConveyorClock: unanchored guard, monotonic phase, 0.35 drift smoothing,
  //    snap >= 0.5*bucketMs, NaN/Infinity resistance, bucket switch reset, active-rAF
  //    callback execution, reduced-motion clamp, hidden pause/resume, hidden-at-construction
  //    recovery, idle 0%-CPU auto-stop, and idempotent disposal cancelling active rAF.
  let nowMs = 10_000;
  let active = true;
  let hidden = false;
  let reduced = false;
  let nextRaf = 1;
  let cancelCount = 0;
  const rafs = [];
  const emitted = [];

  const clock = api.createConveyorClock({
    now: () => nowMs,
    requestAnimationFrame: (cb) => {
      const id = nextRaf++;
      rafs.push({ id, cb, cancelled: false });
      return id;
    },
    cancelAnimationFrame: (id) => {
      const entry = rafs.find((item) => item.id === id);
      if (entry && !entry.cancelled) {
        entry.cancelled = true;
        cancelCount += 1;
      }
    },
    prefersReducedMotion: () => reduced,
    isHidden: () => hidden,
    bucketMs: 5000,
    isActive: () => active,
    onTick: (tick) => {
      emitted.push({
        slot: tick.currentSlot,
        phase: Number(tick.phase.toFixed(3)),
        active: tick.active,
      });
    },
  });

  // Unanchored clock never schedules a 60 Hz rAF loop.
  const tUnanchored = clock.step(nowMs);
  const runningUnanchored = clock.isRunning();
  assert.equal(runningUnanchored, false);
  assert.equal(tUnanchored.phase, 0);

  const a0 = clock.syncAnchor({
    headSlot: 200,
    slotOffsetMs: 1000,
    receivedAtMs: nowMs,
    bucketMs: 5000,
  });
  const t0 = clock.step(nowMs);
  const runningActive = clock.isRunning();
  assert.equal(runningActive, true);

  // Execute the queued rAF callback 1500 ms later -> offset 2500 ms -> phase = 0.500 and reschedules.
  nowMs += 1500;
  const pendingRaf = rafs.at(-1);
  assert.ok(pendingRaf && !pendingRaf.cancelled);
  pendingRaf.cb(nowMs);
  const tMid = clock.sample(nowMs);
  const runningAfterRaf = clock.isRunning();
  assert.equal(runningAfterRaf, true);

  // Non-finite timestamps (NaN, Infinity) must never poison lastPosMs or phase.
  const tNan = clock.sample(Number.NaN);
  const tInf = clock.sample(Number.POSITIVE_INFINITY);
  assert.equal(tNan.currentSlot, 200);
  assert.equal(tInf.currentSlot, 200);
  assert.equal(Number(tNan.phase.toFixed(3)), 0.5);
  assert.equal(Number(tInf.phase.toFixed(3)), 0.5);

  // Small negative jitter (-200 ms) converges smoothly without reversing monotonic phase.
  clock.syncAnchor({
    headSlot: 200,
    slotOffsetMs: 2300,
    receivedAtMs: nowMs,
    bucketMs: 5000,
  });
  const tJitter = clock.step(nowMs);
  assert.ok(tJitter.phase >= tMid.phase, "monotonic guard prevents backward phase jump");

  // Large forward drift (>= 0.5 * bucketMs) snaps cleanly to new slot.
  clock.syncAnchor({
    headSlot: 205,
    slotOffsetMs: 500,
    receivedAtMs: nowMs,
    bucketMs: 5000,
  });
  const tSnap = clock.step(nowMs);

  // Direct setBucketMs cancels active rAF until re-anchored, then bucket switch (5s -> 10s)
  // anchors cleanly without stale lastPosMs lock-out.
  const directBucketChanged = clock.setBucketMs(10_000);
  const runningAfterDirectBucket = clock.isRunning();
  assert.equal(directBucketChanged, true);
  assert.equal(runningAfterDirectBucket, false);
  const aBucket = clock.syncAnchor({
    headSlot: 102,
    slotOffsetMs: 2500,
    receivedAtMs: nowMs,
    bucketMs: 10_000,
  });
  const tBucket = clock.step(nowMs);
  assert.equal(clock.isRunning(), true);

  // Reduced motion clamps phase to 0 and cancels active rAF.
  reduced = true;
  const tReduced = clock.step(nowMs + 1000);
  const runningReduced = clock.isRunning();
  assert.equal(runningReduced, false);

  // Restore motion and step so rAF is genuinely active BEFORE testing setHidden(true) cancel.
  reduced = false;
  clock.step(nowMs + 1500);
  assert.equal(clock.isRunning(), true);
  const cancelsBeforeHide = cancelCount;
  clock.setHidden(true);
  hidden = true;
  const runningHidden = clock.isRunning();
  const hideCancelledRaf = cancelCount === cancelsBeforeHide + 1;
  assert.equal(runningHidden, false);
  assert.equal(hideCancelledRaf, true);

  // Unhide -> resumes rAF.
  hidden = false;
  clock.setHidden(false);
  const runningResumed = clock.isRunning();
  assert.equal(runningResumed, true);

  // Idle auto-stop -> 0% CPU when no active bars remain.
  active = false;
  const tIdle = clock.step(nowMs + 2000);
  const runningIdle = clock.isRunning();
  assert.equal(runningIdle, false);

  // Re-activate before testing idempotent dispose() cancelling active rAF exactly once.
  active = true;
  clock.step(nowMs + 2500);
  assert.equal(clock.isRunning(), true);
  const cancelsBeforeDispose = cancelCount;
  clock.dispose();
  clock.dispose();
  const runningDisposed = clock.isRunning();
  const disposeCancelledOnce = cancelCount === cancelsBeforeDispose + 1;
  assert.equal(runningDisposed, false);
  assert.equal(disposeCancelledOnce, true);

  // Post-dispose syncAnchor is a clean no-op (does not mutate slot or restart rAF).
  const postDisposeAnchor = clock.syncAnchor({
    headSlot: 999,
    slotOffsetMs: 0,
    receivedAtMs: nowMs + 5000,
    bucketMs: 5000,
  });
  assert.equal(postDisposeAnchor.headSlot, 102);
  assert.equal(clock.isRunning(), false);

  // Constructing a clock while isHidden() is true never latches hidden once visible.
  let bgHidden = true;
  const bgClock = api.createConveyorClock({
    now: () => 5000,
    requestAnimationFrame: () => 1,
    cancelAnimationFrame: () => {},
    prefersReducedMotion: () => false,
    isHidden: () => bgHidden,
    bucketMs: 5000,
    isActive: () => true,
  });
  bgClock.syncAnchor({ headSlot: 10, slotOffsetMs: 500, receivedAtMs: 5000, bucketMs: 5000 });
  bgClock.step(5000);
  const bgRunningWhileHidden = bgClock.isRunning();
  bgHidden = false;
  bgClock.step(5500);
  const bgRunningAfterVisible = bgClock.isRunning();
  bgClock.dispose();
  assert.equal(bgRunningWhileHidden, false);
  assert.equal(bgRunningAfterVisible, true);

  const summary = {
    prefersReducedMotion: {
      reducedTrue,
      reducedFalse,
      reducedMissing,
      reducedThrows,
    },
    durations,
    directionalRates: {
      up: { text: upEl.textContent, dataset: upEl.dataset },
      downZero: { text: downZeroEl.textContent, dataset: downZeroEl.dataset },
      neutral: { text: neutralEl.textContent, dataset: neutralEl.dataset },
    },
    snapping,
    slideCalls: slideEl.calls.length,
    conveyorClock: {
      runningUnanchored,
      initialAnchor: a0,
      t0: { slot: t0.currentSlot, phase: Number(t0.phase.toFixed(3)), running: runningActive },
      tMid: {
        slot: tMid.currentSlot,
        phase: Number(tMid.phase.toFixed(3)),
        runningAfterRaf,
      },
      nonFiniteGuarded: {
        nanSlot: tNan.currentSlot,
        nanPhase: Number(tNan.phase.toFixed(3)),
        infSlot: tInf.currentSlot,
        infPhase: Number(tInf.phase.toFixed(3)),
      },
      tJitter: { slot: tJitter.currentSlot, phase: Number(tJitter.phase.toFixed(3)) },
      tSnap: { slot: tSnap.currentSlot, phase: Number(tSnap.phase.toFixed(3)) },
      bucketSwitch: {
        directBucketChanged,
        runningAfterDirectBucket,
        anchorBucketChanged: aBucket.bucketChanged,
        slot: tBucket.currentSlot,
        bucketMs: tBucket.bucketMs,
        phase: Number(tBucket.phase.toFixed(3)),
      },
      reducedMotion: { phase: tReduced.phase, running: runningReduced },
      hideCancelledRaf,
      runningHidden,
      runningResumed,
      idle: { active: tIdle.active, phase: tIdle.phase, running: runningIdle },
      disposeCancelledOnce,
      runningDisposed,
      postDisposeSlot: postDisposeAnchor.headSlot,
      hiddenAtConstructRecovered: !bgRunningWhileHidden && bgRunningAfterVisible,
      emittedCount: emitted.length,
    },
  };

  process.stdout.write(`${JSON.stringify(summary, null, 2)}\n`);
}

run();
