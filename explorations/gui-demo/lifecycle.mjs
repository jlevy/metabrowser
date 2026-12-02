// What every script here starts must stop when the script does, however it ends: a Chrome
// or a `metab` left running holds a port and a profile, and the next take would film
// beside it. A script registers each thing's stop as it starts it, and runs under one
// overall bound.

/** @type {(() => Promise<void> | void)[]} */
const stops = [];
let stopping = false;

/**
 * Register a stop, run last-registered first when the script ends.
 * @param {() => Promise<void> | void} stop
 * @returns {() => Promise<void>} the same stop, run at most once, and unregistered once run
 */
export function onStop(stop) {
  let done = false;
  const once = async () => {
    if (!done) {
      done = true;
      const at = stops.indexOf(once);
      if (at >= 0) {
        stops.splice(at, 1);
      }
      await stop();
    }
  };
  stops.push(once);
  return once;
}

/** Run every registered stop, newest first; a stop that throws does not keep the rest. */
export async function stopAll() {
  if (stopping) {
    return;
  }
  stopping = true;
  for (const stop of [...stops].reverse()) {
    try {
      await stop();
    } catch (error) {
      console.error(`stop failed: ${/** @type {Error} */ (error).message}`);
    }
  }
  stopping = false;
}

for (const signal of /** @type {const} */ (["SIGINT", "SIGTERM", "SIGHUP"])) {
  process.once(signal, async () => {
    await stopAll();
    process.exit(130);
  });
}

/**
 * Run a script's main function under an overall bound, stop what it started, and exit
 * nonzero if it threw or ran out of time.
 * @param {number} boundMs @param {() => Promise<void>} main
 */
export async function runBounded(boundMs, main) {
  const bound = setTimeout(async () => {
    console.error(`stopped: not done in ${boundMs / 1000} s`);
    await stopAll();
    process.exit(2);
  }, boundMs);
  try {
    await main();
  } catch (error) {
    console.error(/** @type {Error} */ (error).stack ?? String(error));
    process.exitCode = 1;
  } finally {
    clearTimeout(bound);
    await stopAll();
  }
}
