// Plot geometry for the Agents usage route. All counting, ownership and range selection
// happen on the server. Empty clock intervals still take up their share of the axis.

/** @typedef {"responses" | "input" | "output"} Metric */
/** @typedef {Record<Metric, number>} Counts */
/** @typedef {"cached_input" | "cache_write_input" | "reasoning_output"} Subclass */
/** @typedef {Counts & {agent:string, model:string|null,details:Record<Subclass,{tokens:number,reported:number}>}} Group */
/** @typedef {{at:number, agent:string, model:string|null, input:number, output:number, cached_input:number|null, cache_write_input:number|null, reasoning_output:number|null}} Packet */
/** @typedef {Counts & {start:number, groups:Group[], segments:Packet[], segments_omitted:number}} Bucket */
/** @typedef {{partial:boolean,notes:string[],sampled_files:number,pending_homes:number,sources:string[],history_state?:"indexing"|"ready"|"error",history_files_done?:number,history_files_total?:number,oldest_response_at?:number|null}} Coverage */
/** @typedef {{range:string, start:number, now:number, bucket_seconds:number, totals:Counts, groups:Group[], buckets:Bucket[], latest:Packet|null, coverage:Coverage}} Usage */

/** @param {Usage} usage */
export function discovering(usage) {
  return usage.coverage.pending_homes > 0 && usage.coverage.sampled_files === 0;
}

export const RANGES = ["live", "5m", "15m", "60m", "6h", "24h", "7d", "30d", "90d"];
// Initial five-second ceilings from the live-meter prototype. A lane can expand
// to accommodate sustained demand without changing its scale as traffic quiets.
export const LANES = /** @type {const} */ ([
  { key: "responses", label: "Responses", ceiling: 10 },
  { key: "input", label: "Input tokens", ceiling: 1_000_000 },
  { key: "output", label: "Output tokens", ceiling: 5_000 },
]);

/** @param {number} ceiling @param {number} peak */
export function expandedCeiling(ceiling, peak) {
  while (peak > ceiling) {
    ceiling *= 2;
  }
  return ceiling;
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

/** The fill includes the undisplayed packets when the server capped the detail.
 * @param {Bucket} bin @param {Metric} key */
export function packetParts(bin, key) {
  const parts = bin.segments
    .map((packet) => (key === "responses" ? 1 : packet[key]))
    .filter((value) => value > 0);
  const remainder = bin[key] - parts.reduce((sum, value) => sum + value, 0);
  if (remainder > 0) {
    parts.push(remainder);
  }
  return parts;
}

/** @param {Group} group */
export function groupKey(group) {
  return JSON.stringify([group.agent, group.model]);
}
