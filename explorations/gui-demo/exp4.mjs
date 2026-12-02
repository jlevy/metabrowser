// Experiment 4: the native backend filmed by ScreenCaptureKit, the host's own window with no
// grant (backends/macos/camera-window.mjs). native-pairs.mjs has the procedure and what it
// measures; results/exp5.json is the snapshot camera's result to compare with.
//
//   node explorations/gui-demo/exp4.mjs [--pairs 3]
import { runNativePairs } from "./native-pairs.mjs";

await runNativePairs({ experiment: "exp4", camera: "window" });
