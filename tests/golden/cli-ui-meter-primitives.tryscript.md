---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Shared MenuMeters Speedometer Primitives

`static/meter-primitives.js` (`window.MetabrowserMeterPrimitives`) lives on the
on-demand tier (loaded directly before `static/health-status.js` in `shell-tools` and as
the named `"meter-primitives"` bundle for plugin speedometers such as
`builtin_plugins/agents/usage-meter.js`), adding zero bytes to eager startup scripts.

Both meters share one monotonic conveyor clock with drift smoothing, reduced-motion
clamping, visibility pause, 0%-CPU idle rAF auto-stop, duration formatting,
pixel-snapped horizontal glide math, WAAPI slot slide helper, and directional
`data-zero` / `data-direction` state painting.

`tests/test_meter_primitives.py` holds this transcript and the server bundle ordering to
their invariants.

## Pure Primitives and Conveyor Clock Session

```console
$ node tests/dom/meter-primitives-session.js
{
  "prefersReducedMotion": {
    "reducedTrue": true,
    "reducedFalse": false,
    "reducedMissing": false,
    "reducedThrows": false
  },
  "durations": {
    "0": "0s",
    "5": "5s",
    "60": "60s",
    "90": "90s",
    "120": "2m",
    "240": "4m"
  },
  "directionalRates": {
    "up": {
      "text": "↑ 420",
      "dataset": {
        "zero": "false",
        "direction": "up"
      }
    },
    "downZero": {
      "text": "↓ 0",
      "dataset": {
        "zero": "true",
        "direction": "down"
      }
    },
    "neutral": {
      "text": "—",
      "dataset": {
        "zero": "true"
      }
    }
  },
  "snapping": {
    "integerPx": 8,
    "integerTransform": "translate3d(-8.000px, 0, 0)",
    "dpr2Px": 1,
    "dpr2Transform": "translate3d(-1.000px, 0, 0)",
    "zeroTransform": "translate3d(0px, 0, 0)"
  },
  "slideCalls": 1,
  "conveyorClock": {
    "runningUnanchored": false,
    "initialAnchor": {
      "headSlot": 200,
      "bucketChanged": false
    },
    "t0": {
      "slot": 200,
      "phase": 0.2,
      "running": true
    },
    "tMid": {
      "slot": 200,
      "phase": 0.5,
      "runningAfterRaf": true
    },
    "nonFiniteGuarded": {
      "nanSlot": 200,
      "nanPhase": 0.5,
      "infSlot": 200,
      "infPhase": 0.5
    },
    "tJitter": {
      "slot": 200,
      "phase": 0.5
    },
    "tSnap": {
      "slot": 205,
      "phase": 0.1
    },
    "bucketSwitch": {
      "directBucketChanged": true,
      "runningAfterDirectBucket": false,
      "anchorBucketChanged": false,
      "slot": 102,
      "bucketMs": 10000,
      "phase": 0.25
    },
    "reducedMotion": {
      "phase": 0,
      "running": false
    },
    "hideCancelledRaf": true,
    "runningHidden": false,
    "runningResumed": true,
    "idle": {
      "active": false,
      "phase": 0,
      "running": false
    },
    "disposeCancelledOnce": true,
    "runningDisposed": false,
    "postDisposeSlot": 102,
    "hiddenAtConstructRecovered": true,
    "emittedCount": 11
  }
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
