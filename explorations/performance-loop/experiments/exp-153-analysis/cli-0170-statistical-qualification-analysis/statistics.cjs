"use strict";
const assert = require("node:assert/strict");
function mean(xs) {
  assert(xs.length);
  return xs.reduce((a, b) => a + b, 0) / xs.length;
}
function variance(xs) {
  assert(xs.length > 1);
  const m = mean(xs);
  return xs.reduce((s, x) => s + (x - m) ** 2, 0) / (xs.length - 1);
}
function logGamma(z) {
  const coefficients = [
    676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059,
    12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7,
  ];
  if (z < 0.5) {
    return Math.log(Math.PI) - Math.log(Math.sin(Math.PI * z)) - logGamma(1 - z);
  }
  z -= 1;
  let x = 0.99999999999980993;
  coefficients.forEach((c, i) => {
    x += c / (z + i + 1);
  });
  const t = z + 7.5;
  return 0.5 * Math.log(2 * Math.PI) + (z + 0.5) * Math.log(t) - t + Math.log(x);
}
function betaFraction(a, b, x) {
  const tiny = 1e-300;
  let c = 1,
    d = 1 - ((a + b) * x) / (a + 1);
  if (Math.abs(d) < tiny) {
    d = tiny;
  }
  d = 1 / d;
  let h = d;
  for (let m = 1; m <= 10000; m++) {
    const m2 = 2 * m;
    let aa = (m * (b - m) * x) / ((a + m2 - 1) * (a + m2));
    d = 1 + aa * d;
    if (Math.abs(d) < tiny) {
      d = tiny;
    }
    c = 1 + aa / c;
    if (Math.abs(c) < tiny) {
      c = tiny;
    }
    d = 1 / d;
    h *= d * c;
    aa = (-(a + m) * (a + b + m) * x) / ((a + m2) * (a + m2 + 1));
    d = 1 + aa * d;
    if (Math.abs(d) < tiny) {
      d = tiny;
    }
    c = 1 + aa / c;
    if (Math.abs(c) < tiny) {
      c = tiny;
    }
    d = 1 / d;
    const delta = d * c;
    h *= delta;
    if (Math.abs(delta - 1) < 3e-14) {
      return h;
    }
  }
  throw new Error("Incomplete beta did not converge");
}
function betaCdf(x, a, b) {
  if (x <= 0) {
    return 0;
  }
  if (x >= 1) {
    return 1;
  }
  const front = Math.exp(
    logGamma(a + b) - logGamma(a) - logGamma(b) + a * Math.log(x) + b * Math.log1p(-x),
  );
  return x < (a + 1) / (a + b + 2)
    ? (front * betaFraction(a, b, x)) / a
    : 1 - (front * betaFraction(b, a, 1 - x)) / b;
}
function tCdf(t, df) {
  assert(df > 0 && Number.isFinite(df));
  const tail = betaCdf(df / (df + t * t), df / 2, 0.5) / 2;
  return t >= 0 ? 1 - tail : tail;
}
function tQuantile(p, df) {
  assert(p > 0 && p < 1);
  if (p < 0.5) {
    return -tQuantile(1 - p, df);
  }
  if (p === 0.5) {
    return 0;
  }
  let lo = 0,
    hi = 1;
  while (tCdf(hi, df) < p) {
    hi *= 2;
    assert(hi < 1e12);
  }
  for (let i = 0; i < 90; i++) {
    const mid = (lo + hi) / 2;
    if (tCdf(mid, df) < p) {
      lo = mid;
    } else {
      hi = mid;
    }
  }
  return (lo + hi) / 2;
}
function normalCdf(x) {
  // Abramowitz-Stegun approximation, absolute error below 7.5e-8.
  const sign = x < 0 ? -1 : 1,
    z = Math.abs(x),
    t = 1 / (1 + 0.2316419 * z);
  const tail =
    (Math.exp((-z * z) / 2) / Math.sqrt(2 * Math.PI)) *
    t *
    (0.31938153 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))));
  return sign > 0 ? 1 - tail : tail;
}
function stratifiedInterval(groups, confidence) {
  assert(groups.length > 0 && groups.every((xs) => xs.length > 1 && xs.every(Number.isFinite)));
  const h = groups.length;
  const summaries = groups.map((xs) => ({
    n: xs.length,
    mean: mean(xs),
    variance: variance(xs),
  }));
  const estimate = mean(summaries.map((x) => x.mean));
  const components = summaries.map((x) => x.variance / x.n / (h * h));
  const v = components.reduce((a, b) => a + b, 0);
  if (v === 0) {
    return {
      estimate,
      se: 0,
      df: null,
      confidence,
      interval: [estimate, estimate],
      degenerate: true,
      strata: summaries,
    };
  }
  const df = (v * v) / components.reduce((s, c, i) => s + (c * c) / (summaries[i].n - 1), 0);
  const se = Math.sqrt(v),
    critical = tQuantile((1 + confidence) / 2, df);
  return {
    estimate,
    se,
    df,
    confidence,
    critical,
    interval: [estimate - critical * se, estimate + critical * se],
    degenerate: false,
    strata: summaries,
  };
}
function classify(interval, ratio = 1.3) {
  const [lo, hi] = interval,
    margin = Math.log(ratio);
  return {
    direction: lo > 0 ? "slower" : hi < 0 ? "faster" : "inconclusive",
    practically_slower: lo > margin,
    practically_faster: hi < -margin,
    within_margin: lo > -margin && hi < margin,
    excludes_material_slowdown: hi < margin,
  };
}
module.exports = {
  mean,
  variance,
  logGamma,
  tCdf,
  tQuantile,
  normalCdf,
  stratifiedInterval,
  classify,
};
