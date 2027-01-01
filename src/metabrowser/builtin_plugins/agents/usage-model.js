// Plot geometry for the Agents usage route. All counting, ownership and range selection
// happen on the server. Empty clock intervals still take up their share of the axis.

/** @typedef {"responses" | "input" | "output"} Metric */
/** @typedef {Record<Metric, number>} Counts */
/** @typedef {{agent:string,model:string|null}} ModelIdentity */
/** @typedef {{amount:number,group:ModelIdentity|null,combined:boolean,at?:number}} PacketPart */
/** @typedef {Counts} MeterCeilings */
/** @typedef {"cached_input" | "cache_write_input" | "reasoning_output"} Subclass */
/** @typedef {Counts & {agent:string, model:string|null,details:Record<Subclass,{tokens:number,reported:number}>}} Group */
/** @typedef {{at:number, agent:string, model:string|null, input:number, output:number, cached_input:number|null, cache_write_input:number|null, reasoning_output:number|null}} Packet */
/** @typedef {Packet & {id:string}} RecentPacket */
/** @typedef {Counts & {start:number, groups:Group[], segments:Packet[], segments_omitted:number}} Bucket */
/** @typedef {{agent:string, window:string, at:number, used_pct:number|null, reset_at:number|null}} RateLimit */
/** @typedef {{catalog_version:string|null, cost_usd:number|null, priced_requests:number, default_assumed_requests:number, partially_priced_requests:number, unpriced_requests:number, priced_tokens:number, unpriced_tokens:number}} UrollupPricingDetail */
/** @typedef {{engine:string, available:boolean, version?:string|null, reason?:string, remedy?:{text?:string, command?:string|null}|null, pricing?:UrollupPricingDetail|null}} UsagePricing */
/** @typedef {{partial:boolean,notes:string[],sampled_files:number,pending_homes:number,sources:string[],history_state?:"indexing"|"ready"|"error",history_cache?:string,history_files_done?:number,history_files_total?:number,oldest_response_at?:number|null,engines?:{usage?:string,pricing?:string|null}}} Coverage */
/** @typedef {{range:string, start:number, now:number, bucket_seconds:number, totals:Counts, groups:Group[], buckets:Bucket[], latest:Packet|null, recent?:RecentPacket[], rate_limits?:RateLimit[], pricing?:UsagePricing, coverage:Coverage}} Usage */

/** @param {Usage} usage */
export function discovering(usage) {
  return usage.coverage.pending_homes > 0 && usage.coverage.sampled_files === 0;
}

export const RANGES = ["live", "5m", "15m", "60m", "6h", "24h", "7d", "30d", "90d", "all"];
export const PRICING_RANGES = new Set(["7d", "30d", "90d", "all"]);
export const LIVE_BUCKETS = /** @type {const} */ (["5s", "10s", "30s", "1m"]);
export const DEFAULT_LIVE_BUCKET = LIVE_BUCKETS[0];

/** @param {string} range */
export function historyRangeLabel(range) {
  return range === "live" ? "1m" : range;
}

// Initial five-second ceilings. A lane expands to accommodate sustained demand without
// changing its scale as traffic quiets.
export const LANES = /** @type {const} */ ([
  { key: "responses", label: "Responses", ceiling: 10 },
  { key: "input", label: "Input tokens", ceiling: 1_000_000 },
  { key: "output", label: "Output tokens", ceiling: 5_000 },
]);

/** @type {MeterCeilings} */
export const METER_CEILINGS = {
  responses: LANES[0].ceiling,
  input: LANES[1].ceiling,
  output: LANES[2].ceiling,
};

/** @param {number} bucketSeconds */
export function meterStartCeilings(bucketSeconds) {
  const ratio = bucketSeconds / 5;
  return {
    responses: METER_CEILINGS.responses * ratio,
    input: METER_CEILINGS.input * ratio,
    output: METER_CEILINGS.output * ratio,
  };
}

/** @param {number} total @param {Pick<Usage, "start" | "now">} window */
export function perMinute(total, window) {
  const seconds = window.now - window.start;
  return seconds > 0 ? (total * 60) / seconds : 0;
}

/** @param {number} ceiling @param {number} peak */
export function expandedCeiling(ceiling, peak) {
  while (peak > ceiling) {
    ceiling *= 2;
  }
  return ceiling;
}

/** Each metric has its own scale that never shrinks during this mount.
 * @param {MeterCeilings} previous @param {ReadonlyArray<Bucket>} bins
 * @returns {MeterCeilings} */
export function meterCeilings(previous, bins) {
  const ceilings = { ...previous };
  for (const bin of bins) {
    for (const { key } of LANES) {
      ceilings[key] = expandedCeiling(ceilings[key], bin[key]);
    }
  }
  return ceilings;
}

/** @param {Usage} usage */
export function clockBins(usage) {
  const width = usage.bucket_seconds;
  const indexed = new Map(usage.buckets.map((bucket) => [bucket.start, bucket]));
  /** @type {Bucket[]} */
  const result = [];
  for (let at = Math.floor(usage.start / width) * width; at <= usage.now; at += width) {
    result.push(
      indexed.get(at) ?? {
        start: at,
        responses: 0,
        input: 0,
        output: 0,
        groups: [],
        segments: [],
        segments_omitted: 0,
      },
    );
  }
  return result;
}

/** Preserve message boundaries inside each model and identify any combined tail.
 * @param {Bucket} bin @param {Metric} key @returns {PacketPart[]} */
export function packetParts(bin, key) {
  if (bin[key] <= 0) {
    return [];
  }
  const parts = bin.segments
    .map((packet) => ({
      amount: key === "responses" ? 1 : packet[key],
      group: { agent: packet.agent, model: packet.model },
      combined: false,
      at: packet.at,
    }))
    .filter(({ amount }) => amount > 0);
  /** @type {Map<string, number>} */
  const represented = new Map();
  for (const part of parts) {
    const owner = groupKey(part.group);
    represented.set(owner, (represented.get(owner) ?? 0) + part.amount);
  }
  let remainder = bin[key] - parts.reduce((sum, part) => sum + part.amount, 0);
  if (remainder < 0) {
    return [{ amount: bin[key], group: null, combined: true }];
  }
  /** @type {PacketPart[]} */
  const result = [...parts];
  if (remainder > 0) {
    const groups = new Map(bin.groups.map((group) => [groupKey(group), group]));
    const tails = bin.groups.map((group) => ({
      amount: group[key] - (represented.get(groupKey(group)) ?? 0),
      group: { agent: group.agent, model: group.model },
      combined: true,
    }));
    const assigned = tails.reduce((sum, part) => sum + part.amount, 0);
    // An inconsistent group cannot explain a capped tail. Keep that residual neutral.
    const coherent =
      groups.size === bin.groups.length &&
      [...represented.keys()].every((owner) => groups.has(owner)) &&
      tails.every((part) => part.amount >= 0) &&
      assigned <= remainder;
    if (coherent) {
      result.push(...tails.filter((part) => part.amount > 0));
      remainder -= assigned;
    }
    if (remainder > 0) {
      result.push({ amount: remainder, group: null, combined: true });
    }
  }
  // Stable sorting keeps each model's observed message order and its aggregate last.
  return result.sort((left, right) => {
    if (!left.group || !right.group) {
      return Number(!left.group) - Number(!right.group);
    }
    const a = groupKey(left.group);
    const b = groupKey(right.group);
    return a < b ? -1 : a > b ? 1 : 0;
  });
}

/** @param {ModelIdentity} group */
export function groupKey(group) {
  return JSON.stringify([group.agent, group.model]);
}
