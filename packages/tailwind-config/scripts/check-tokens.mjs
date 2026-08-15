#!/usr/bin/env node
/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/**
 * Fails the build on a design-system utility that names a token nobody defined.
 *
 * Tailwind emits nothing for a class it does not recognise, and does not warn. A misnamed
 * token is therefore invisible at build time and shows up as an element with no background,
 * or a heading at the wrong size, which reads as a styling opinion rather than a defect. It
 * has now happened four times in this repo:
 *
 *   `bg-success-solid`, `bg-warning-solid`, `bg-neutral-solid`, `bg-surface-3`
 *     -- the project progress bar rendered fully transparent at 32% complete
 *   `bg-accent-strong`, `text-accent-strong`
 *     -- the team calendar's selected day chip, its core-hours bars and its primary buttons
 *        rendered with no background, so their near-white text vanished on a white card
 *   `bg-surface-3`  -- the same chips' hover state was a no-op
 *   `text-15`       -- four section headings silently fell back to the inherited size
 *
 * Each was fixed where it was found and none left anything behind to catch the next one.
 * This is that.
 *
 * Scope is deliberately narrow: only the families this design system owns. Tailwind's own
 * palette (`bg-red-500`), its keywords (`bg-transparent`), arbitrary values (`bg-[#fff]`)
 * and opacity modifiers (`bg-accent-primary/20`) are all left alone, because a checker that
 * cries wolf on valid CSS gets switched off and then catches nothing at all.
 */

import { readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../../..");
const VARIABLES = join(REPO_ROOT, "packages/tailwind-config/variables.css");

/** Roots to scan. Anything rendering JSX against this design system belongs here. */
const SCAN_ROOTS = ["apps/web", "apps/admin", "apps/space", "packages/ui", "packages/propel"];
const SCAN_EXTENSIONS = [".tsx", ".ts", ".jsx", ".js"];
const SKIP_DIRECTORIES = new Set(["node_modules", "dist", ".next", ".turbo", "build", "coverage", ".react-router"]);

/**
 * Utility prefix -> the CSS variable namespace Tailwind resolves it against.
 *
 * `text-` is two namespaces at once: `text-primary` is a colour and `text-13` is a size, so
 * a name is accepted if either resolves. That ambiguity is Tailwind's, not ours.
 */
const NAMESPACES = [
  { prefix: "bg-", variables: ["--background-color-"] },
  { prefix: "text-", variables: ["--text-color-", "--text-"] },
  { prefix: "border-", variables: ["--border-color-"] },
  { prefix: "ring-", variables: ["--ring-color-"] },
  { prefix: "outline-", variables: ["--outline-color-"] },
  { prefix: "fill-", variables: ["--fill-"] },
  { prefix: "stroke-", variables: ["--stroke-"] },
];

/**
 * Token families this design system owns.
 *
 * A utility is only checked when its name starts with one of these, which is what keeps
 * `bg-red-500` and `text-white` out of scope. Add a family here when the stylesheet grows
 * one; a family that is present in CSS but missing here is simply unchecked, never a false
 * failure.
 */
const OWNED_FAMILIES = [
  "surface-",
  "layer-",
  "canvas",
  "accent-",
  "success-",
  "warning-",
  "danger-",
  "info-",
  "on-color",
  "primary",
  "secondary",
  "tertiary",
  "placeholder",
  "disabled",
  "subtle",
  "strong",
  "icon-",
];

/**
 * Numeric type steps (`text-13`), which are their own family and easy to invent.
 *
 * Only ever checked behind `text-`. A number after any other prefix is a Tailwind width or
 * radius (`border-0`, `ring-2`, `outline-1`), which has nothing to do with this palette --
 * treating those as tokens was the checker's own first false positive, 60-odd of them.
 */
const NUMERIC_STEP = /^\d+$/;

/** A line that only mentions a class name in prose. Comments explaining a past defect name
 *  the very tokens this checks for, so scanning them reports the documentation as the bug. */
const isComment = (line) => /^\s*(\/\/|\/\*|\*)/.test(line);

const readDefinedTokens = () => {
  const css = readFileSync(VARIABLES, "utf8");
  const defined = new Set();
  for (const [, name] of css.matchAll(/^\s*(--[a-z0-9-]+)\s*:/gim)) defined.add(name);
  return defined;
};

const walk = (directory, files = []) => {
  for (const entry of readdirSync(directory)) {
    if (SKIP_DIRECTORIES.has(entry)) continue;
    const path = join(directory, entry);
    if (statSync(path).isDirectory()) walk(path, files);
    else if (SCAN_EXTENSIONS.some((extension) => path.endsWith(extension))) files.push(path);
  }
  return files;
};

/**
 * Whether `name` is a token this design system is supposed to own.
 *
 * Anything else -- Tailwind's palette, its keywords, an arbitrary value -- is out of scope
 * and reported as valid, because this checker only claims to know about our own families.
 */
const isOwned = (name, prefix) =>
  (prefix === "text-" && NUMERIC_STEP.test(name)) ||
  (!NUMERIC_STEP.test(name) && OWNED_FAMILIES.some((family) => name === family || name.startsWith(family)));

const findings = [];
const defined = readDefinedTokens();

for (const root of SCAN_ROOTS) {
  const absolute = join(REPO_ROOT, root);
  let files;
  try {
    files = walk(absolute);
  } catch {
    continue; // A root that does not exist in this checkout is not a failure.
  }

  for (const file of files) {
    const source = readFileSync(file, "utf8");
    const lines = source.split("\n");

    lines.forEach((line, index) => {
      if (isComment(line)) return;

      // Variant prefixes (`hover:`, `md:`, `focus-visible:`) are skipped rather than
      // required: the token has to exist regardless of the state that applies it, and
      // `hover:bg-surface-3` is exactly the no-op a prefix-anchored pattern would miss.
      for (const match of line.matchAll(
        /(?:^|[\s"'`{])(?:[a-z][a-z0-9-]*:)*((?:bg|text|border|ring|outline|fill|stroke)-[a-z0-9][a-z0-9-]*)\b/g
      )) {
        const utility = match[1];
        const namespace = NAMESPACES.find((entry) => utility.startsWith(entry.prefix));
        if (!namespace) continue;

        const name = utility.slice(namespace.prefix.length);
        if (!isOwned(name, namespace.prefix)) continue;
        if (namespace.variables.some((variable) => defined.has(`${variable}${name}`))) continue;

        findings.push({
          file: relative(REPO_ROOT, file),
          line: index + 1,
          utility,
          tried: namespace.variables.map((variable) => `${variable}${name}`),
        });
      }
    });
  }
}

/**
 * Known violations that predate this check, keyed by file and utility rather than by line.
 *
 * A baseline rather than a clean sweep: the debt is in `packages/ui`, the error page and the
 * publish modal, none of which the change that added this check was touching, and fixing
 * them here would bury a bug fix inside an unrelated repaint. Line numbers are deliberately
 * excluded so that editing a file elsewhere does not spuriously fail.
 *
 * The point is the ratchet -- nothing *new* can land. Deleting entries from here is the
 * backlog; the file should only ever shrink.
 */
const BASELINE = join(dirname(fileURLToPath(import.meta.url)), "check-tokens.baseline.json");
const key = (finding) => `${finding.file} ${finding.utility}`;

if (process.argv.includes("--update-baseline")) {
  const entries = [...new Set(findings.map(key))].toSorted();
  writeFileSync(BASELINE, `${JSON.stringify(entries, null, 2)}\n`);
  console.log(`check-tokens: baseline written with ${entries.length} known violation(s).`);
  process.exit(0);
}

let baseline = new Set();
try {
  baseline = new Set(JSON.parse(readFileSync(BASELINE, "utf8")));
} catch {
  // No baseline yet: every finding is new, which is the correct reading for a fresh repo.
}

const fresh = findings.filter((finding) => !baseline.has(key(finding)));
const known = findings.length - fresh.length;

if (fresh.length === 0) {
  console.log(
    `check-tokens: every design-system utility resolves to a defined token` +
      `${known ? ` (${known} known violation(s) held in the baseline)` : ""}.`
  );
  process.exit(0);
}

console.error(`check-tokens: ${fresh.length} utility(ies) name a token that does not exist.\n`);
for (const finding of fresh) {
  console.error(`  ${finding.file}:${finding.line}  ${finding.utility}`);
  console.error(`    no ${finding.tried.join(" and no ")} in packages/tailwind-config/variables.css`);
}
console.error(
  "\nTailwind emits nothing for these, so the element renders unstyled rather than failing." +
    "\nEither use a defined token or add the variable to variables.css."
);
process.exit(1);
