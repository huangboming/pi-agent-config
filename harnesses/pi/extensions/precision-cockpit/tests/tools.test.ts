import assert from "node:assert/strict";
import test from "node:test";

import {
	compactCommand,
	countDiffStats,
	extractBashExitCode,
	extractErrorPreviewLines,
	formatCompactDuration,
	formatCompactPath,
	formatCompactToolName,
	formatGenericToolResultMeta,
	formatGenericToolTarget,
	stripCodemodeScriptHeader,
	summarizeCodemodeCalls,
} from "../tool-format.ts";

test("formatCompactPath shortens relative, home, and skill paths", () => {
	const cwd = "/Users/dev/project";
	const home = "/Users/dev";

	assert.equal(formatCompactPath("/Users/dev/project/src/index.ts", cwd, home), "src/index.ts");
	assert.equal(formatCompactPath("./src/index.ts", cwd, home), "src/index.ts");
	assert.equal(formatCompactPath("/Users/dev/project", cwd, home), ".");
	assert.equal(formatCompactPath("/Users/dev/other/file.txt", cwd, home), "~/other/file.txt");
	assert.equal(formatCompactPath("/Users/dev/project/skills/commit/SKILL.md", cwd, home), "skill/commit");
	assert.equal(formatCompactPath("", cwd, home), "…");
	assert.equal(formatCompactToolName("mcp__vikunja__tasks_read"), "vikunja:tasks_read");
	assert.equal(formatCompactToolName("ctx_reduce"), "ctx_reduce");
});

test("summarizeCodemodeCalls formats running, single, grouped, error, and cost states", () => {
	const cwd = "/Users/dev/project";
	const home = "/Users/dev";

	// Running nested call shows active call + progress counter
	const running = summarizeCodemodeCalls(
		[
			{ name: "read", args: '{"path":"src/a.ts"}', status: "ok" },
			{ name: "bash", args: '{"command":"make test"}', status: "running" },
		],
		cwd,
		home,
	);
	assert.equal(running.target, "bash make test (1/2)");
	assert.equal(running.errorCount, 0);

	// Single settled call includes compact target hint
	const single = summarizeCodemodeCalls(
		[{ name: "read", args: '{"path":"/Users/dev/project/src/footer.ts"}', status: "ok" }],
		cwd,
		home,
	);
	assert.equal(single.target, "read src/footer.ts");

	// Multiple settled calls group repeated names in order and surface errors + cost
	const grouped = summarizeCodemodeCalls(
		[
			{ name: "read", args: '{"path":"a.ts"}', status: "ok" },
			{ name: "read", args: '{"path":"b.ts"}', status: "ok" },
			{ name: "mcp__vikunja__tasks_read", args: '{"id":37}', status: "error", error: "boom" },
			{ name: "models.classify", args: "{}", status: "ok", cost: 0.0042 },
		],
		cwd,
		home,
	);
	assert.equal(grouped.target, "read×2, vikunja:tasks_read, models.classify");
	assert.equal(grouped.errorCount, 1);
	assert.equal(grouped.totalCost, 0.0042);
});

test("countDiffStats ignores unified diff file headers", () => {
	const diff = [
		"--- a/footer.ts",
		"+++ b/footer.ts",
		"@@ -1,3 +1,4 @@",
		" const a = 1;",
		"-const b = 2;",
		"+const b = 3;",
		"+const c = 4;",
	].join("\n");

	assert.deepEqual(countDiffStats(diff), { added: 2, removed: 1 });
	assert.equal(countDiffStats(""), undefined);
});

test("extractBashExitCode and extractErrorPreviewLines surface actionable failures", () => {
	const bashFailure = [
		"line 1",
		"line 2",
		"FAIL tests/foo.test.ts",
		"AssertionError: expected 1 to equal 2",
		"",
		"Command exited with code 1",
	].join("\n");

	assert.equal(extractBashExitCode(bashFailure), 1);
	assert.deepEqual(extractErrorPreviewLines(bashFailure, { keep: "end", maxLines: 2 }), [
		"FAIL tests/foo.test.ts",
		"AssertionError: expected 1 to equal 2",
	]);

	const codemodeFailure = [
		"Script failed",
		"Wall time 0.42 seconds",
		"Output:",
		"partial log",
		"Script error: ReferenceError: foo is not defined",
		"    at <eval>:2:1",
	].join("\n");

	assert.equal(stripCodemodeScriptHeader(codemodeFailure), "partial log\nScript error: ReferenceError: foo is not defined\n    at <eval>:2:1");
	assert.deepEqual(extractErrorPreviewLines(codemodeFailure, { keep: "start", maxLines: 2 }), [
		"Script error: ReferenceError: foo is not defined",
		"    at <eval>:2:1",
	]);
});

test("compactCommand and formatCompactDuration handle multiline and range boundaries", () => {
	assert.equal(compactCommand("git status\n  --short"), "git status --short");
	assert.equal(formatCompactDuration(240), "240ms");
	assert.equal(formatCompactDuration(1460), "1.5s");
	assert.equal(formatCompactDuration(75_000), "1m15s");
});

test("generic tool formatters summarize third-party and MCP tools cleanly", () => {
	const cwd = "/Users/dev/project";
	const home = "/Users/dev";

	assert.equal(formatGenericToolTarget({ query: "pi tool renderer" }, cwd, home), "pi tool renderer");
	assert.equal(
		formatGenericToolTarget({ urls: ["https://example.com/a", "https://example.com/b"] }, cwd, home),
		"https://example.com/a (+1)",
	);
	assert.equal(formatGenericToolTarget({ action: "save", topic: "ui-polish" }, cwd, home), "save ui-polish");
	assert.equal(formatGenericToolTarget({ ids: ["blk_1", "blk_2", "blk_3"] }, cwd, home), "blk_1 (+2)");
	assert.equal(formatGenericToolTarget({ blockCount: 4, dryRun: false }, cwd, home), "blockCount=4 dryRun=false");
	assert.equal(formatGenericToolTarget({}, cwd, home), undefined);

	assert.equal(formatGenericToolResultMeta("Reduced 3 blocks (saved 4.2k tokens)\n"), "Reduced 3 blocks (saved 4.2k tokens)");
	assert.equal(formatGenericToolResultMeta("line 1\nline 2\nline 3\n"), "3L");
	assert.equal(formatGenericToolResultMeta("   \n\n"), undefined);
});
