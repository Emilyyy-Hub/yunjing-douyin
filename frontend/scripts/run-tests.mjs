import { readdirSync, rmSync } from "node:fs";
import { mkdtemp } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, join, resolve, sep } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { build } from "esbuild";

const frontendRoot = resolve(fileURLToPath(new URL("..", import.meta.url)));
const testsRoot = join(frontendRoot, "tests");
const temporaryRoot = await mkdtemp(join(tmpdir(), "yunjing-frontend-tests-"));
const safeTemporaryPrefix = `${resolve(tmpdir())}${sep}`;

if (!resolve(temporaryRoot).startsWith(safeTemporaryPrefix)) {
  throw new Error("Frontend test output escaped the operating-system temporary directory.");
}

const testFiles = readdirSync(testsRoot)
  .filter((name) => /\.test\.(ts|tsx)$/.test(name))
  .sort();

if (testFiles.length === 0) {
  throw new Error("No frontend test files were found.");
}

try {
  for (const testFile of testFiles) {
    const outputFile = join(temporaryRoot, `${basename(testFile).replace(/\.(ts|tsx)$/, "")}.cjs`);
    await build({
      entryPoints: [join(testsRoot, testFile)],
      outfile: outputFile,
      bundle: true,
      platform: "node",
      format: "cjs",
      define: { "import.meta.env": "{}" },
      logLevel: "warning",
    });

    const result = spawnSync(process.execPath, [outputFile], {
      cwd: frontendRoot,
      encoding: "utf8",
      stdio: "inherit",
    });
    if (result.error) throw result.error;
    if (result.status !== 0) process.exitCode = result.status ?? 1;
    if (process.exitCode) break;
  }
} finally {
  rmSync(temporaryRoot, { recursive: true, force: true });
}

if (process.exitCode) process.exit(process.exitCode);
console.log(`Frontend tests passed: ${testFiles.length} files.`);
