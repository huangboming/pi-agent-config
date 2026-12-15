import { homedir } from "node:os";
import { basename, dirname, isAbsolute, relative, resolve, sep } from "node:path";

export type CompactToolStatus = "running" | "ok" | "error";

export type CompactCodemodeCall = {
	name: string;
	args?: string;
	status: "running" | "ok" | "error" | "cancelled";
	durationMs?: number;
	error?: string;
	cost?: number;
};

export type CompactDiffStats = {
	added: number;
	removed: number;
};

const COMPACT_ARG_CHARS = 48;
const COMPACT_GENERIC_TARGET_CHARS = 96;
const COMPACT_GENERIC_RESULT_CHARS = 48;
const COMPACT_ERROR_LINES = 3;

const GENERIC_ACTION_KEYS = ["action", "op", "operation", "mode"] as const;
const GENERIC_PRIMARY_KEYS = [
	"query",
	"queries",
	"url",
	"urls",
	"path",
	"file_path",
	"topic",
	"title",
	"key",
	"id",
	"ids",
	"ref",
	"handle",
	"claim",
	"command",
	"pattern",
	"name",
	"summary",
	"reason",
] as const;

export function formatCompactDuration(ms?: number): string | undefined {
	if (ms === undefined || !Number.isFinite(ms) || ms < 0) return undefined;
	if (ms < 1000) return `${Math.round(ms)}ms`;
	const seconds = ms / 1000;
	if (seconds < 60) return `${seconds.toFixed(1)}s`;
	const totalSeconds = Math.floor(seconds);
	const minutes = Math.floor(totalSeconds / 60);
	const remainder = totalSeconds % 60;
	return `${minutes}m${remainder}s`;
}

export function formatCompactCost(cost: number): string {
	return `$${cost >= 0.01 ? cost.toFixed(2) : cost.toPrecision(2)}`;
}

export function formatCompactPath(rawPath: string | undefined, cwd: string, home = homedir()): string {
	if (!rawPath) return "…";
	const cleaned = rawPath.trim();
	if (!cleaned) return "…";

	const abs = isAbsolute(cleaned) ? resolve(cleaned) : resolve(cwd, cleaned);
	if (basename(abs) === "SKILL.md") {
		const skillDir = basename(dirname(abs));
		if (skillDir) return `skill/${skillDir}`;
	}

	const rel = relative(resolve(cwd), abs);
	if (rel === "") return ".";
	if (!rel.startsWith(`..${sep}`) && rel !== ".." && !isAbsolute(rel)) {
		return rel.split(sep).join("/");
	}
	if (home && (abs === home || abs.startsWith(`${home}${sep}`))) {
		return `~${abs.slice(home.length)}`.split(sep).join("/");
	}
	return cleaned;
}

export function formatCompactToolName(name: string): string {
	const match = name.match(/^mcp__([^_]+(?:_[^_]+)*)__(.+)$/);
	if (match) return `${match[1]}:${match[2]}`;
	return name;
}

export function compactSingleLine(text: string, maxChars?: number): string {
	const single = text.replace(/[\r\n\t]+/g, " ").replace(/ {2,}/g, " ").trim();
	if (maxChars === undefined || single.length <= maxChars) return single;
	return `${single.slice(0, Math.max(1, maxChars - 1))}…`;
}

export function compactCommand(command: string | undefined): string {
	if (!command || !command.trim()) return "…";
	return compactSingleLine(command);
}

export function countNonEmptyLines(text: string): number {
	if (!text) return 0;
	return text
		.replace(/\r/g, "")
		.split("\n")
		.filter((line) => line.trim().length > 0).length;
}

export function countAllLines(text: string): number {
	if (!text) return 0;
	const normalized = text.replace(/\r/g, "");
	const trimmed = normalized.endsWith("\n") ? normalized.slice(0, -1) : normalized;
	return trimmed.length === 0 ? 0 : trimmed.split("\n").length;
}

export function countDiffStats(diff: string | undefined): CompactDiffStats | undefined {
	if (!diff) return undefined;
	let added = 0;
	let removed = 0;
	for (const line of diff.split("\n")) {
		if (line.startsWith("+") && !line.startsWith("+++")) added++;
		else if (line.startsWith("-") && !line.startsWith("---")) removed++;
	}
	if (added === 0 && removed === 0) return undefined;
	return { added, removed };
}

export function extractBashExitCode(text: string): number | undefined {
	const match = text.match(/Command exited with code (\d+)\s*$/);
	if (match) return Number.parseInt(match[1], 10);
	const alt = text.match(/exit code:\s*(\d+)/i);
	if (alt) return Number.parseInt(alt[1], 10);
	return undefined;
}

export function extractNestedCallHint(name: string, rawArgs: string | undefined, cwd: string, home = homedir()): string | undefined {
	if (!rawArgs) return undefined;
	const trimmed = rawArgs.trim();
	if (!trimmed) return undefined;

	try {
		const parsed = JSON.parse(trimmed) as Record<string, unknown>;
		if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
			if (typeof parsed.path === "string") {
				return compactSingleLine(formatCompactPath(parsed.path, cwd, home), COMPACT_ARG_CHARS);
			}
			if (typeof parsed.file_path === "string") {
				return compactSingleLine(formatCompactPath(parsed.file_path, cwd, home), COMPACT_ARG_CHARS);
			}
			if (typeof parsed.command === "string") {
				return compactSingleLine(parsed.command, COMPACT_ARG_CHARS);
			}
			if (typeof parsed.pattern === "string") {
				return compactSingleLine(`/${parsed.pattern}/`, COMPACT_ARG_CHARS);
			}
			if (typeof parsed.query === "string") {
				return compactSingleLine(parsed.query, COMPACT_ARG_CHARS);
			}
		}
	} catch {
		// Fall through to compact raw args preview.
	}

	if (name === "read" || name === "edit" || name === "write" || name === "ls") {
		const pathMatch = trimmed.match(/"(?:file_)?path"\s*:\s*"([^"]+)"/);
		if (pathMatch) {
			return compactSingleLine(formatCompactPath(pathMatch[1], cwd, home), COMPACT_ARG_CHARS);
		}
	}
	return compactSingleLine(trimmed, COMPACT_ARG_CHARS);
}

export function summarizeCodemodeCalls(
	calls: readonly CompactCodemodeCall[],
	cwd: string,
	home = homedir(),
): {
	target: string;
	errorCount: number;
	totalCost?: number;
} {
	let errorCount = 0;
	let totalCost = 0;
	for (const call of calls) {
		if (call.status === "error") errorCount++;
		if (typeof call.cost === "number" && Number.isFinite(call.cost) && call.cost > 0) {
			totalCost += call.cost;
		}
	}

	const costValue = totalCost > 0 ? totalCost : undefined;
	if (calls.length === 0) {
		return { target: "", errorCount, totalCost: costValue };
	}

	const running = [...calls].reverse().find((call) => call.status === "running");
	if (running) {
		const name = formatCompactToolName(running.name);
		const hint = extractNestedCallHint(running.name, running.args, cwd, home);
		const done = calls.filter((call) => call.status !== "running").length;
		const head = hint ? `${name} ${hint}` : name;
		const target = calls.length > 1 ? `${head} (${done}/${calls.length})` : head;
		return { target, errorCount, totalCost: costValue };
	}

	if (calls.length === 1) {
		const only = calls[0];
		const name = formatCompactToolName(only.name);
		const hint = extractNestedCallHint(only.name, only.args, cwd, home);
		return {
			target: hint ? `${name} ${hint}` : name,
			errorCount,
			totalCost: costValue,
		};
	}

	const counts = new Map<string, number>();
	for (const call of calls) {
		const name = formatCompactToolName(call.name);
		counts.set(name, (counts.get(name) ?? 0) + 1);
	}
	const grouped = [...counts.entries()].map(([name, count]) => (count > 1 ? `${name}×${count}` : name));
	return {
		target: grouped.join(", "),
		errorCount,
		totalCost: costValue,
	};
}

export function stripCodemodeScriptHeader(text: string): string {
	return text.replace(/^Script (?:completed|failed)\nWall time [\d.]+ seconds\nOutput:\n/, "").trim();
}

export function extractErrorPreviewLines(
	text: string,
	options: { keep?: "start" | "end"; maxLines?: number } = {},
): string[] {
	const keep = options.keep ?? "start";
	const maxLines = options.maxLines ?? COMPACT_ERROR_LINES;
	const cleaned = stripCodemodeScriptHeader(text).replace(/\r/g, "");

	// For codemode script failures, prefer lines starting from "Script error:" when present.
	const scriptErrorIdx = cleaned.indexOf("Script error:");
	const source = scriptErrorIdx !== -1 ? cleaned.slice(scriptErrorIdx) : cleaned;

	const lines = source
		.split("\n")
		.map((line) => line.trimEnd())
		.filter((line) => line.trim().length > 0);
	if (lines.length === 0) return [];
	if (lines.length > 1 && /^Command exited with code \d+$/.test(lines[lines.length - 1])) {
		lines.pop();
	}
	return keep === "end" ? lines.slice(-maxLines) : lines.slice(0, maxLines);
}

function formatGenericValue(key: string, value: unknown, cwd: string, home: string): string | undefined {
	if (typeof value === "string") {
		const trimmed = value.trim();
		if (!trimmed) return undefined;
		if (key === "path" || key === "file_path") {
			return formatCompactPath(trimmed, cwd, home);
		}
		return compactSingleLine(trimmed, COMPACT_GENERIC_TARGET_CHARS);
	}
	if (typeof value === "number" || typeof value === "boolean") {
		return String(value);
	}
	if (Array.isArray(value)) {
		if (value.length === 0) return undefined;
		const first = value[0];
		if (typeof first === "string" || typeof first === "number") {
			const head = compactSingleLine(String(first), 32);
			return value.length > 1 ? `${head} (+${value.length - 1})` : head;
		}
		return `${value.length} items`;
	}
	return undefined;
}

export function formatGenericToolTarget(
	args: Record<string, unknown> | undefined,
	cwd: string,
	home = homedir(),
): string | undefined {
	if (!args || typeof args !== "object" || Array.isArray(args)) return undefined;

	let actionPart: string | undefined;
	for (const key of GENERIC_ACTION_KEYS) {
		const formatted = formatGenericValue(key, args[key], cwd, home);
		if (formatted) {
			actionPart = formatted;
			break;
		}
	}

	let primaryPart: string | undefined;
	for (const key of GENERIC_PRIMARY_KEYS) {
		const formatted = formatGenericValue(key, args[key], cwd, home);
		if (formatted) {
			primaryPart = formatted;
			break;
		}
	}

	if (actionPart && primaryPart && actionPart !== primaryPart) {
		return compactSingleLine(`${actionPart} ${primaryPart}`, COMPACT_GENERIC_TARGET_CHARS);
	}
	if (primaryPart) return compactSingleLine(primaryPart, COMPACT_GENERIC_TARGET_CHARS);
	if (actionPart) return compactSingleLine(actionPart, COMPACT_GENERIC_TARGET_CHARS);

	const fallbackParts: string[] = [];
	for (const [key, value] of Object.entries(args)) {
		const formatted = formatGenericValue(key, value, cwd, home);
		if (!formatted) continue;
		fallbackParts.push(`${key}=${formatted}`);
		if (fallbackParts.length >= 2) break;
	}
	if (fallbackParts.length === 0) return undefined;
	return compactSingleLine(fallbackParts.join(" "), COMPACT_GENERIC_TARGET_CHARS);
}

export function formatGenericToolResultMeta(text: string): string | undefined {
	const lines = text
		.replace(/\r/g, "")
		.split("\n")
		.map((line) => line.trim())
		.filter((line) => line.length > 0);
	if (lines.length === 0) return undefined;
	if (lines.length === 1 && lines[0].length <= COMPACT_GENERIC_RESULT_CHARS) {
		return lines[0];
	}
	return `${lines.length}L`;
}
