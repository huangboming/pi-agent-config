import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import {
	DEFAULT_LOCAL_MODEL_SPEC,
	formatLocalModelSummary,
	probeLocalModel,
	type HttpGetTransport,
	type LocalModelProbeResult,
} from "../probe.ts";
import {
	DEFAULT_REFRESH_INTERVAL_MS,
	LOCAL_MODEL_COMMAND,
	LOCAL_MODEL_STATUS_KEY,
	registerLocalModelStatus,
} from "../status.ts";

function withTempModelsJson(providers: Record<string, unknown>, fn: (modelsFile: string) => Promise<void> | void) {
	const dir = mkdtempSync(join(tmpdir(), "local-model-status-test-"));
	const file = join(dir, "models.json");
	writeFileSync(file, JSON.stringify({ providers }, null, 2), "utf-8");
	return Promise.resolve()
		.then(() => fn(file))
		.finally(() => rmSync(dir, { recursive: true, force: true }));
}

function makeFakePi() {
	const handlers = new Map<string, Array<(event: any, ctx: any) => any>>();
	const commands = new Map<string, { description: string; handler: (args: any, ctx: any) => Promise<void> }>();

	const pi = {
		on(event: string, handler: (event: any, ctx: any) => any) {
			const list = handlers.get(event) ?? [];
			list.push(handler);
			handlers.set(event, list);
		},
		registerCommand(name: string, config: { description: string; handler: (args: any, ctx: any) => Promise<void> }) {
			commands.set(name, config);
		},
	};

	return {
		pi: pi as any,
		emit(event: string, payload: any, ctx: any) {
			for (const handler of handlers.get(event) ?? []) {
				handler(payload, ctx);
			}
		},
		async runCommand(name: string, ctx: any) {
			const command = commands.get(name);
			assert.ok(command, `command /${name} not registered`);
			await command.handler("", ctx);
		},
	};
}

function makeFakeCtx(provider = "openai-codex", modelId = "gpt-6.3-astra") {
	const statuses = new Map<string, string | undefined>();
	const notifications: Array<{ text: string; level: string }> = [];

	const ctx = {
		mode: "tui",
		hasUI: true,
		model: { provider, id: modelId },
		ui: {
			theme: {
				fg(color: string, text: string) {
					return `<${color}>${text}</${color}>`;
				},
			},
			setStatus(key: string, value: string | undefined) {
				statuses.set(key, value);
			},
			notify(text: string, level: string) {
				notifications.push({ text, level });
			},
		},
	};

	return { ctx: ctx as any, statuses, notifications };
}

test("probeLocalModel succeeds with env apiKey and checks loaded model ID", async () => {
	await withTempModelsJson(
		{
			"local-vllm": {
				baseUrl: "http://127.0.0.1:8000/v1",
				apiKey: "TEST_LOCAL_KEY",
			},
		},
		async (modelsFile) => {
			let capturedHeaders: Record<string, string> = {};
			let capturedUrl = "";
			const transport: HttpGetTransport = async (url, options) => {
				capturedUrl = url;
				capturedHeaders = options.headers;
				return {
					status: 200,
					body: JSON.stringify({ data: [{ id: "deepseek-v4.1-flash" }] }),
				};
			};

			const result = await probeLocalModel(DEFAULT_LOCAL_MODEL_SPEC, {
				modelsFile,
				env: { TEST_LOCAL_KEY: "secret-token" },
				transport,
			});

			assert.equal(result.ok, true);
			assert.equal(capturedUrl, "http://127.0.0.1:8000/v1/models");
			assert.equal(capturedHeaders.Authorization, "Bearer secret-token");
			assert.match(formatLocalModelSummary(result), /available \(loaded: deepseek-v4\.1-flash\)/);
		},
	);
});

test("probeLocalModel reports missing model, connection refused, HTTP 503, and command apiKey", async () => {
	await withTempModelsJson(
		{
			"local-vllm": { baseUrl: "http://127.0.0.1:8000/v1" },
			"cmd-provider": { baseUrl: "http://127.0.0.1:8000/v1", apiKey: "!echo secret" },
		},
		async (modelsFile) => {
			const wrongModel = await probeLocalModel(DEFAULT_LOCAL_MODEL_SPEC, {
				modelsFile,
				transport: async () => ({ status: 200, body: JSON.stringify({ data: [{ id: "qwen-3" }] }) }),
			});
			assert.equal(wrongModel.ok, false);
			assert.match(wrongModel.reason, /not loaded.*qwen-3/);

			const refused = await probeLocalModel(DEFAULT_LOCAL_MODEL_SPEC, {
				modelsFile,
				transport: async () => {
					const err = new Error("connect ECONNREFUSED") as NodeJS.ErrnoException;
					err.code = "ECONNREFUSED";
					throw err;
				},
			});
			assert.equal(refused.ok, false);
			assert.equal(refused.reason, "connection refused");

			const unready = await probeLocalModel(DEFAULT_LOCAL_MODEL_SPEC, {
				modelsFile,
				transport: async () => ({ status: 503, body: "loading" }),
			});
			assert.equal(unready.ok, false);
			assert.equal(unready.reason, "HTTP 503 from /models");

			const cmdKey = await probeLocalModel("cmd-provider/foo", { modelsFile });
			assert.equal(cmdKey.ok, false);
			assert.match(cmdKey.reason, /command-based apiKey/);
		},
	);
});

test("default refresh interval is 3 minutes and offline state stays hidden on cloud model", async () => {
	assert.equal(DEFAULT_REFRESH_INTERVAL_MS, 180_000);

	const { pi, emit } = makeFakePi();
	const { ctx, statuses, notifications } = makeFakeCtx("openai-codex", "gpt-6.3-astra");

	const offlineResult: LocalModelProbeResult = {
		ok: false,
		spec: DEFAULT_LOCAL_MODEL_SPEC,
		provider: "local-vllm",
		modelId: "deepseek-v4.1-flash",
		reason: "connection refused",
		availableModels: [],
	};
	const onlineResult: LocalModelProbeResult = {
		ok: true,
		spec: DEFAULT_LOCAL_MODEL_SPEC,
		provider: "local-vllm",
		modelId: "deepseek-v4.1-flash",
		reason: "available",
		availableModels: ["deepseek-v4.1-flash"],
	};

	let currentResult = offlineResult;
	const controller = registerLocalModelStatus(pi, {
		intervalMs: 0,
		probe: async () => currentResult,
	});

	emit("session_start", {}, ctx);
	await new Promise((r) => setTimeout(r, 10));
	assert.equal(statuses.get(LOCAL_MODEL_STATUS_KEY), undefined);
	assert.equal(notifications.length, 0);

	// Local model comes online -> subtle indicator appears silently
	currentResult = onlineResult;
	await controller.refresh(ctx);
	assert.equal(statuses.get(LOCAL_MODEL_STATUS_KEY), "<success>●</success> <dim>local</dim>");
	assert.equal(notifications.length, 0);

	// Local model goes offline while still on cloud model -> disappears silently
	currentResult = offlineResult;
	await controller.refresh(ctx);
	assert.equal(statuses.get(LOCAL_MODEL_STATUS_KEY), undefined);
	assert.equal(notifications.length, 0);

	emit("session_shutdown", {}, ctx);
});

test("active local model shows offline warning, warns once on drop, and /local notifies", async () => {
	const { pi, emit, runCommand } = makeFakePi();
	const { ctx, statuses, notifications } = makeFakeCtx("local-vllm", "deepseek-v4.1-flash");

	let ok = true;
	const controller = registerLocalModelStatus(pi, {
		intervalMs: 0,
		probe: async () => ({
			ok,
			spec: DEFAULT_LOCAL_MODEL_SPEC,
			provider: "local-vllm",
			modelId: "deepseek-v4.1-flash",
			reason: ok ? "available" : "connection refused",
			availableModels: ok ? ["deepseek-v4.1-flash"] : [],
		}),
	});

	emit("session_start", {}, ctx);
	await new Promise((r) => setTimeout(r, 10));
	assert.equal(statuses.get(LOCAL_MODEL_STATUS_KEY), "<success>●</success> <dim>local</dim>");
	assert.equal(notifications.length, 0);

	// Drops while actively using local-vllm -> warning badge + one-time warning toast
	ok = false;
	await controller.refresh(ctx);
	assert.equal(statuses.get(LOCAL_MODEL_STATUS_KEY), "<warning>× offline</warning>");
	assert.equal(notifications.length, 1);
	assert.equal(notifications[0].level, "warning");
	assert.match(notifications[0].text, /went offline/);

	// Repeated background failure does not spam notifications
	await controller.refresh(ctx);
	assert.equal(notifications.length, 1);

	// Switching away to cloud model hides the offline warning immediately
	ctx.model = { provider: "openai-codex", id: "gpt-6.3-astra" };
	emit(
		"model_select",
		{
			model: ctx.model,
			previousModel: { provider: "local-vllm", id: "deepseek-v4.1-flash" },
		},
		ctx,
	);
	assert.equal(statuses.get(LOCAL_MODEL_STATUS_KEY), undefined);
	await new Promise((r) => setTimeout(r, 10));

	// Manual /local command triggers probe and reports via notify
	ok = true;
	await runCommand(LOCAL_MODEL_COMMAND, ctx);
	assert.equal(statuses.get(LOCAL_MODEL_STATUS_KEY), "<success>●</success> <dim>local</dim>");
	assert.equal(notifications.length, 2);
	assert.equal(notifications[1].level, "info");
	assert.match(notifications[1].text, /available/);

	emit("session_shutdown", {}, ctx);
	assert.equal(statuses.get(LOCAL_MODEL_STATUS_KEY), undefined);
});
