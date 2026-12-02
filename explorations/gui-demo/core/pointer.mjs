// Pointer movement for a person at a mouse or trackpad, seeded so a take reproduces: the
// sibling of the typing model (typing.mjs, borrowed from cli-animate), and new here.
//
// A move from one point to a target has three parts, each a pure function of the seed:
//
// - How long it takes grows with how far and how small: Fitts's law,
//     seconds = fittsA + fittsB × log2(distance / width + 1),
//   times a mean-preserving log-normal factor, so two equal moves do not take equal time.
// - Where it goes is a slightly bowed curve, not a ruler line: a cubic Bézier whose two
//   inner control points sit a third and two thirds along the straight path, pushed to one
//   side by a seeded fraction of the distance, more at one end than the other.
// - How it is paced is slow, fast, slow: the minimum-jerk profile 10u³ − 15u⁴ + 6u⁵ that
//   reaching movements follow, skewed so the fastest part comes before the middle and the
//   approach to the target is the longer part.
//
// Samples are placed at fixed fractions of the move, one per `rateHz`, and rounded to
// whole CSS pixels, so a seed gives the same points on every take; only when each point
// arrives depends on the machine.
//
// None of these values is measured here. They are chosen by eye for a demo: the Fitts
// slope is inside the 0.1 to 0.2 s per bit that studies of the mouse report, and the rest
// only has to look like a hand. Replace them with fitted values if a video ever claims
// that its pointer is one.
import { Rng } from "./typing.mjs";

export { Rng };

/**
 * @typedef {{
 *   fittsA: number,
 *   fittsB: number,
 *   sigma: number,
 *   minS: number,
 *   maxS: number,
 *   bowSigma: number,
 *   bowCap: number,
 *   bowLean: number,
 *   skew: number,
 *   rateHz: number,
 * }} PointerProfile
 * @typedef {{x: number, y: number}} Point
 * @typedef {{dt: number, x: number, y: number}} PointerSample `dt` is seconds from the
 *   start of the move.
 * @typedef {{duration: number, samples: PointerSample[], distance: number, bits: number}} PointerMove
 */

/** @type {Readonly<PointerProfile>} */
export const DEFAULT_POINTER = {
  // Seconds a move takes before distance counts: the start of a reach.
  fittsA: 0.12,
  // Seconds per bit of difficulty. A 600 px move to a 24 px row is 4.7 bits: 0.73 s.
  fittsB: 0.13,
  // Log-normal spread of a move's duration around the law.
  sigma: 0.12,
  // No move is shorter than three frames at 60 Hz or longer than this, whatever the law says.
  minS: 0.05,
  maxS: 1.4,
  // The bow to one side, as a fraction of the distance: normal, and capped.
  bowSigma: 0.06,
  bowCap: 0.14,
  // How much more one control point bows than the other, at most, either way.
  bowLean: 0.5,
  // Below 1, progress runs ahead of a symmetric profile: 0.85 puts peak speed at about 45%
  // of the time.
  skew: 0.85,
  // One sample per frame of a 60 Hz display, which is how often a browser delivers moves.
  rateHz: 60,
};

/**
 * Fitts's index of difficulty, in bits, for a move of `distance` to a target `width` wide
 * along the smaller of its sides.
 * @param {number} distance @param {number} width
 */
export const difficultyBits = (distance, width) => Math.log2(distance / Math.max(width, 1) + 1);

/**
 * How far along its path the pointer is at fraction `u` of the move's time.
 * @param {number} u @param {PointerProfile} [p]
 */
export function progress(u, p = DEFAULT_POINTER) {
  const v = Math.min(Math.max(u, 0), 1) ** p.skew;
  return v * v * v * (10 - 15 * v + 6 * v * v);
}

/**
 * Mean of exp(N(mu, sigma)) is 1 when mu = -sigma^2 / 2, as in the typing model.
 * @param {number} z @param {number} sigma
 */
const lognormal = (z, sigma) => Math.exp(sigma * z - (sigma * sigma) / 2);

/**
 * One move from `from` to `to`, a target `width` CSS pixels across. Every move consumes
 * the same five random draws, whatever its length, so a seed reproduces a take.
 * @param {Point} from @param {Point} to @param {number} width @param {Rng} rng
 * @param {PointerProfile} [p]
 * @returns {PointerMove}
 */
export function pointerMove(from, to, width, rng, p = DEFAULT_POINTER) {
  const durationNoise = lognormal(rng.gauss(), p.sigma);
  const bowDraw = rng.gauss();
  const leanDraw = rng.random();

  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const distance = Math.hypot(dx, dy);
  const bits = difficultyBits(distance, width);
  const duration = Math.min(Math.max((p.fittsA + p.fittsB * bits) * durationNoise, p.minS), p.maxS);
  const end = { dt: duration, x: Math.round(to.x), y: Math.round(to.y) };
  if (distance < 1) {
    return { duration, samples: [end], distance, bits };
  }
  // The unit normal to the straight path, and the two control points pushed along it.
  const nx = -dy / distance;
  const ny = dx / distance;
  const bow = Math.min(Math.max(bowDraw * p.bowSigma, -p.bowCap), p.bowCap) * distance;
  const lean = (leanDraw * 2 - 1) * p.bowLean;
  const c1 = {
    x: from.x + dx / 3 + nx * bow * (1 + lean),
    y: from.y + dy / 3 + ny * bow * (1 + lean),
  };
  const c2 = {
    x: from.x + (2 * dx) / 3 + nx * bow * (1 - lean),
    y: from.y + (2 * dy) / 3 + ny * bow * (1 - lean),
  };
  const steps = Math.max(1, Math.round(duration * p.rateHz));
  /** @type {PointerSample[]} */
  const samples = [];
  for (let k = 1; k < steps; k++) {
    const s = progress(k / steps, p);
    const r = 1 - s;
    const x = Math.round(
      r * r * r * from.x + 3 * r * r * s * c1.x + 3 * r * s * s * c2.x + s * s * s * to.x,
    );
    const y = Math.round(
      r * r * r * from.y + 3 * r * r * s * c1.y + 3 * r * s * s * c2.y + s * s * s * to.y,
    );
    const last = samples.at(-1);
    // A sample on the pixel the pointer is already on is no move.
    if (last === undefined || last.x !== x || last.y !== y) {
      samples.push({ dt: (k / steps) * duration, x, y });
    }
  }
  samples.push(end);
  return { duration, samples, distance, bits };
}
