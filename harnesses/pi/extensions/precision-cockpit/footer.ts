import { basename } from "node:path";
import type { ExtensionContext, ReadonlyFooterDataProvider, Theme } from "@earendil-works/pi-coding-agent";
import { truncateToWidth, visibleWidth, type Component, type TUI } from "@earendil-works/pi-tui";

function sanitizeStatus(text: string): string {
	return text
		.replace(/[\r\n\t]/g, " ")
		.replace(/ +/g, " ")
		.trim();
}

type ThinkingColor = "dim" | "accent" | "thinkingXhigh" | "thinkingMax";

function thinkingColor(level: string): ThinkingColor {
	switch (level) {
		case "high":
			return "accent";
		case "xhigh":
			return "thinkingXhigh";
		case "max":
			return "thinkingMax";
		default:
			return "dim";
	}
}

function formatModelGroup(theme: Theme, modelId?: string, thinkingLevel?: string): string | undefined {
	const parts: string[] = [];
	if (modelId) {
		parts.push(theme.fg("muted", modelId));
	}
	if (thinkingLevel) {
		const normalized = thinkingLevel.toLowerCase();
		parts.push(theme.fg(thinkingColor(normalized), normalized));
	}
	if (parts.length === 0) return undefined;
	return parts.join(" ");
}

function formatContextGroup(
	theme: Theme,
	ctxPercent?: number | null,
	cacheHitRate?: number,
	tps?: number,
): string | undefined {
	const parts: string[] = [];
	if (typeof ctxPercent === "number" && Number.isFinite(ctxPercent)) {
		const color = ctxPercent > 90 ? "error" : ctxPercent > 70 ? "warning" : "muted";
		parts.push(`${theme.fg("dim", "ctx")} ${theme.fg(color, `${ctxPercent.toFixed(1)}%`)}`);
	}
	if (cacheHitRate !== undefined) {
		parts.push(`${theme.fg("dim", "cache")} ${theme.fg("muted", `${cacheHitRate.toFixed(1)}%`)}`);
	}
	if (tps !== undefined) {
		parts.push(`${theme.fg("muted", tps.toFixed(1))} ${theme.fg("dim", "t/s")}`);
	}
	if (parts.length === 0) return undefined;
	return parts.join(theme.fg("dim", " · "));
}

function formatLocationGroup(theme: Theme, cwd?: string, branch?: string | null): string | undefined {
	if (!cwd) return undefined;
	const project = basename(cwd) || cwd;
	const location = branch ? `${project}(${branch})` : project;
	return theme.fg("dim", location);
}

type StripItem = {
	rendered: string;
	displayIndex: number;
	priority: number;
	side: "left" | "right";
};

function renderStrip(items: StripItem[], width: number, separator: string): string {
	const ordered = [...items].sort((a, b) => a.displayIndex - b.displayIndex);
	const left = ordered.filter((item) => item.side === "left").map((item) => item.rendered).join(separator);
	const right = ordered.filter((item) => item.side === "right").map((item) => item.rendered).join(separator);
	if (!right) return left;

	const gap = Math.max(left ? 2 : 0, width - visibleWidth(left) - visibleWidth(right));
	return left + " ".repeat(gap) + right;
}

export class PrecisionCockpitFooter implements Component {
	private readonly tui: TUI;
	private readonly theme: Theme;
	private readonly footerData: ReadonlyFooterDataProvider;
	private readonly ctx: ExtensionContext;
	private readonly getCacheHitRate: () => number | undefined;
	private readonly getTps: () => number | undefined;
	private unsubscribeBranch?: () => void;

	constructor(
		tui: TUI,
		theme: Theme,
		footerData: ReadonlyFooterDataProvider,
		ctx: ExtensionContext,
		getCacheHitRate: () => number | undefined,
		getTps: () => number | undefined,
	) {
		this.tui = tui;
		this.theme = theme;
		this.footerData = footerData;
		this.ctx = ctx;
		this.getCacheHitRate = getCacheHitRate;
		this.getTps = getTps;
		this.unsubscribeBranch = this.footerData.onBranchChange(() => {
			this.tui.requestRender();
		});
	}

	dispose(): void {
		this.unsubscribeBranch?.();
		this.unsubscribeBranch = undefined;
	}

	invalidate(): void {}

	render(width: number): string[] {
		if (width <= 0) return [""];

		const separator = this.theme.fg("borderMuted", " │ ");
		const location = formatLocationGroup(this.theme, this.ctx.cwd, this.footerData.getGitBranch());
		const modelGroup = formatModelGroup(this.theme, this.ctx.model?.id, this.ctx.thinkingLevel);
		const ctxUsage = this.ctx.getContextUsage?.();
		const contextGroup = formatContextGroup(this.theme, ctxUsage?.percent, this.getCacheHitRate(), this.getTps());

		const extMap = this.footerData.getExtensionStatuses?.() ?? new Map<string, string>();
		const rawGptStatus = extMap.get("gpt-rate-limits");
		const gptStatus = rawGptStatus ? sanitizeStatus(rawGptStatus) : undefined;
		const rawLocalStatus = extMap.get("local-model");
		const localStatus = rawLocalStatus ? sanitizeStatus(rawLocalStatus) : undefined;

		const items: StripItem[] = [];
		if (contextGroup) {
			items.push({
				rendered: contextGroup,
				displayIndex: 3,
				priority: 1,
				side: "right",
			});
		}
		if (gptStatus) {
			items.push({
				rendered: gptStatus,
				displayIndex: 4,
				priority: 2,
				side: "right",
			});
		}
		if (modelGroup) {
			items.push({
				rendered: modelGroup,
				displayIndex: 1,
				priority: 3,
				side: "left",
			});
		}
		if (localStatus) {
			items.push({
				rendered: localStatus,
				displayIndex: 2,
				priority: 4,
				side: "left",
			});
		}
		if (location) {
			items.push({
				rendered: location,
				displayIndex: 0,
				priority: 5,
				side: "left",
			});
		}

		if (items.length === 0) return [""];

		const prioritized = [...items].sort((a, b) => a.priority - b.priority);
		const first = prioritized[0];
		if (visibleWidth(first.rendered) > width) {
			return [truncateToWidth(first.rendered, width, "")];
		}

		const included: StripItem[] = [first];
		for (let i = 1; i < prioritized.length; i++) {
			const candidate = prioritized[i];
			const testLine = renderStrip([...included, candidate], width, separator);
			if (visibleWidth(testLine) <= width) {
				included.push(candidate);
			} else {
				break;
			}
		}

		return [renderStrip(included, width, separator)];
	}
}
