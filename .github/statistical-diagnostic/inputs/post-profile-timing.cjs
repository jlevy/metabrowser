"use strict";

// Loaded only from capture()'s finalizer, after success or failure ends the attempt.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const EXPORT_DEADLINE_MS = 1000;

function collectTiming() {
  const navigation = performance.getEntriesByType("navigation");
  const resources = performance.getEntriesByType("resource");
  const serialize = (entry) => ({
    ...entry.toJSON(),
    // PerformanceServerTiming properties are getters, not enumerable own keys.
    serverTiming: Array.from(entry.serverTiming || [], (timing) => ({
      name: timing.name,
      duration: timing.duration,
      description: timing.description,
    })),
  });
  const blockingUrls = new Set(
    Array.from(document.querySelectorAll('link[rel~="stylesheet"]'))
      .filter((link) => !link.disabled && (!link.media || matchMedia(link.media).matches))
      .map((link) => link.href),
  );
  return {
    time_origin_epoch_ms: performance.timeOrigin,
    exported_at_ms: performance.now(),
    document_url: location.href,
    document_ready_state: document.readyState,
    visibility: document.visibilityState,
    navigation: navigation.map(serialize),
    resource_entries_observed: resources.length,
    css: resources
      .filter((entry) => new URL(entry.name).pathname.endsWith(".css"))
      .map((entry) => ({
        ...serialize(entry),
        startup_style_by_probe_rule:
          blockingUrls.has(entry.name) &&
          entry.startTime < Number(navigation[0]?.domContentLoadedEventEnd),
      })),
  };
}

async function retain(session, options) {
  const output = path.join(path.dirname(options.output), "timing", path.basename(options.output));
  const row = {
    schema_version: 1,
    source: "post-profile PerformanceNavigationTiming and PerformanceResourceTiming",
    requested_url: options.url,
    raw_profile: path.basename(options.output),
    raw_profile_present: false,
    errors: [],
  };
  try {
    const bytes = fs.readFileSync(options.output);
    row.raw_profile_present = true;
    row.raw_profile_sha256 = crypto.createHash("sha256").update(bytes).digest("hex");
    const raw = JSON.parse(bytes);
    row.raw_identity = {
      measurement_origin: raw.measurement_origin ?? null,
      measurement_run_id: raw.measurement_run_id ?? null,
      time_origin_epoch_ms: raw.time_origin_epoch_ms ?? null,
      resource_timing_capacity: raw.resource_timing_capacity ?? null,
      resource_timing_buffer_full: raw.resource_timing_buffer_full ?? null,
    };
  } catch (error) {
    if (error.code !== "ENOENT") row.errors.push({ operation: "raw-profile", error: String(error) });
  }
  let timer;
  try {
    if (!session) throw new Error("No CDP session was established; timing unavailable");
    const result = await Promise.race([
      session.send("Runtime.evaluate", {
        expression: `(${collectTiming.toString()})()`,
        returnByValue: true,
        awaitPromise: false,
        userGesture: false,
        timeout: EXPORT_DEADLINE_MS,
      }),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("Post-profile timing export deadline")), EXPORT_DEADLINE_MS);
      }),
    ]);
    if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
    if (!result.result?.value) throw new Error("Post-profile timing export returned no value");
    row.browser = result.result.value;
  } catch (error) {
    row.errors.push({ operation: "browser-timing", error: String(error) });
  } finally {
    clearTimeout(timer);
  }
  fs.mkdirSync(path.dirname(output), { recursive: true });
  fs.writeFileSync(output, `${JSON.stringify(row, null, 2)}\n`, { encoding: "utf8", flag: "wx" });
  return row;
}

module.exports = { collectTiming, retain };
