import fs from "node:fs";
import os from "node:os";
import { setTimeout as delay } from "node:timers/promises";
let quiet = 0;
const maximum = os.cpus().length;
for (let sample = 0; sample < 97; ++sample) {
  const load = os.loadavg();
  fs.appendFileSync(
    process.argv[2],
    JSON.stringify({ at: new Date().toISOString(), load, maximum }) + "\n",
  );
  quiet = load[0] <= maximum ? quiet + 1 : 0;
  if (quiet >= 7) process.exit(0);
  if (sample < 96) await delay(10_000);
}
throw Error("Hosted load never stayed within one runnable job per logical CPU for 60 seconds");
