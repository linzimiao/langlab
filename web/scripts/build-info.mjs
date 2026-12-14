import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const dist = join(root, "dist");

function walk(dir) {
  const files = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) files.push(...walk(path));
    else files.push(path);
  }
  return files;
}

function gitCommit() {
  if (process.env.GITHUB_SHA) return process.env.GITHUB_SHA;
  try {
    return execFileSync("git", ["rev-parse", "HEAD"], {
      cwd: root,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
  } catch {
    return "unknown";
  }
}

function npmVersion() {
  const agent = process.env.npm_config_user_agent ?? "";
  return agent.match(/npm\/([^\s]+)/)?.[1] ?? "unknown";
}

const entries = walk(dist)
  .map((path) => ({
    path,
    name: relative(dist, path).split(sep).join("/"),
    size: statSync(path).size,
  }))
  .filter((entry) => entry.name !== "BUILD_INFO" && entry.name !== "SHA256SUMS")
  .sort((a, b) => a.name.localeCompare(b.name));

const sums = entries.map((entry) => {
  const hash = createHash("sha256").update(readFileSync(entry.path)).digest("hex");
  return `${hash}  ${entry.name}`;
});

writeFileSync(
  join(dist, "BUILD_INFO"),
  [
    `commit=${gitCommit()}`,
    `builtAt=${new Date().toISOString()}`,
    `node=${process.version}`,
    `npm=${npmVersion()}`,
    `files=${entries.length}`,
    "",
  ].join("\n"),
);
writeFileSync(join(dist, "SHA256SUMS"), `${sums.join("\n")}\n`);
console.log(`build-info: ${entries.length} files hashed -> dist/SHA256SUMS`);
