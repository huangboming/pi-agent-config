import type {
	AgentToolResult,
	BashToolDetails,
	CodemodeToolDetails,
	EditToolDetails,
	ExtensionAPI,
	FindToolDetails,
	GrepToolDetails,
	LsToolDetails,
	ReadToolDetails,
	Theme,
	ToolRenderContext,
	ToolRenderResultOptions,
	ToolRenderers,
} from "@earendil-works/pi-coding-agent";
import { formatReadLineRange } from "@earendil-works/pi-coding-agent";
import { Box, Container, Text, truncateToWidth, visibleWidth, type Component } from "@earendil-works/pi-tui";
import {
	compactCommand,
	compactSingleLine,
	countAllLines,
	countDiffStats,
	countNonEmptyLines,
	extractBashExitCode,
	extractErrorPreviewLines,
	formatCompactCost,
	formatCompactDuration,
	formatCompactPath,
	formatCompactToolName,
	formatGenericToolResultMeta,
	formatGenericToolTarget,
	stripCodemodeScriptHeader,
	summarizeCodemodeCalls,
	type CompactToolStatus,
} from "./tool-format.ts";

// Keep interactive decision tools untouched so their inline answers stay visible.
const PASSTHROUGH_TOOLS = new Set(["questionnaire"]);

const TIMED_TOOLS = new Set(["codemode", "bash", "powershell"]);

type TodoDetails = {
	action?: "list" | "add" | "toggle" | "clear";
	todos?: Array<{ id: number; text: string; done: boolean }>;
	error?: string;
};

type CompactRendererState = {
	origState?: Record<string, unknown>;
	origCallComp?: Component;
	origResultComp?: Component;
	expandedBox?: Box;
	compactLine?: CompactToolLine;
	compactExtras?: CompactExtraLines;
	startedAt?: number;
	endedAt?: number;
	compactTimer?: ReturnType<typeof setInterval>;
};

type CompactLineParts = {
	head: string;
	tail: string;
};

class CompactToolLine implements Component {
	private rail = "";
	private head = "";
	private tail = "";
	private padX = 1;

	set(rail: string, parts: CompactLineParts, padX: number): void {
		this.rail = rail;
		this.head = parts.head;
		this.tail = parts.tail;
		this.padX = padX;
	}

	invalidate(): void {}

	render(width: number): string[] {
		if (width <= 0) return [""];
		const indent = Math.min(this.padX + 1, Math.max(0, width - 3));
		const rightPad = Math.min(this.padX, 1);
		const innerWidth = Math.max(1, width - indent - 2 - rightPad);
		const prefix = `${" ".repeat(indent)}${this.rail} `;

		if (!this.tail) {
			return [`${prefix}${truncateToWidth(this.head, innerWidth, "…")}`];
		}

		const tailWidth = visibleWidth(this.tail);
		const headWidth = visibleWidth(this.head);
		if (headWidth + tailWidth <= innerWidth) {
			return [`${prefix}${this.head}${this.tail}`];
		}

		// Preserve trailing metadata (line count, exit code, diff stats, duration) when truncating wide commands/paths.
		const minHeadWidth = 12;
		if (innerWidth - tailWidth >= minHeadWidth) {
			return [`${prefix}${truncateToWidth(this.head, innerWidth - tailWidth, "…")}${this.tail}`];
		}

		return [`${prefix}${truncateToWidth(`${this.head}${this.tail}`, innerWidth, "…")}`];
	}
}

class CompactExtraLines implements Component {
	private rail = "";
	private lines: string[] = [];
	private padX = 1;

	set(rail: string, lines: string[], padX: number): void {
		this.rail = rail;
		this.lines = lines;
		this.padX = padX;
	}

	invalidate(): void {}

	render(width: number): string[] {
		if (this.lines.length === 0 || width <= 0) return [];
		const indent = Math.min(this.padX + 1, Math.max(0, width - 5));
		const rightPad = Math.min(this.padX, 1);
		const innerWidth = Math.max(1, width - indent - 4 - rightPad);
		const prefix = `${" ".repeat(indent)}${this.rail}   `;
		return this.lines.map((line) => `${prefix}${truncateToWidth(line, innerWidth, "…")}`);
	}
}

function getState(context: ToolRenderContext): CompactRendererState {
	const state = context.state as CompactRendererState;
	state.origState ??= {};
	return state;
}

function clearCompactTimer(state: CompactRendererState): void {
	if (state.compactTimer) {
		clearInterval(state.compactTimer);
		state.compactTimer = undefined;
	}
}

function clearOrigTimer(state: CompactRendererState): void {
	const origInterval = state.origState?.interval as ReturnType<typeof setInterval> | undefined;
	if (origInterval) {
		clearInterval(origInterval);
		if (state.origState) state.origState.interval = undefined;
	}
}

function trackCompactTimer(toolName: string, state: CompactRendererState, context: ToolRenderContext, isPartial: boolean): number | undefined {
	if (!TIMED_TOOLS.has(toolName)) return context.durationMs;

	if (context.executionStarted && state.startedAt === undefined) {
		state.startedAt = Date.now();
		state.endedAt = undefined;
	}

	if (!isPartial || context.isError) {
		state.endedAt ??= Date.now();
		clearCompactTimer(state);
	} else if (state.startedAt !== undefined && !context.expanded && !state.compactTimer) {
		state.compactTimer = setInterval(() => context.invalidate(), 1000);
		state.compactTimer.unref?.();
	}

	if (!isPartial && context.durationMs !== undefined) {
		return context.durationMs;
	}
	if (state.startedAt === undefined) return undefined;
	return Math.max(0, (state.endedAt ?? Date.now()) - state.startedAt);
}

function getBgFn(theme: Theme, isPartial: boolean, isError: boolean): (text: string) => string {
	if (isPartial) return (text) => theme.bg("toolPendingBg", text);
	if (isError) return (text) => theme.bg("toolErrorBg", text);
	return (text) => theme.bg("toolSuccessBg", text);
}

function statusRail(theme: Theme, status: CompactToolStatus): string {
	switch (status) {
		case "running":
			return theme.fg("warning", "│");
		case "error":
			return theme.fg("error", "│");
		case "ok":
			return theme.fg("borderMuted", "│");
	}
}

function statusGlyph(theme: Theme, status: CompactToolStatus): string {
	switch (status) {
		case "running":
			return theme.fg("warning", "…");
		case "ok":
			return theme.fg("dim", "✓");
		case "error":
			return theme.fg("error", "✗");
	}
}

function joinParts(theme: Theme, parts: Array<string | undefined>): string {
	const filtered = parts.filter((part): part is string => Boolean(part));
	return filtered.join(theme.fg("dim", " · "));
}

function formatLineHeader(
	theme: Theme,
	status: CompactToolStatus,
	verb: string,
	target?: string,
	meta?: Array<string | undefined>,
): CompactLineParts {
	const head = [statusGlyph(theme, status), theme.fg("dim", verb), target ? theme.fg("muted", target) : undefined]
		.filter((part): part is string => Boolean(part))
		.join(" ");
	const joinedMeta = meta ? joinParts(theme, meta) : "";
	const tail = joinedMeta ? `${theme.fg("dim", " · ")}${joinedMeta}` : "";
	return { head, tail };
}

function extractTextContent(result: AgentToolResult<unknown>): string {
	return result.content
		.filter((block): block is { type: "text"; text: string } => block.type === "text" && typeof block.text === "string")
		.map((block) => block.text)
		.join("\n");
}

function formatExpandedFallbackCall(toolName: string, args: Record<string, unknown> | undefined, theme: Theme): string {
	const header = theme.fg("toolTitle", theme.bold(toolName));
	if (!args || typeof args !== "object") return header;
	const entries = Object.entries(args);
	if (entries.length === 0) return header;
	const lines = entries.map(([key, value]) => {
		const rendered = typeof value === "string" ? value : (JSON.stringify(value, null, 2) ?? String(value));
		return `  ${key}: ${rendered.replace(/\r/g, "").split("\n").join("\n    ")}`;
	});
	return `${header}\n${theme.fg("muted", lines.join("\n"))}`;
}

function formatCallSummary(
	toolName: string,
	args: Record<string, unknown> | undefined,
	theme: Theme,
	context: ToolRenderContext,
	elapsedMs: number | undefined,
): { status: CompactToolStatus; line: CompactLineParts } {
	const status: CompactToolStatus = context.isPartial ? "running" : context.isError ? "error" : "ok";
	const rawPath = typeof args?.file_path === "string" ? args.file_path : typeof args?.path === "string" ? args.path : undefined;

	switch (toolName) {
		case "codemode": {
			const code = typeof args?.code === "string" ? args.code : "";
			const scriptLines = code ? countAllLines(code) : 0;
			const meta = [
				!context.executionStarted && scriptLines > 0 ? theme.fg("dim", `${scriptLines}L`) : undefined,
				elapsedMs !== undefined ? theme.fg("dim", formatCompactDuration(elapsedMs) ?? "") : undefined,
			];
			return { status, line: formatLineHeader(theme, status, "codemode", undefined, meta) };
		}
		case "read": {
			const range = formatReadLineRange(args?.offset as number | undefined, args?.limit as number | undefined);
			const target = `${formatCompactPath(rawPath, context.cwd)}${range}`;
			return { status, line: formatLineHeader(theme, status, "read", target) };
		}
		case "bash":
		case "powershell": {
			const prompt = toolName === "powershell" ? "pwsh" : "$";
			const cmd = compactCommand(typeof args?.command === "string" ? args.command : undefined);
			const meta = [elapsedMs !== undefined ? theme.fg("dim", formatCompactDuration(elapsedMs) ?? "") : undefined];
			return { status, line: formatLineHeader(theme, status, prompt, cmd, meta) };
		}
		case "edit": {
			return { status, line: formatLineHeader(theme, status, "edit", formatCompactPath(rawPath, context.cwd)) };
		}
		case "write": {
			const content = typeof args?.content === "string" ? args.content : "";
			const lines = content ? countAllLines(content) : 0;
			return {
				status,
				line: formatLineHeader(theme, status, "write", formatCompactPath(rawPath, context.cwd), [
					lines > 0 ? theme.fg("dim", `${lines}L`) : undefined,
				]),
			};
		}
		case "grep": {
			const pattern = typeof args?.pattern === "string" ? compactSingleLine(`/${args.pattern}/`, 36) : "…";
			const where = rawPath ? ` ${formatCompactPath(rawPath, context.cwd)}` : "";
			return { status, line: formatLineHeader(theme, status, "grep", `${pattern}${where}`) };
		}
		case "find": {
			const pattern = typeof args?.pattern === "string" ? compactSingleLine(args.pattern, 36) : "…";
			const where = rawPath ? ` ${formatCompactPath(rawPath, context.cwd)}` : "";
			return { status, line: formatLineHeader(theme, status, "find", `${pattern}${where}`) };
		}
		case "ls": {
			return { status, line: formatLineHeader(theme, status, "ls", formatCompactPath(rawPath ?? ".", context.cwd)) };
		}
		case "todo": {
			const action = typeof args?.action === "string" ? args.action : "…";
			const id = typeof args?.id === "number" ? ` #${args.id}` : "";
			const text = typeof args?.text === "string" ? ` ${compactSingleLine(args.text, 48)}` : "";
			return { status, line: formatLineHeader(theme, status, "todo", `${action}${id}${text}`) };
		}
		default: {
			const target = formatGenericToolTarget(args, context.cwd);
			return { status, line: formatLineHeader(theme, status, formatCompactToolName(toolName), target) };
		}
	}
}

function formatResultSummary(
	toolName: string,
	args: Record<string, unknown> | undefined,
	result: AgentToolResult<unknown>,
	options: ToolRenderResultOptions,
	theme: Theme,
	context: ToolRenderContext,
	elapsedMs: number | undefined,
): { status: CompactToolStatus; line: CompactLineParts; extras: string[] } {
	const status: CompactToolStatus = options.isPartial ? "running" : context.isError ? "error" : "ok";
	const rawPath = typeof args?.file_path === "string" ? args.file_path : typeof args?.path === "string" ? args.path : undefined;
	const text = extractTextContent(result);
	const duration = formatCompactDuration(elapsedMs);
	const durationStyled = duration ? theme.fg("dim", duration) : undefined;

	switch (toolName) {
		case "codemode": {
			const details = result.details as CodemodeToolDetails | undefined;
			const calls = details?.calls ?? [];
			const summary = summarizeCodemodeCalls(calls, context.cwd);
			const meta: Array<string | undefined> = [];

			if (calls.length === 0 && !options.isPartial && !context.isError) {
				const body = stripCodemodeScriptHeader(text);
				const outLines = countNonEmptyLines(body);
				if (outLines > 0) meta.push(theme.fg("dim", `${outLines}L`));
			}
			if (summary.errorCount > 0 && !context.isError) {
				meta.push(theme.fg("warning", `${summary.errorCount} err`));
			}
			if (summary.totalCost !== undefined) {
				meta.push(theme.fg("dim", formatCompactCost(summary.totalCost)));
			}
			if (durationStyled) meta.push(durationStyled);

			const target = summary.target || (options.isPartial ? "running" : undefined);
			const line = formatLineHeader(theme, status, "codemode", target, meta);
			const extras =
				context.isError && !options.isPartial
					? extractErrorPreviewLines(text, { keep: "start", maxLines: 3 }).map((l) => theme.fg("error", l))
					: [];
			return { status, line, extras };
		}

		case "read": {
			const details = result.details as ReadToolDetails & { imageUnsupportedByModel?: string } | undefined;
			const range = formatReadLineRange(args?.offset as number | undefined, args?.limit as number | undefined);
			const target = `${formatCompactPath(rawPath, context.cwd)}${range}`;
			const hasImage = result.content.some((block) => block.type === "image");
			const meta: Array<string | undefined> = [];

			if (!options.isPartial && !context.isError) {
				if (details?.truncation?.truncated) {
					meta.push(theme.fg("warning", `${details.truncation.outputLines}/${details.truncation.totalLines}L`));
				} else if (hasImage) {
					meta.push(theme.fg("dim", "image"));
				} else {
					const lines = countAllLines(text);
					if (lines > 0) meta.push(theme.fg("dim", `${lines}L`));
				}
			}

			const extras: string[] = [];
			if (context.isError && !options.isPartial) {
				for (const l of extractErrorPreviewLines(text, { keep: "start", maxLines: 2 })) {
					extras.push(theme.fg("error", l));
				}
			} else if (details?.imageUnsupportedByModel) {
				extras.push(theme.fg("warning", `[${details.imageUnsupportedByModel} does not support images]`));
			}

			return { status, line: formatLineHeader(theme, status, "read", target, meta), extras };
		}

		case "bash":
		case "powershell": {
			const prompt = toolName === "powershell" ? "pwsh" : "$";
			const cmd = compactCommand(typeof args?.command === "string" ? args.command : undefined);
			const details = result.details as BashToolDetails | undefined;
			const meta: Array<string | undefined> = [];

			if (context.isError && !options.isPartial) {
				const exitCode = extractBashExitCode(text);
				if (exitCode !== undefined) meta.push(theme.fg("error", `exit ${exitCode}`));
			} else if (!options.isPartial) {
				const lines = countNonEmptyLines(text);
				if (lines > 0) meta.push(theme.fg("dim", `${lines}L`));
				if (details?.truncation?.truncated) meta.push(theme.fg("warning", "trunc"));
			}
			if (durationStyled) meta.push(durationStyled);

			const extras =
				context.isError && !options.isPartial
					? extractErrorPreviewLines(text, { keep: "end", maxLines: 3 }).map((l) => theme.fg("error", l))
					: [];
			return { status, line: formatLineHeader(theme, status, prompt, cmd, meta), extras };
		}

		case "edit": {
			const target = formatCompactPath(rawPath, context.cwd);
			const details = result.details as EditToolDetails | undefined;
			const stats = !options.isPartial && !context.isError ? countDiffStats(details?.diff) : undefined;
			const diffBadge = stats
				? `${theme.fg("success", `+${stats.added}`)}${theme.fg("dim", "/")}${theme.fg("error", `-${stats.removed}`)}`
				: undefined;
			const extras =
				context.isError && !options.isPartial
					? extractErrorPreviewLines(text, { keep: "start", maxLines: 2 }).map((l) => theme.fg("error", l))
					: [];
			return { status, line: formatLineHeader(theme, status, "edit", target, [diffBadge]), extras };
		}

		case "write": {
			const target = formatCompactPath(rawPath, context.cwd);
			const content = typeof args?.content === "string" ? args.content : "";
			const lines = content ? countAllLines(content) : 0;
			const extras =
				context.isError && !options.isPartial
					? extractErrorPreviewLines(text, { keep: "start", maxLines: 2 }).map((l) => theme.fg("error", l))
					: [];
			return {
				status,
				line: formatLineHeader(theme, status, "write", target, [lines > 0 ? theme.fg("dim", `${lines}L`) : undefined]),
				extras,
			};
		}

		case "grep": {
			const details = result.details as GrepToolDetails | undefined;
			const pattern = typeof args?.pattern === "string" ? compactSingleLine(`/${args.pattern}/`, 36) : "…";
			const where = rawPath ? ` ${formatCompactPath(rawPath, context.cwd)}` : "";
			const count = !options.isPartial && !context.isError ? countNonEmptyLines(text) : undefined;
			const meta: Array<string | undefined> = [];
			if (count !== undefined) meta.push(theme.fg("dim", `${count} ${count === 1 ? "match" : "matches"}`));
			if (details?.matchLimitReached || details?.truncation?.truncated) meta.push(theme.fg("warning", "trunc"));
			const extras =
				context.isError && !options.isPartial
					? extractErrorPreviewLines(text, { keep: "start", maxLines: 2 }).map((l) => theme.fg("error", l))
					: [];
			return { status, line: formatLineHeader(theme, status, "grep", `${pattern}${where}`, meta), extras };
		}

		case "find": {
			const details = result.details as FindToolDetails | undefined;
			const pattern = typeof args?.pattern === "string" ? compactSingleLine(args.pattern, 36) : "…";
			const where = rawPath ? ` ${formatCompactPath(rawPath, context.cwd)}` : "";
			const count = !options.isPartial && !context.isError ? countNonEmptyLines(text) : undefined;
			const meta: Array<string | undefined> = [];
			if (count !== undefined) meta.push(theme.fg("dim", `${count} ${count === 1 ? "file" : "files"}`));
			if (details?.resultLimitReached || details?.truncation?.truncated) meta.push(theme.fg("warning", "trunc"));
			const extras =
				context.isError && !options.isPartial
					? extractErrorPreviewLines(text, { keep: "start", maxLines: 2 }).map((l) => theme.fg("error", l))
					: [];
			return { status, line: formatLineHeader(theme, status, "find", `${pattern}${where}`, meta), extras };
		}

		case "ls": {
			const details = result.details as LsToolDetails | undefined;
			const target = formatCompactPath(rawPath ?? ".", context.cwd);
			const count = !options.isPartial && !context.isError ? countNonEmptyLines(text) : undefined;
			const meta: Array<string | undefined> = [];
			if (count !== undefined) meta.push(theme.fg("dim", `${count} ${count === 1 ? "entry" : "entries"}`));
			if (details?.entryLimitReached || details?.truncation?.truncated) meta.push(theme.fg("warning", "trunc"));
			const extras =
				context.isError && !options.isPartial
					? extractErrorPreviewLines(text, { keep: "start", maxLines: 2 }).map((l) => theme.fg("error", l))
					: [];
			return { status, line: formatLineHeader(theme, status, "ls", target, meta), extras };
		}

		case "todo": {
			const details = result.details as TodoDetails | undefined;
			const action = details?.action ?? (typeof args?.action === "string" ? args.action : "todo");
			const todos = details?.todos ?? [];
			const done = todos.filter((t) => t.done).length;
			let target = action;
			const meta: Array<string | undefined> = [];

			if (details?.error) {
				return {
					status: "error",
					line: formatLineHeader(theme, "error", "todo", action),
					extras: [theme.fg("error", details.error)],
				};
			}

			if (action === "add") {
				const added = todos[todos.length - 1];
				target = added ? `add #${added.id} ${compactSingleLine(added.text, 48)}` : "add";
				if (todos.length > 0) meta.push(theme.fg("dim", `${done}/${todos.length}`));
			} else if (action === "toggle") {
				const id = typeof args?.id === "number" ? args.id : undefined;
				const toggled = id !== undefined ? todos.find((t) => t.id === id) : undefined;
				target = id !== undefined ? `toggle #${id}` : "toggle";
				if (toggled) meta.push(theme.fg(toggled.done ? "dim" : "muted", toggled.done ? "done" : "open"));
				if (todos.length > 0) meta.push(theme.fg("dim", `${done}/${todos.length}`));
			} else if (action === "list") {
				target = "list";
				meta.push(theme.fg("dim", todos.length > 0 ? `${done}/${todos.length} done` : "empty"));
			} else if (action === "clear") {
				target = "clear";
			}

			return { status, line: formatLineHeader(theme, status, "todo", target, meta), extras: [] };
		}

		default: {
			const target = formatGenericToolTarget(args, context.cwd);
			const meta: Array<string | undefined> = [];
			if (!options.isPartial && !context.isError) {
				const resultMeta = formatGenericToolResultMeta(text);
				if (resultMeta) meta.push(theme.fg("dim", resultMeta));
			}
			if (durationStyled) meta.push(durationStyled);
			const extras =
				context.isError && !options.isPartial
					? extractErrorPreviewLines(text, { keep: "start", maxLines: 3 }).map((l) => theme.fg("error", l))
					: [];
			return { status, line: formatLineHeader(theme, status, formatCompactToolName(toolName), target, meta), extras };
		}
	}
}

function createCompactRenderers(toolName: string, original: ToolRenderers | undefined): ToolRenderers {
	const originalOwnsShell = original?.renderShell === "self";

	return {
		renderShell: "self",

		renderCall(args: Record<string, unknown>, theme: Theme, context: ToolRenderContext): Component {
			const state = getState(context);

			if (context.expanded) {
				clearCompactTimer(state);
				const origContext: ToolRenderContext = {
					...context,
					state: state.origState,
					lastComponent: state.origCallComp,
					// Prevent edit's native preview diff from re-reading an already-mutated file when expanded after completion.
					...(toolName === "edit" && !context.isPartial ? { argsComplete: false } : {}),
				};
				const origCallComp = original?.renderCall
					? original.renderCall(args, theme, origContext)
					: new Text(formatExpandedFallbackCall(toolName, args, theme), 0, 0);
				state.origCallComp = origCallComp;

				if (originalOwnsShell) {
					return origCallComp;
				}

				const box = state.expandedBox ?? new Box(context.outputPad, 1, getBgFn(theme, context.isPartial, context.isError));
				box.setBgFn(getBgFn(theme, context.isPartial, context.isError));
				box.setPaddingX(context.outputPad);
				box.clear();
				box.addChild(origCallComp);
				state.expandedBox = box;
				return box;
			}

			clearOrigTimer(state);
			const elapsedMs = trackCompactTimer(toolName, state, context, context.isPartial);
			const { status, line } = formatCallSummary(toolName, args, theme, context, elapsedMs);
			const compactLine = state.compactLine ?? new CompactToolLine();
			compactLine.set(statusRail(theme, status), line, context.outputPad);
			state.compactLine = compactLine;
			return compactLine;
		},

		renderResult(
			result: AgentToolResult<unknown>,
			options: ToolRenderResultOptions,
			theme: Theme,
			context: ToolRenderContext,
		): Component {
			const state = getState(context);

			if (options.expanded) {
				clearCompactTimer(state);
				const origContext: ToolRenderContext = {
					...context,
					state: state.origState,
					lastComponent: state.origResultComp,
				};
				const fallbackText = extractTextContent(result);
				const origResultComp = original?.renderResult
					? original.renderResult(result, options, theme, origContext)
					: new Text(fallbackText ? `\n${theme.fg("toolOutput", fallbackText)}` : "", 0, 0);
				state.origResultComp = origResultComp;

				if (originalOwnsShell) {
					return origResultComp;
				}

				if (state.expandedBox) {
					state.expandedBox.setBgFn(getBgFn(theme, options.isPartial, context.isError));
					state.expandedBox.setPaddingX(context.outputPad);
					state.expandedBox.addChild(origResultComp);
					return new Container();
				}
				return origResultComp;
			}

			clearOrigTimer(state);
			const elapsedMs = trackCompactTimer(toolName, state, context, options.isPartial);
			const { status, line, extras } = formatResultSummary(
				toolName,
				context.args as Record<string, unknown> | undefined,
				result,
				options,
				theme,
				context,
				elapsedMs,
			);
			const rail = statusRail(theme, status);

			const compactLine = state.compactLine ?? new CompactToolLine();
			compactLine.set(rail, line, context.outputPad);
			state.compactLine = compactLine;

			const compactExtras = state.compactExtras ?? new CompactExtraLines();
			compactExtras.set(rail, extras, context.outputPad);
			state.compactExtras = compactExtras;
			return compactExtras;
		},
	};
}

export function registerCompactToolRenderers(pi: ExtensionAPI): void {
	pi.registerToolRenderer((toolName, next) => {
		if (PASSTHROUGH_TOOLS.has(toolName)) {
			return next();
		}
		return createCompactRenderers(toolName, next());
	});
}
