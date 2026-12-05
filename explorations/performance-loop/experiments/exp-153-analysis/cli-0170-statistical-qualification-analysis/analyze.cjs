"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const {
  validateFrozenIdentities,
  loadFrozenIdentities,
  identityDigest,
} = require("./identities.cjs");
const config = require("./config.cjs");
const schedule = require("./schedule.cjs");
const stats = require("./statistics.cjs");
function analyzeCampaigns(campaigns, frozenIdentities = loadFrozenIdentities()) {
  validateFrozenIdentities(frozenIdentities);
  const expectedIdentities = frozenIdentities.roles;
  const admittedRecords = [];
  const plan = schedule.makeSchedule();
  assert.equal(
    campaigns.length,
    config.shards,
    "Supply all eight shards, including explicit stopped shards",
  );
  const byId = new Map(campaigns.map((x) => [x.shard_id, x]));
  assert.equal(byId.size, config.shards, "Duplicate shard");
  const nonces = new Set(),
    hosts = new Set(),
    identities = [],
    hostIdentities = [];
  const refusals = [],
    controls = [],
    comparisons = [],
    integrity = [],
    hardGateFailures = [],
    populationDiagnostics = [],
    hostIdentityRefusals = [];
  const roleTotals = Object.fromEntries(
    config.roles.map((role) => [role, { scheduled: 0, admitted: 0, refused: 0, not_run: 0 }]),
  );
  for (const shard of plan.shards) {
    const campaign = byId.get(shard.id);
    assert(campaign, `Missing ${shard.id}`);
    assert.equal(campaign.schema, "cli-0170-statistical-qualification-campaign/v1");
    assert.equal(campaign.experiment_id, config.experimentId);
    assert.equal(campaign.identities_sha256, identityDigest(frozenIdentities));
    assert.equal(campaign.schedule_sha256, schedule.digest());
    assert(campaign.host_identity?.runner_id, "Missing unique host allocation identity");
    assert(!hosts.has(campaign.host_identity.runner_id), "Duplicate host allocation");
    hosts.add(campaign.host_identity.runner_id);
    hostIdentities.push(campaign.host_identity);
    assert.equal(typeof campaign.integrity_ok, "boolean");
    if (!campaign.integrity_ok) {
      integrity.push(shard.id);
    }
    assert.deepEqual(
      campaign.identities,
      expectedIdentities,
      "Exact commit/tree/wheel identity differs from the frozen plan",
    );
    identities.push(campaign.identities);
    assert.equal(campaign.units.length, shard.units.length);
    shard.units.forEach((unit, index) => {
      const observed = campaign.units[index];
      assert.equal(observed.id, unit.id);
      assert.equal(observed.kind, unit.kind);
      assert.deepEqual(observed.roles, unit.roles);
      assert.equal(observed.arms.length, unit.roles.length);
      const admitted = [];
      observed.arms.forEach((arm, slot) => {
        assert.equal(arm.slot, slot + 1, "Slots are one-based chronological positions");
        assert.equal(arm.role, unit.roles[slot]);
        assert.equal(arm.id, `${unit.id}-s${slot + 1}`);
        assert(["admitted", "refused", "not-run"].includes(arm.status));
        if (unit.kind === "triplet") {
          const tally = roleTotals[arm.role];
          tally.scheduled++;
          tally[arm.status === "not-run" ? "not_run" : arm.status]++;
        }
        if (arm.status !== "admitted") {
          assert(arm.refusal, "Every unavailable arm needs a retained reason");
          refusals.push({
            shard: shard.id,
            unit: unit.id,
            kind: unit.kind,
            arm: arm.id,
            role: arm.role,
            slot: arm.slot,
            status: arm.status,
            reason: arm.refusal,
            raw_path: arm.raw_path ?? null,
            capture_exit: arm.capture_exit,
            record_exit: arm.record_exit,
            record_stdout_path: arm.record_stdout_path ?? null,
            record_stderr_path: arm.record_stderr_path ?? null,
          });
          return;
        }
        assert.equal(arm.capture_exit, 0);
        assert.equal(typeof arm.hard_gate_failed, "boolean");
        assert.equal(
          arm.record_exit,
          arm.hard_gate_failed ? 1 : 0,
          "A valid stock row can exit one on a hard-budget miss; keep that measured outcome",
        );
        assert(
          /^[a-f0-9]{64}$/.test(arm.raw_sha256),
          "Admitted raw capture requires its retained byte digest",
        );
        assert.equal(typeof arm.record_output?.stdout, "string");
        assert.equal(typeof arm.record_output?.stderr, "string");
        if (arm.hard_gate_failed) {
          assert(
            (arm.record_output.stdout + arm.record_output.stderr).trim(),
            "Hard miss requires retained recorder output",
          );
          hardGateFailures.push({
            shard: shard.id,
            unit: unit.id,
            kind: unit.kind,
            arm: arm.id,
            role: arm.role,
            raw_path: arm.raw_path,
            raw_sha256: arm.raw_sha256,
            record_exit: arm.record_exit,
            record_output: arm.record_output,
            ledger_row: arm.ledger_row,
          });
        }
        assert(arm.nonce && !nonces.has(arm.nonce), "Missing or reused measurement nonce");
        nonces.add(arm.nonce);
        assert.equal(arm.raw?.measurement_run_id, arm.nonce);
        assert.equal(arm.ledger_row?.measurement_run_id, arm.nonce);
        assert.equal(arm.raw.measurement_valid, true);
        assert.equal(arm.ledger_row.measurement_valid, true);
        assert.equal(arm.ledger_row.commit, expectedIdentities[arm.role].commit);
        assert.equal(
          arm.ledger_row.experiment,
          config.experimentId,
          "Old experiment data cannot enter this fresh campaign",
        );
        assert(arm.raw.measurement_origin);
        assert.equal(arm.raw.measurement_origin, arm.ledger_row.measurement_origin);
        assert.equal(arm.ledger_row.artifact_sha256, campaign.identities[arm.role].wheel_sha256);
        for (const metric of config.metrics) {
          assert.equal(arm.raw[metric], arm.ledger_row[metric], "Raw/ledger metric mismatch");
          assert(
            Number.isFinite(arm.raw[metric]) && arm.raw[metric] >= 0,
            "Invalid admitted metric",
          );
        }
        admittedRecords.push({
          shard: shard.id,
          unit: unit.id,
          kind: unit.kind,
          arm: arm.id,
          slot: arm.slot,
          role: arm.role,
          nonce: arm.nonce,
          raw_path: arm.raw_path,
          raw_sha256: arm.raw_sha256,
          capture_exit: arm.capture_exit,
          record_exit: arm.record_exit,
          hard_gate_failed: arm.hard_gate_failed,
          record_output: arm.record_output,
          ledger_row: arm.ledger_row,
        });
        populationDiagnostics.push({
          shard: shard.id,
          unit: unit.id,
          kind: unit.kind,
          arm: arm.id,
          role: arm.role,
          slot: arm.slot,
          observer_groups: arm.raw.interactions ?? null,
          observer_samples_retained: arm.raw.interaction_samples_retained ?? null,
          trusted_inputs: arm.raw.interaction_inputs ?? null,
          controlled_input_count: arm.controlled_input_count ?? null,
          startup_window_ms: arm.raw.window_ms ?? null,
          input_span_ms: arm.raw.interaction_input_span_ms ?? null,
        });
        admitted.push({ ...arm, label: unit.aa_labels?.[slot] });
      });
      if (unit.kind === "triplet") {
        for (const reference of config.references) {
          const held = admitted.find((x) => x.role === "held"),
            ref = admitted.find((x) => x.role === reference);
          if (held && ref) {
            comparisons.push({
              shard: shard.id,
              unit: unit.id,
              reference,
              held_slot: held.slot,
              reference_slot: ref.slot,
              held_arm: held.id,
              reference_arm: ref.id,
              held: held.raw,
              reference_raw: ref.raw,
            });
          }
        }
      } else if (admitted.length === 2) {
        const x = admitted.find((a) => a.label === "x"),
          y = admitted.find((a) => a.label === "y");
        controls.push({
          shard: shard.id,
          unit: unit.id,
          x: x.raw,
          y: y.raw,
          first: admitted[0].raw,
          second: admitted[1].raw,
        });
      }
    });
  }
  identities.slice(1).forEach((x) => {
    assert.deepEqual(x, identities[0], "Product wheel identities differ across hosts");
  });
  const software = (host) => ({
    architecture: host.architecture,
    node: host.node,
    uv: host.uv,
    python: host.python,
    chrome: host.chrome,
    lock_sha256: host.lock_sha256,
    capture_sha256: host.capture_sha256,
    corpus: host.corpus,
  });
  let verifiedSoftware = null;
  for (let index = 0; index < hostIdentities.length; index++) {
    const host = hostIdentities[index],
      shard = plan.shards[index];
    const missing = [
      "architecture",
      "node",
      "uv",
      "python",
      "lock_sha256",
      "capture_sha256",
      "chrome",
      "corpus",
    ].filter((field) => !host[field]);
    if (missing.length) {
      assert.equal(
        byId.get(shard.id).integrity_ok,
        false,
        "A verified shard cannot omit verified identity",
      );
      hostIdentityRefusals.push({
        shard: shard.id,
        reason: "missing-host-identity",
        missing,
        detail: host.unavailable_reason ?? null,
      });
      continue;
    }
    assert(
      host.corpus.recipe_sha256 && host.corpus.visible_files > 0 && host.corpus.visible_dirs > 0,
    );
    assert(host.chrome.product && host.chrome.revision && host.chrome.jsVersion);
    if (verifiedSoftware === null) {
      verifiedSoftware = software(host);
    } else {
      assert.deepEqual(
        software(host),
        verifiedSoftware,
        "Software or corpus recipe/shape differs across hosts",
      );
    }
  }
  const rates = Object.fromEntries(
    Object.entries(roleTotals).map(([role, x]) => [role, (x.scheduled - x.admitted) / x.scheduled]),
  );
  const admissionWarnings = [];
  if (Math.max(...Object.values(rates)) > config.maxRoleRefusalRate) {
    admissionWarnings.push("role-unavailable-rate-over-15-percent");
  }
  if (
    Math.max(...Object.values(rates)) - Math.min(...Object.values(rates)) >
    config.maxRoleRefusalDifference
  ) {
    admissionWarnings.push("role-unavailable-rate-difference-over-10-percentage-points");
  }
  const results = [];
  for (const reference of config.references) {
    for (const metric of config.metrics) {
      const rows = comparisons.filter((x) => x.reference === reference);
      const zero = rows.some((x) => x.held[metric] === 0 || x.reference_raw[metric] === 0);
      const strata = plan.shards.map((s) => rows.filter((x) => x.shard === s.id));
      const eligible =
        !zero &&
        rows.length >= config.minPairs &&
        strata.every((x) => x.length >= config.minPairsPerShard);
      const values = strata.map((xs) =>
        xs.map((x) => Math.log(x.held[metric] / x.reference_raw[metric])),
      );
      const interval =
        !zero && values.every((x) => x.length >= 2)
          ? stats.stratifiedInterval(values, 1 - config.alpha / config.familySize)
          : null;
      const reasons = [...admissionWarnings];
      if (!eligible) {
        reasons.push(zero ? "admitted-zero-metric-not-loggable" : "insufficient-independent-units");
      }
      if (integrity.length) {
        reasons.push("shard-integrity-refusal");
      }
      if (hostIdentityRefusals.length) {
        reasons.push("missing-host-identity");
      }
      if (interval?.degenerate) {
        reasons.push("zero-variance-rounded-endpoint");
      }
      const interpretable = reasons.length === 0;
      results.push({
        reference,
        metric,
        n: rows.length,
        by_host: strata.map((xs, i) => ({
          shard: plan.shards[i].id,
          n: xs.length,
          held_first: xs.filter((x) => x.held_slot < x.reference_slot).length,
          log_mean: values[i].length && !zero ? stats.mean(values[i]) : null,
          log_sd: values[i].length > 1 && !zero ? Math.sqrt(stats.variance(values[i])) : null,
        })),
        log_interval: interval,
        geometric_mean_ratio: interval ? Math.exp(interval.estimate) : null,
        ratio_interval: interval ? interval.interval.map(Math.exp) : null,
        interpretable,
        refusal_reasons: reasons,
        decision: interpretable ? stats.classify(interval.interval, config.practicalRatio) : null,
        sensitivity:
          interval && !zero
            ? {
                by_order: [true, false].map((first) => {
                  const xs = rows
                    .filter((x) => x.held_slot < x.reference_slot === first)
                    .map((x) => Math.log(x.held[metric] / x.reference_raw[metric]));
                  return {
                    held_first: first,
                    n: xs.length,
                    log_mean: xs.length ? stats.mean(xs) : null,
                  };
                }),
                leave_one_host_out_log_means: values.map((_, i) =>
                  stats.mean(values.filter((__, j) => j !== i).map(stats.mean)),
                ),
              }
            : null,
      });
    }
  }
  const aa = config.metrics.map((metric) => {
    const zeroUnits = controls
      .filter((x) => x.x[metric] === 0 || x.y[metric] === 0)
      .map((x) => ({ shard: x.shard, unit: x.unit }));
    const usable = controls.filter((x) => x.x[metric] > 0 && x.y[metric] > 0);
    const groups = plan.shards.map((s) =>
      usable.filter((x) => x.shard === s.id).map((x) => Math.log(x.y[metric] / x.x[metric])),
    );
    const interval =
      !zeroUnits.length && groups.every((xs) => xs.length >= 2)
        ? stats.stratifiedInterval(groups, 0.975)
        : null;
    return {
      metric,
      n: controls.length,
      positive_n: usable.length,
      zero_units: zeroUnits,
      counts: groups.map((xs) => xs.length),
      log_interval: interval,
      chronological_log_ratios: usable.map((x) => Math.log(x.second[metric] / x.first[metric])),
      pseudo_role_signal: Boolean(
        interval && !interval.degenerate && (interval.interval[0] > 0 || interval.interval[1] < 0),
      ),
    };
  });
  const aaInsufficient = aa.some(
    (x) => x.n < config.minControls || x.counts.some((n) => n < config.minControlsPerShard),
  );
  const aaSignal = aa.some((x) => x.pseudo_role_signal);
  const aaZero = aa.some((x) => x.zero_units.length > 0);
  if (aaInsufficient || aaSignal || aaZero) {
    for (const r of results) {
      r.interpretable = false;
      r.decision = null;
      if (aaSignal) {
        r.refusal_reasons.push("same-build-pseudo-role-signal");
      }
      if (aaInsufficient) {
        r.refusal_reasons.push("insufficient-same-build-controls");
      }
      if (aaZero) {
        r.refusal_reasons.push("same-build-zero-metric");
      }
    }
  }
  const candidateFailures = hardGateFailures.filter((x) => x.role === "held");
  const candidateObserved = admittedRecords.filter((x) => x.role === "held").length;
  const statisticalStatus = results.some((x) => !x.interpretable)
    ? "withheld"
    : results.some((x) => x.decision.practically_slower)
      ? "meaningful-slowdown-detected"
      : results.every((x) => x.decision.within_margin)
        ? "all-four-within-margin"
        : "inconclusive";
  const freshStatus = candidateFailures.length
    ? "blocked-candidate-hard-gate"
    : statisticalStatus === "withheld"
      ? "withheld-insufficient-or-invalid-evidence"
      : statisticalStatus === "meaningful-slowdown-detected"
        ? "blocked-meaningful-slowdown"
        : statisticalStatus === "all-four-within-margin"
          ? "within-margin-pending-ordinary-review"
          : "inconclusive";
  return {
    schema: "cli-0170-statistical-qualification-analysis/v1",
    experiment_id: config.experimentId,
    identities_sha256: identityDigest(frozenIdentities),
    schedule_sha256: schedule.digest(),
    estimand:
      "equal-weight mean log ratio over these eight fixed host allocations, conditional on valid captures",
    source_identities: identities[0],
    host_identities: hostIdentities,
    confidence_family: {
      size: 4,
      simultaneous_nominal: 0.95,
      individual: 0.9875,
    },
    role_totals: roleTotals,
    unavailable_rates: rates,
    unavailable_arms: refusals,
    hard_gate_failures: hardGateFailures,
    population_diagnostics: populationDiagnostics,
    integrity_refused_shards: integrity,
    host_identity_refusals: hostIdentityRefusals,
    same_build_controls: aa,
    contrasts: results,
    fresh_qualification: {
      status: freshStatus,
      statistical_status: statisticalStatus,
      candidate_hard_gate: {
        status: candidateFailures.length
          ? "failed"
          : candidateObserved
            ? "passed-admitted-captures"
            : "not-observed",
        admitted_captures: candidateObserved,
        failures: candidateFailures,
      },
      reference_hard_failures: Object.fromEntries(
        config.references.map((role) => [role, hardGateFailures.filter((x) => x.role === role)]),
      ),
    },
    ordinary_release_review: {
      status: "pending",
      primary_reference: "published",
      diagnostic_reference: "earlier",
      admitted_records: admittedRecords,
      paired_primary_values: comparisons.map((x) => ({
        shard: x.shard,
        unit: x.unit,
        reference: x.reference,
        held_arm: x.held_arm,
        reference_arm: x.reference_arm,
        held_slot: x.held_slot,
        reference_slot: x.reference_slot,
        values: Object.fromEntries(
          config.metrics.map((metric) => [
            metric,
            {
              held: x.held[metric],
              reference: x.reference_raw[metric],
              ratio: x.reference_raw[metric] > 0 ? x.held[metric] / x.reference_raw[metric] : null,
            },
          ]),
        ),
      })),
      required: [
        "exact-final-candidate make verify and CI",
        "full stock browser budgets and ordinary paired-metric review",
        "installed-wheel backend comparison on the final candidate",
        "explicit disposition of historical exp-152 hold",
        "user final release review",
      ],
    },
    exp_152_release_hold: "unchanged",
    release_qualification: false,
    limitations: [
      "Complete-pair inference assumes technical missingness is ignorable conditional on host and scheduled position; published role/refusal counts do not prove that assumption.",
      "Individual inputs, frames, requests and the shared held arm are not independent replication.",
      "Intervals are approximate Student/Welch intervals for log means, conditional on these hosts; they do not describe all hardware or per-user p95.",
      "Secondary timings and native attribution remain descriptive; absence of significance is not equivalence.",
    ],
  };
}
function loadCampaign(file) {
  const campaign = JSON.parse(fs.readFileSync(file));
  for (const unit of campaign.units) {
    for (const arm of unit.arms) {
      if (arm.status === "admitted") {
        assert.equal(typeof arm.raw_path, "string");
        assert(!path.isAbsolute(arm.raw_path), "Raw path must be relative to its shard archive");
        const root = path.dirname(path.resolve(file)),
          target = path.resolve(root, arm.raw_path);
        assert(
          target.startsWith(root + path.sep),
          "Raw capture must stay inside its shard archive",
        );
        const realRoot = fs.realpathSync(root),
          realTarget = fs.realpathSync(target);
        assert(realTarget.startsWith(realRoot + path.sep), "Raw symlink escapes shard archive");
        const rawBytes = fs.readFileSync(realTarget);
        const rawDigest = crypto.createHash("sha256").update(rawBytes).digest("hex");
        if (arm.raw_sha256 !== undefined) {
          assert.equal(arm.raw_sha256, rawDigest, "Retained raw byte digest differs");
        }
        arm.raw_sha256 = rawDigest;
        arm.raw = JSON.parse(rawBytes);
        arm.record_output = Object.fromEntries(
          ["stdout", "stderr"].map((stream) => {
            const relative = arm[`record_${stream}_path`];
            assert.equal(
              typeof relative,
              "string",
              "Admitted arms require retained recorder output paths",
            );
            assert(!path.isAbsolute(relative), "Recorder output path must be relative");
            const resolved = fs.realpathSync(path.resolve(root, relative));
            assert(
              resolved.startsWith(realRoot + path.sep),
              "Recorder output escapes shard archive",
            );
            return [stream, fs.readFileSync(resolved, "utf8")];
          }),
        );
      }
    }
  }
  return campaign;
}
if (require.main === module) {
  assert.equal(
    process.argv.length,
    11,
    "Usage: node analyze.cjs FROZEN-IDENTITIES.json h01/campaign.json ... h08/campaign.json",
  );
  const frozenIdentities = loadFrozenIdentities(process.argv[2]);
  process.stdout.write(
    `${JSON.stringify(analyzeCampaigns(process.argv.slice(3).map(loadCampaign), frozenIdentities), null, 2)}\n`,
  );
}
module.exports = { analyzeCampaigns, loadCampaign };
