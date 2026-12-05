import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SHA = (bytes) => createHash("sha256").update(bytes).digest("hex");
const metrics = ["interaction_p95_ms", "ttfb_ms"];
const references = ["published", "earlier"];
const roles = [...references, "held"];
const base = path.dirname(fileURLToPath(import.meta.url));
const parse = (file) => JSON.parse(fs.readFileSync(file));

// Use t = sqrt(df) tan(theta) to transform Student's density to cos(theta)^(df-1).
// Normalize by integrating the same function over [0, pi/2]. No beta function,
// gamma routine, production quantile code or third-party statistics library.
function integrate(end, df) {
  const panels = 1024,
    dx = end / panels;
  const height = (i) => Math.cos(i * dx) ** (df - 1);
  let sum = height(0) + height(panels);
  for (let i = 1; i < panels; i++) {
    sum += (i % 2 ? 4 : 2) * height(i);
  }
  return (sum * dx) / 3;
}
function critical(df, coverage) {
  assert(df >= 1 - 1e-12);
  df = Math.max(1, df);
  const target = coverage * integrate(Math.PI / 2, df);
  let lo = 0,
    hi = Math.PI / 2;
  for (let i = 0; i < 50; i++) {
    const mid = (lo + hi) / 2;
    if (integrate(mid, df) < target) {
      lo = mid;
    } else {
      hi = mid;
    }
  }
  return Math.sqrt(df) * Math.tan((lo + hi) / 2);
}
function moments(data) {
  let mean = 0,
    m2 = 0,
    n = 0;
  for (const x of data) {
    const delta = x - mean;
    n++;
    mean += delta / n;
    m2 += delta * (x - mean);
  }
  return { n, mean: n ? mean : null, variance: n > 1 ? m2 / (n - 1) : null };
}
function calculate(pairs, coverage) {
  const strata = pairs
    .map((group) => group.filter(([a, b]) => a > 0 && b > 0).map(([a, b]) => Math.log(a / b)))
    .map(moments);
  const counts = strata.map((h) => h.n);
  const total = pairs.reduce((n, g) => n + g.length, 0);
  const zeros = total - counts.reduce((a, b) => a + b, 0);
  const out = {
    total,
    counts,
    zero_pairs: zeros,
    strata,
    estimate: null,
    df: null,
    ratio_interval: null,
    degenerate: false,
  };
  if (zeros || counts.some((n) => n < 2)) {
    return out;
  }
  const H = strata.length;
  const logMean = strata.reduce((s, h) => s + h.mean / H, 0);
  const vh = strata.map((h) => h.variance / h.n / H ** 2);
  const v = vh.reduce((a, b) => a + b, 0);
  out.estimate = Math.exp(logMean);
  if (!v) {
    out.degenerate = true;
    out.ratio_interval = [out.estimate, out.estimate];
    return out;
  }
  out.df = v ** 2 / vh.reduce((s, a, i) => s + a ** 2 / (counts[i] - 1), 0);
  const distance = critical(out.df, coverage) * Math.sqrt(v);
  out.ratio_interval = [Math.exp(logMean - distance), Math.exp(logMean + distance)];
  return out;
}
function decision([lo, hi]) {
  return {
    direction: lo > 1 ? "slower" : hi < 1 ? "faster" : "inconclusive",
    practically_slower: lo > 1.3,
    practically_faster: hi < 1 / 1.3,
    within_margin: lo > 1 / 1.3 && hi < 1.3,
    excludes_material_slowdown: hi < 1.3,
  };
}
function replay(paths, prior) {
  const freeze = path.join(
    base,
    prior ? "../cli-0170-statistical-analysis" : "../cli-0170-statistical-qualification-analysis",
  );
  const rosterFile = fs.readFileSync(path.join(freeze, "schedule.json.txt"));
  const schedule = JSON.parse(rosterFile);
  const scheduleDigest = SHA(rosterFile);
  const identityBytes = prior
    ? null
    : fs.readFileSync(path.join(freeze, "frozen-identities.json.txt"));
  if (!prior) {
    assert.equal(
      scheduleDigest,
      "31e750686e2bfc3eea7deb0c7f882db119912b990f8f5eddfceaee46d4a9a4d4",
    );
    assert.equal(
      SHA(identityBytes),
      "9590112a84794711fbe290289e8465701f906f197921314f40df4ca5b8edb844",
    );
  }
  const fixed = identityBytes ? JSON.parse(identityBytes) : null;
  assert.equal(paths.length, 8);
  const input = new Map(
    paths.map((p) => {
      const c = parse(p);
      return [c.shard_id, { c, p }];
    }),
  );
  assert.equal(input.size, 8);
  const nonces = new Set(),
    machines = new Set(),
    hostIssues = [];
  const tallies = Object.fromEntries(roles.map((r) => [r, { scheduled: 0, admitted: 0 }]));
  const hard = Object.fromEntries(roles.map((r) => [r, []]));
  let heldAdmitted = 0,
    slots = 0,
    commonSoftware = null;
  const pairs = Object.fromEntries(
    [...references, "aa"].flatMap((r) =>
      metrics.map((m) => [`${r}/${m}`, Array.from({ length: 8 }, () => [])]),
    ),
  );
  const rawManifest = createHash("sha256");
  for (const [h, plan] of schedule.shards.entries()) {
    const { c, p } = input.get(plan.id);
    const root = fs.realpathSync(path.dirname(p)) + path.sep;
    assert.equal(c.schedule_sha256, scheduleDigest);
    if (fixed) {
      assert.equal(c.experiment_id, fixed.experiment_id);
      assert.equal(c.identities_sha256, SHA(identityBytes));
      assert.deepEqual(c.identities, fixed.roles);
    } else {
      for (const r of roles) {
        assert.equal(c.identities[r].commit, schedule.sources[r]);
      }
    }
    const host = c.host_identity;
    assert(host.runner_id && !machines.has(host.runner_id));
    machines.add(host.runner_id);
    if (
      !c.integrity_ok ||
      [
        "architecture",
        "node",
        "uv",
        "python",
        "lock_sha256",
        "capture_sha256",
        "chrome",
        "corpus",
      ].some((k) => !host[k])
    ) {
      hostIssues.push(plan.id);
    }
    if (c.integrity_ok) {
      assert(host.chrome?.product && host.chrome?.revision && host.chrome?.jsVersion);
      assert(
        host.corpus?.recipe_sha256 && host.corpus.visible_files > 0 && host.corpus.visible_dirs > 0,
      );
      const software = Object.fromEntries(
        [
          "architecture",
          "node",
          "uv",
          "python",
          "lock_sha256",
          "capture_sha256",
          "chrome",
          "corpus",
        ].map((k) => [k, host[k]]),
      );
      if (commonSoftware) {
        assert.deepEqual(software, commonSoftware);
      } else {
        commonSoftware = software;
      }
    }
    assert.equal(plan.units.length, c.units.length);
    for (const [i, u] of plan.units.entries()) {
      const observed = c.units[i];
      assert.equal(observed.kind, u.kind);
      assert.equal(observed.id, u.id);
      assert.deepEqual(observed.roles, u.roles);
      assert.equal(observed.arms.length, u.roles.length);
      const values = new Map();
      for (const [j, role] of u.roles.entries()) {
        const arm = observed.arms[j];
        slots++;
        assert.equal(arm.slot, j + 1);
        assert.equal(arm.id, `${u.id}-s${j + 1}`);
        assert.equal(arm.role, role);
        if (u.kind === "triplet") {
          tallies[role].scheduled++;
        }
        if (arm.status !== "admitted") {
          assert(["not-run", "refused"].includes(arm.status) && arm.refusal);
          continue;
        }
        assert.equal(arm.capture_exit, 0);
        assert.equal(typeof arm.hard_gate_failed, "boolean");
        assert.equal(arm.record_exit, arm.hard_gate_failed ? 1 : 0);
        if (arm.hard_gate_failed) {
          hard[role].push(arm.id);
        }
        if (role === "held") {
          heldAdmitted++;
        }
        if (u.kind === "triplet") {
          tallies[role].admitted++;
        }
        assert(arm.nonce && !nonces.has(arm.nonce));
        nonces.add(arm.nonce);
        assert(!path.isAbsolute(arm.raw_path));
        const f = fs.realpathSync(path.resolve(root, arm.raw_path));
        assert(f.startsWith(root));
        const bytes = fs.readFileSync(f),
          digest = SHA(bytes),
          raw = JSON.parse(bytes);
        rawManifest.update(`${arm.id} ${digest}\n`);
        if (arm.raw_sha256 !== undefined) {
          assert.equal(arm.raw_sha256, digest);
        }
        const row = arm.ledger_row;
        assert.equal(row.commit, c.identities[role].commit);
        assert.equal(row.artifact_sha256, c.identities[role].wheel_sha256);
        if (fixed) {
          assert.equal(row.experiment, fixed.experiment_id);
        }
        assert.equal(row.measurement_run_id, arm.nonce);
        assert.equal(raw.measurement_run_id, arm.nonce);
        assert(raw.measurement_origin);
        assert.equal(raw.measurement_origin, row.measurement_origin);
        assert.equal(raw.measurement_valid, true);
        assert.equal(row.measurement_valid, true);
        for (const m of metrics) {
          assert.equal(raw[m], row[m]);
          assert(Number.isFinite(raw[m]) && raw[m] >= 0);
        }
        values.set(u.kind === "aa" ? u.aa_labels[j] : role, raw);
      }
      const add = (key, a, b) => {
        if (!values.has(a) || !values.has(b)) {
          return;
        }
        for (const m of metrics) {
          pairs[`${key}/${m}`][h].push([values.get(a)[m], values.get(b)[m]]);
        }
      };
      if (u.kind === "aa") {
        add("aa", "y", "x");
      } else {
        for (const r of references) {
          add(r, "held", r);
        }
      }
    }
  }
  assert.equal(slots, 448);
  const unavailable = Object.values(tallies).map((t) => 1 - t.admitted / t.scheduled);
  const admissionWarnings = [];
  if (Math.max(...unavailable) > 0.15) {
    admissionWarnings.push("role-unavailable-rate-over-15-percent");
  }
  if (Math.max(...unavailable) - Math.min(...unavailable) > 0.1) {
    admissionWarnings.push("role-unavailable-rate-difference-over-10-percentage-points");
  }
  if (hostIssues.length) {
    admissionWarnings.push("shard-integrity-or-host-identity");
  }
  const aa = Object.fromEntries(
    metrics.map((m) => {
      const r = calculate(pairs[`aa/${m}`], 0.975);
      const ci = r.ratio_interval;
      return [
        m,
        {
          ...r,
          meets_floor: r.total >= 24 && r.counts.every((n) => n >= 2),
          signal: Boolean(ci && !r.degenerate && (ci[0] > 1 || ci[1] < 1)),
        },
      ];
    }),
  );
  if (Object.values(aa).some((v) => !v.meets_floor)) {
    admissionWarnings.push("insufficient-same-build-controls");
  }
  if (Object.values(aa).some((v) => v.zero_pairs)) {
    admissionWarnings.push("same-build-zero-metric");
  }
  if (Object.values(aa).some((v) => v.signal)) {
    admissionWarnings.push("same-build-pseudo-role-signal");
  }
  const contrasts = Object.fromEntries(
    references.flatMap((ref) =>
      metrics.map((m) => {
        const key = `${ref}/${m}`,
          c = calculate(pairs[key], 0.9875);
        const eligible =
          !admissionWarnings.length &&
          c.total >= 96 &&
          c.counts.every((n) => n >= 12) &&
          !c.zero_pairs &&
          !c.degenerate;
        return [key, { ...c, decision: eligible ? decision(c.ratio_interval) : null }];
      }),
    ),
  );
  const ds = Object.values(contrasts).map((v) => v.decision);
  const statistical = ds.some((d) => d === null)
    ? "withheld"
    : ds.some((d) => d.practically_slower)
      ? "meaningful-slowdown-detected"
      : ds.every((d) => d.within_margin)
        ? "all-four-within-margin"
        : "inconclusive";
  const fresh = hard.held.length
    ? "blocked-candidate-hard-gate"
    : {
        withheld: "withheld-insufficient-or-invalid-evidence",
        "meaningful-slowdown-detected": "blocked-meaningful-slowdown",
        "all-four-within-margin": "within-margin-pending-ordinary-review",
        inconclusive: "inconclusive",
      }[statistical];
  return {
    schema: "independent-cli-contrast-review/v1",
    historical_validation: prior,
    scheduled: slots,
    admitted: nonces.size,
    schedule_sha256: scheduleDigest,
    admitted_id_and_raw_digest_sha256: rawManifest.digest("hex"),
    tallies,
    heldAdmitted,
    hard,
    hostIssues,
    admissionWarnings,
    aa,
    contrasts,
    statistical_status: statistical,
    fresh_status: fresh,
  };
}
function compare(recalc, published) {
  const near = (a, b) => {
    if (a === null || b === null) {
      assert.equal(a, b);
    } else {
      assert(
        Math.abs(a - b) < 1e-8 * Math.max(1, Math.abs(b)),
        `Independent numeric discrepancy: ${a} vs ${b}`,
      );
    }
  };
  const numbers = (a, b) => {
    if (!a || !b) {
      assert.equal(a, b);
    } else {
      for (const [i, x] of a.entries()) {
        near(x, b[i]);
      }
    }
  };
  for (const v of published.contrasts) {
    const calc = recalc.contrasts[`${v.reference}/${v.metric}`];
    near(calc.estimate, v.geometric_mean_ratio);
    numbers(calc.ratio_interval, v.ratio_interval);
    near(calc.df, v.log_interval?.df ?? null);
    assert.deepEqual(calc.decision, v.decision);
    assert.equal(calc.total, v.n);
    if (!calc.zero_pairs) {
      assert.deepEqual(
        calc.counts,
        v.by_host.map((h) => h.n),
      );
    }
  }
  for (const v of published.same_build_controls) {
    const c = recalc.aa[v.metric];
    assert.equal(c.total, v.n);
    assert.deepEqual(c.counts, v.counts);
    assert.equal(c.signal, v.pseudo_role_signal);
    assert.equal(c.zero_pairs, v.zero_units.length);
    numbers(c.ratio_interval, v.log_interval?.interval.map(Math.exp) ?? null);
  }
  const failed = Object.values(recalc.hard).flat().sort();
  assert.deepEqual(failed, published.hard_gate_failures.map((f) => f.arm).sort());
  if (!recalc.historical_validation) {
    assert.equal(recalc.statistical_status, published.fresh_qualification.statistical_status);
    assert.equal(recalc.fresh_status, published.fresh_qualification.status);
    assert.equal(
      recalc.heldAdmitted,
      published.fresh_qualification.candidate_hard_gate.admitted_captures,
    );
  }
}

export { calculate, critical, decision };

function main() {
  const args = process.argv.slice(2),
    prior = args[0] === "--prior";
  if (prior) {
    args.shift();
  }
  let reportPath = null;
  if (args[0] === "--compare") {
    args.shift();
    reportPath = args.shift();
  }
  const result = replay(args, prior);
  if (reportPath) {
    compare(result, parse(reportPath));
    result.agrees_with_frozen_output = true;
  }
  console.log(JSON.stringify(result, null, 2));
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
