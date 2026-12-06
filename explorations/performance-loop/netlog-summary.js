// Privacy-safe redacted timing projection for Chromium NetLog captures.
//
// Chromium writes `--log-net-log` JSON with every network event, which can
// contain query strings, hosts, and (in sensitive modes) headers or cookies.
// This module projects only bounded timing breakdowns keyed by sanitized URL
// pathname so raw NetLog files stay in disposable scratch or an opt-in sidecar
// and never enter committed profiles or error messages.

const INT32_MIN = -2_147_483_648;
const INT32_MAX = 2_147_483_647;
const MAX_SLOWEST_REQUESTS = 10;
const NETLOG_SUMMARY_SCHEMA = "chrome-netlog-summary/v1";
const NETLOG_CAPTURE_MODE = "Default";

const DNS_EVENT_NAMES = new Set([
  "HOST_RESOLVER_IMPL_REQUEST",
  "HOST_RESOLVER_MANAGER_REQUEST",
  "HOST_RESOLVER_SYSTEM_TASK",
]);

const CONNECT_EVENT_NAMES = new Set(["TCP_CONNECT", "TCP_CONNECT_ATTEMPT"]);

function isSignedInt32(value) {
  return Number.isInteger(value) && value >= INT32_MIN && value <= INT32_MAX;
}

function parseTimestampMs(raw) {
  if (typeof raw === "number" && Number.isFinite(raw)) {
    return raw;
  }
  if (typeof raw === "string" && /^-?\d+(?:\.\d+)?$/.test(raw.trim())) {
    const parsed = Number(raw.trim());
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function roundMs(value) {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
    return null;
  }
  return Number(value.toFixed(1));
}

function sanitizeUrlPath(rawUrl, targetOrigin) {
  if (typeof rawUrl !== "string" || !rawUrl) {
    return null;
  }
  let parsed;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return null;
  }
  if (targetOrigin && parsed.origin !== targetOrigin) {
    return null;
  }
  // Keep only the pathname so query strings, tokens, fragments, and credentials
  // never appear in the projected summary.
  return parsed.pathname || "/";
}

function invertNameMap(mapping) {
  const inverted = new Map();
  if (!mapping || typeof mapping !== "object") {
    return inverted;
  }
  for (const [name, code] of Object.entries(mapping)) {
    if (Number.isInteger(code)) {
      inverted.set(code, name);
    }
  }
  return inverted;
}

function maxOrNull(values) {
  let current = null;
  for (const value of values) {
    if (typeof value === "number" && Number.isFinite(value)) {
      current = current === null ? value : Math.max(current, value);
    }
  }
  return current === null ? null : roundMs(current);
}

function sumSpanMs(openMap, eventName, phase, timeMs, totals) {
  if (phase === "PHASE_BEGIN") {
    if (!openMap.has(eventName)) {
      openMap.set(eventName, timeMs);
    }
    return;
  }
  if (phase === "PHASE_END" && openMap.has(eventName)) {
    const started = openMap.get(eventName);
    openMap.delete(eventName);
    const delta = timeMs - started;
    if (delta >= 0) {
      totals.set(eventName, (totals.get(eventName) || 0) + delta);
    }
  }
}

function unavailableSummary(reason) {
  return {
    available: false,
    capture_mode: NETLOG_CAPTURE_MODE,
    error: reason,
    schema: NETLOG_SUMMARY_SCHEMA,
  };
}

function summarizeNetLogObject(document, options = {}) {
  if (!document || typeof document !== "object" || Array.isArray(document)) {
    return unavailableSummary("netlog document is not a JSON object");
  }
  const constants = document.constants;
  const events = document.events;
  if (!constants || typeof constants !== "object" || !Array.isArray(events)) {
    return unavailableSummary("netlog document is missing constants or events array");
  }

  let targetOrigin = "";
  if (options.targetOrigin) {
    try {
      targetOrigin = new URL(options.targetOrigin).origin;
    } catch {
      targetOrigin = "";
    }
  }

  const eventTypeByCode = invertNameMap(constants.logEventTypes);
  const phaseByCode = invertNameMap(constants.logEventPhase);
  const sourceTypeByCode = invertNameMap(constants.logSourceType);

  const sourceRecords = new Map();
  let negativeSourceIdsSeen = 0;
  let negativeDependencyIdsSeen = 0;

  const ensureSource = (sourceId, sourceTypeName) => {
    let record = sourceRecords.get(sourceId);
    if (!record) {
      record = {
        connectMs: 0,
        dependencies: new Set(),
        dnsMs: 0,
        firstTimeMs: null,
        headersEndMs: null,
        id: sourceId,
        lastBodyEndMs: null,
        lastTimeMs: null,
        openPhases: new Map(),
        path: null,
        phaseTotals: new Map(),
        readBodyFirstBeginMs: null,
        requestAliveBeginMs: null,
        requestAliveEndMs: null,
        sendRequestBeginMs: null,
        sourceType: sourceTypeName || "",
      };
      sourceRecords.set(sourceId, record);
    } else if (sourceTypeName && !record.sourceType) {
      record.sourceType = sourceTypeName;
    }
    return record;
  };

  for (const event of events) {
    if (!event || typeof event !== "object") {
      continue;
    }
    const source = event.source;
    if (!source || typeof source !== "object" || !isSignedInt32(source.id)) {
      continue;
    }
    if (source.id < 0) {
      negativeSourceIdsSeen += 1;
    }
    const timeMs = parseTimestampMs(event.time);
    const sourceTypeName = sourceTypeByCode.get(source.type) || "";
    const eventName = eventTypeByCode.get(event.type) || "";
    const phaseName = phaseByCode.get(event.phase) || "PHASE_NONE";
    const record = ensureSource(source.id, sourceTypeName);

    if (timeMs !== null) {
      if (record.firstTimeMs === null || timeMs < record.firstTimeMs) {
        record.firstTimeMs = timeMs;
      }
      if (record.lastTimeMs === null || timeMs > record.lastTimeMs) {
        record.lastTimeMs = timeMs;
      }
    }

    const params = event.params && typeof event.params === "object" ? event.params : null;
    if (params) {
      if (typeof params.url === "string" && record.path === null) {
        const sanitized = sanitizeUrlPath(params.url, targetOrigin);
        if (sanitized !== null) {
          record.path = sanitized;
        }
      }
      const dependency = params.source_dependency;
      if (dependency && typeof dependency === "object" && isSignedInt32(dependency.id)) {
        if (dependency.id < 0) {
          negativeDependencyIdsSeen += 1;
        }
        record.dependencies.add(dependency.id);
      }
    }

    if (timeMs === null || !eventName) {
      continue;
    }

    if (eventName === "REQUEST_ALIVE") {
      if (phaseName === "PHASE_BEGIN" && record.requestAliveBeginMs === null) {
        record.requestAliveBeginMs = timeMs;
      } else if (phaseName === "PHASE_END") {
        record.requestAliveEndMs = timeMs;
      }
    } else if (eventName === "HTTP_TRANSACTION_SEND_REQUEST") {
      if (phaseName === "PHASE_BEGIN" && record.sendRequestBeginMs === null) {
        record.sendRequestBeginMs = timeMs;
      }
      sumSpanMs(record.openPhases, eventName, phaseName, timeMs, record.phaseTotals);
    } else if (eventName === "HTTP_TRANSACTION_READ_HEADERS") {
      if (phaseName === "PHASE_END") {
        record.headersEndMs = timeMs;
      }
      sumSpanMs(record.openPhases, eventName, phaseName, timeMs, record.phaseTotals);
    } else if (eventName === "HTTP_TRANSACTION_READ_BODY") {
      if (phaseName === "PHASE_BEGIN" && record.readBodyFirstBeginMs === null) {
        record.readBodyFirstBeginMs = timeMs;
      } else if (phaseName === "PHASE_END") {
        record.lastBodyEndMs = timeMs;
      }
      sumSpanMs(record.openPhases, eventName, phaseName, timeMs, record.phaseTotals);
    } else if (DNS_EVENT_NAMES.has(eventName) || CONNECT_EVENT_NAMES.has(eventName)) {
      sumSpanMs(record.openPhases, eventName, phaseName, timeMs, record.phaseTotals);
    }
  }

  const directPhaseSum = (record, names) => {
    let total = 0;
    let found = false;
    for (const name of names) {
      if (record.phaseTotals.has(name)) {
        total += record.phaseTotals.get(name);
        found = true;
      }
    }
    return found ? total : null;
  };

  const linkedPhaseSum = (rootRecord, names) => {
    const visited = new Set([rootRecord.id]);
    const queue = [rootRecord];
    let total = 0;
    let found = false;
    while (queue.length > 0) {
      const current = queue.shift();
      const local = directPhaseSum(current, names);
      if (local !== null) {
        total += local;
        found = true;
      }
      for (const depId of current.dependencies) {
        if (!visited.has(depId)) {
          visited.add(depId);
          const depRecord = sourceRecords.get(depId);
          if (depRecord) {
            queue.push(depRecord);
          }
        }
      }
    }
    return found ? total : null;
  };

  const requests = [];
  for (const record of sourceRecords.values()) {
    const isUrlRequest =
      record.sourceType === "URL_REQUEST" ||
      record.requestAliveBeginMs !== null ||
      record.sendRequestBeginMs !== null;
    if (!isUrlRequest || record.path === null) {
      continue;
    }
    const startMs = record.requestAliveBeginMs ?? record.firstTimeMs;
    const endMs = record.requestAliveEndMs ?? record.lastTimeMs;
    const totalMs = startMs !== null && endMs !== null ? Math.max(0, endMs - startMs) : null;
    const preRequestDelayMs =
      startMs !== null && record.sendRequestBeginMs !== null
        ? Math.max(0, record.sendRequestBeginMs - startMs)
        : null;
    const dnsMs = linkedPhaseSum(record, DNS_EVENT_NAMES);
    const socketConnectMs = linkedPhaseSum(record, CONNECT_EVENT_NAMES);
    const sendRequestMs = record.phaseTotals.get("HTTP_TRANSACTION_SEND_REQUEST") ?? null;
    const readHeadersMs = record.phaseTotals.get("HTTP_TRANSACTION_READ_HEADERS") ?? null;

    let readBodyMs = null;
    if (record.lastBodyEndMs !== null) {
      const bodyAnchor = record.headersEndMs ?? record.readBodyFirstBeginMs;
      if (bodyAnchor !== null) {
        readBodyMs = Math.max(0, record.lastBodyEndMs - bodyAnchor);
      }
    } else if (record.phaseTotals.has("HTTP_TRANSACTION_READ_BODY")) {
      readBodyMs = record.phaseTotals.get("HTTP_TRANSACTION_READ_BODY");
    }

    requests.push({
      dns_ms: roundMs(dnsMs),
      path: record.path,
      pre_request_delay_ms: roundMs(preRequestDelayMs),
      read_body_ms: roundMs(readBodyMs),
      read_headers_ms: roundMs(readHeadersMs),
      send_request_ms: roundMs(sendRequestMs),
      socket_connect_ms: roundMs(socketConnectMs),
      total_ms: roundMs(totalMs),
    });
  }

  requests.sort((left, right) => {
    const totalDiff = (right.total_ms ?? -1) - (left.total_ms ?? -1);
    if (totalDiff !== 0) {
      return totalDiff;
    }
    const preDiff = (right.pre_request_delay_ms ?? -1) - (left.pre_request_delay_ms ?? -1);
    if (preDiff !== 0) {
      return preDiff;
    }
    return left.path.localeCompare(right.path);
  });

  return {
    available: true,
    capture_mode: NETLOG_CAPTURE_MODE,
    events_total: events.length,
    max_dns_ms: maxOrNull(requests.map((item) => item.dns_ms)),
    max_loopback_body_stall_ms: maxOrNull(requests.map((item) => item.read_body_ms)),
    max_pre_request_delay_ms: maxOrNull(requests.map((item) => item.pre_request_delay_ms)),
    max_read_headers_ms: maxOrNull(requests.map((item) => item.read_headers_ms)),
    max_socket_connect_ms: maxOrNull(requests.map((item) => item.socket_connect_ms)),
    max_total_ms: maxOrNull(requests.map((item) => item.total_ms)),
    negative_dependency_ids_seen: negativeDependencyIdsSeen,
    negative_source_ids_seen: negativeSourceIdsSeen,
    requests_matched: requests.length,
    schema: NETLOG_SUMMARY_SCHEMA,
    slowest_requests: requests.slice(0, MAX_SLOWEST_REQUESTS),
  };
}

function summarizeNetLogText(rawText, options = {}) {
  if (typeof rawText !== "string" || !rawText.trim()) {
    return unavailableSummary("netlog file is empty");
  }
  let parsed;
  try {
    parsed = JSON.parse(rawText);
  } catch {
    // Never include raw NetLog snippets in the error string.
    return unavailableSummary("netlog JSON parse failed");
  }
  return summarizeNetLogObject(parsed, options);
}

module.exports = {
  NETLOG_CAPTURE_MODE,
  NETLOG_SUMMARY_SCHEMA,
  isSignedInt32,
  sanitizeUrlPath,
  summarizeNetLogObject,
  summarizeNetLogText,
};
