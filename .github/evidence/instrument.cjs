"use strict";

// Prepare an isolated driver copy. Refuse any source change until reviewed anew.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const BASE_SHA256 = "b3dd9fea5ba841387595c1b793c0b7d3b917287dfc16e930c526ddea2a5bf43d";
const ANCHOR = "  } finally {\n    session?.close();\n";
const INSERT = `    try {
      await require("./post-profile-timing.cjs").retain(session, options);
    } catch (error) {
      // Diagnostic export must not replace the capture's return value or error.
      process.stderr.write(\`Post-profile timing evidence failed: \${String(error)}\\n\`);
    }
`;

function instrument(source) {
  const digest = crypto.createHash("sha256").update(source).digest("hex");
  if (digest !== BASE_SHA256) throw new Error(`Unreviewed capture driver: ${digest}`);
  if (source.split(ANCHOR).length !== 2) throw new Error("Expected one capture finalizer");
  return source.replace(ANCHOR, `  } finally {\n${INSERT}    session?.close();\n`);
}

if (require.main === module) {
  const [sourcePath, outputDirectory, ...extra] = process.argv.slice(2);
  if (!sourcePath || !outputDirectory || extra.length) throw new Error("Usage: node instrument.cjs SOURCE OUTPUT_DIRECTORY");
  const amended = instrument(fs.readFileSync(sourcePath, "utf8"));
  fs.mkdirSync(outputDirectory, { recursive: true });
  fs.writeFileSync(path.join(outputDirectory, "capture-browser.js"), amended, { flag: "wx" });
  fs.copyFileSync(path.join(__dirname, "post-profile-timing.cjs"), path.join(outputDirectory, "post-profile-timing.cjs"), fs.constants.COPYFILE_EXCL);
}

module.exports = { ANCHOR, BASE_SHA256, INSERT, instrument };
