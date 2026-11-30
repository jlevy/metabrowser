// Experiment 5: the native backend filmed by `WKWebView.takeSnapshot` (backends/macos/
// camera-snapshot.mjs). native-pairs.mjs has the procedure and what it measures.
//
//   node explorations/gui-demo/exp5.mjs [--pairs 3]
import { runNativePairs } from "./native-pairs.mjs";

await runNativePairs({ experiment: "exp5", camera: "snapshot" });
