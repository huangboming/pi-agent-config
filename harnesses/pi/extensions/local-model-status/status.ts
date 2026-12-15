import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

import {
	DEFAULT_LOCAL_MODEL_SPEC,
	DEFAULT_PROBE_TIMEOUT_MS,
	formatLocalModelSummary,
	parseModelSpec,
	probeLocalModel,
	type LocalModelProbeResult,
	type ProbeOptions,
} from "./probe.ts";

export const LOCAL_MODEL_STATUS_KEY = "local-model";
export const LOCAL_MODEL_COMMAND = "local";
export const DEFAULT_REFRESH_INTERVAL_MS = 3 * 60_000;

export type LocalModelStatusOptions = {
	targetSpec?: string;
	intervalMs?: number;
	timeoutMs?: number;
	probe?: (spec: string, options?: ProbeOptions) => Promise<LocalModelProbeResult>;
};

export type LocalModelStatusController = {
	refresh(ctx: ExtensionContext, options?: { notify?: boolean }): Promise<LocalModelProbeResult | undefined>;
	getLastResult(): LocalModelProbeResult | undefined;
};

function isActiveLocalModel(ctx: Pick<ExtensionContext, "model">, targetProvider: string): boolean {
	return ctx.model?.provider === targetProvider;
}

export function renderLocalModelFooterStatus(
	ctx: Pick<ExtensionContext, "model" | "ui">,
	result: LocalModelProbeResult | undefined,
	targetProvider: string,
): string | undefined {
	if (!result) return undefined;
	if (result.ok) {
		return `${ctx.ui.theme.fg("success", "●")} ${ctx.ui.theme.fg("dim", "local")}`;
	}
	if (isActiveLocalModel(ctx, targetProvider)) {
		return ctx.ui.theme.fg("warning", "× offline");
	}
	return undefined;
}

export function registerLocalModelStatus(
	pi: ExtensionAPI,
	options: LocalModelStatusOptions = {},
): LocalModelStatusController {
	const targetSpec = options.targetSpec ?? DEFAULT_LOCAL_MODEL_SPEC;
	const { provider: targetProvider } = parseModelSpec(targetSpec);
	const intervalMs = options.intervalMs ?? DEFAULT_REFRESH_INTERVAL_MS;
	const timeoutMs = options.timeoutMs ?? DEFAULT_PROBE_TIMEOUT_MS;
	const runProbe = options.probe ?? probeLocalModel;

	let timer: ReturnType<typeof setInterval> | undefined;
	let inFlight: Promise<LocalModelProbeResult | undefined> | undefined;
	let activeController: AbortController | undefined;
	let generation = 0;
	let lastResult: LocalModelProbeResult | undefined;
	let previousOk: boolean | undefined;

	function clearTimer(): void {
		if (timer) clearInterval(timer);
		timer = undefined;
	}

	function reset(): number {
		generation++;
		activeController?.abort();
		activeController = undefined;
		inFlight = undefined;
		lastResult = undefined;
		previousOk = undefined;
		clearTimer();
		return generation;
	}

	function applyFooterStatus(ctx: ExtensionContext): void {
		if (ctx.mode !== "tui") return;
		ctx.ui.setStatus(LOCAL_MODEL_STATUS_KEY, renderLocalModelFooterStatus(ctx, lastResult, targetProvider));
	}

	function clearFooterStatus(ctx: ExtensionContext): void {
		if (ctx.mode === "tui") {
			ctx.ui.setStatus(LOCAL_MODEL_STATUS_KEY, undefined);
		}
	}

	function startTimer(ctx: ExtensionContext, activeGeneration: number): void {
		clearTimer();
		if (intervalMs <= 0) return;
		timer = setInterval(() => {
			void refresh(ctx, { activeGeneration });
		}, intervalMs);
		timer.unref?.();
	}

	async function refresh(
		ctx: ExtensionContext,
		opts: { notify?: boolean; activeGeneration?: number } = {},
	): Promise<LocalModelProbeResult | undefined> {
		const activeGeneration = opts.activeGeneration ?? generation;
		const notify = opts.notify === true;
		if (!notify && (activeGeneration !== generation || ctx.mode !== "tui")) {
			return undefined;
		}
		if (inFlight) {
			const existing = await inFlight;
			if (notify && existing && ctx.hasUI) {
				ctx.ui.notify(formatLocalModelSummary(existing), existing.ok ? "info" : "warning");
			}
			return existing;
		}

		const controller = new AbortController();
		activeController = controller;

		const task = (async () => {
			try {
				const result = await runProbe(targetSpec, {
					timeoutMs,
					signal: controller.signal,
				});
				if (controller.signal.aborted || activeGeneration !== generation) {
					return undefined;
				}
				const droppedWhileActive =
					!notify && previousOk === true && !result.ok && isActiveLocalModel(ctx, targetProvider);
				previousOk = result.ok;
				lastResult = result;
				applyFooterStatus(ctx);

				if (notify && ctx.hasUI) {
					ctx.ui.notify(formatLocalModelSummary(result), result.ok ? "info" : "warning");
				} else if (droppedWhileActive && ctx.hasUI) {
					ctx.ui.notify(`Local model went offline: ${result.reason}`, "warning");
				}
				return result;
			} catch (error) {
				if (controller.signal.aborted || activeGeneration !== generation) {
					return undefined;
				}
				const message = error instanceof Error ? error.message : String(error);
				const fallbackResult: LocalModelProbeResult = {
					ok: false,
					spec: targetSpec,
					provider: targetProvider,
					modelId: parseModelSpec(targetSpec).modelId,
					reason: message,
					availableModels: [],
				};
				previousOk = false;
				lastResult = fallbackResult;
				applyFooterStatus(ctx);
				if (notify && ctx.hasUI) {
					ctx.ui.notify(formatLocalModelSummary(fallbackResult), "warning");
				}
				return fallbackResult;
			}
		})();

		inFlight = task;
		try {
			return await task;
		} finally {
			if (inFlight === task) inFlight = undefined;
			if (activeController === controller) activeController = undefined;
		}
	}

	function start(ctx: ExtensionContext): void {
		const activeGeneration = reset();
		if (ctx.mode !== "tui") return;
		clearFooterStatus(ctx);
		void refresh(ctx, { activeGeneration });
		startTimer(ctx, activeGeneration);
	}

	pi.on("session_start", (_event, ctx) => start(ctx));
	pi.on("model_select", (event, ctx) => {
		if (ctx.mode !== "tui") return;
		applyFooterStatus(ctx);
		const touchesLocal =
			event.model.provider === targetProvider || event.previousModel?.provider === targetProvider;
		if (touchesLocal) {
			void refresh(ctx, { activeGeneration: generation });
		}
	});
	pi.on("session_shutdown", (_event, ctx) => {
		reset();
		clearFooterStatus(ctx);
	});

	pi.registerCommand(LOCAL_MODEL_COMMAND, {
		description: "Check local model availability and refresh footer status",
		handler: async (_args, ctx) => {
			await refresh(ctx, { notify: true, activeGeneration: generation });
		},
	});

	return {
		refresh: (ctx, opts) => refresh(ctx, { notify: opts?.notify, activeGeneration: generation }),
		getLastResult: () => lastResult,
	};
}
