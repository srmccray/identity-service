import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

// Synthesized-template behavior (Lambda, edge routing, throttles, IAM, alarms,
// staging isolation, cdk-nag) is asserted in tests/cdk-template.test.ts. This
// file checks the repository wiring that a template cannot show.
const infraRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(infraRoot, rel), "utf8");
const cdkConfig = JSON.parse(read("cdk.json"));
const pkg = JSON.parse(read("package.json"));
const binSource = read("bin/infra.ts");

test("cdk.json writes synth output to dot-prefixed .cdk.out", () => {
  assert.equal(cdkConfig.output, ".cdk.out");
  assert.ok(read(".gitignore").includes(".cdk.out/"));
});

test("platform-cdk is pinned by exact git+https 40-char SHA under ignore-scripts", () => {
  assert.match(
    pkg.dependencies["@srmccray/platform-cdk"],
    /^git\+https:\/\/github\.com\/srmccray\/platform-cdk\.git#[0-9a-f]{40}$/
  );
  assert.ok(read(".npmrc").includes("ignore-scripts=true"));
});

test("infra/lib keeps only the stack composition built from platform-cdk", () => {
  assert.deepEqual(fs.readdirSync(path.join(infraRoot, "lib")).sort(), ["identity-service-stack.ts"]);
  assert.ok(read("lib/identity-service-stack.ts").includes('from "@srmccray/platform-cdk"'));
});

test("app entry targets auth.stephenmccray.com in us-east-1 with CI-provided domain context", () => {
  assert.ok(binSource.includes("auth.stephenmccray.com"));
  assert.ok(binSource.includes("us-east-1"));
  assert.ok(binSource.includes("ACM_CERTIFICATE_ARN"));
  assert.ok(binSource.includes("HOSTED_ZONE_ID"));
});
