import { existsSync, readFileSync } from "node:fs";
import http from "node:http";
import https from "node:https";
import { homedir } from "node:os";
import { join } from "node:path";

export const DEFAULT_LOCAL_MODEL_SPEC = "local-vllm/deepseek-v4.1-flash";
export const DEFAULT_PROBE_TIMEOUT_MS = 2_000;

export type LocalEndpointConfig = {
	spec: string;
	provider: string;
	modelId: string;
	baseUrl: string;
	apiKey?: string;
	headers: Record<string, string>;
};

export type LocalModelProbeResult = {
	ok: boolean;
	spec: string;
	provider: string;
	modelId: string;
	baseUrl?: string;
	reason: string;
	availableModels: string[];
};

export type HttpGetResponse = {
	status: number;
	body: string;
};

export type HttpGetTransport = (
	url: string,
	options: {
		headers: Record<string, string>;
		timeoutMs: number;
		signal?: AbortSignal;
	},
) => Promise<HttpGetResponse>;

export type ProbeOptions = {
	modelsFile?: string;
	timeoutMs?: number;
	signal?: AbortSignal;
	env?: NodeJS.ProcessEnv;
	transport?: HttpGetTransport;
};

export function defaultModelsFile(env: NodeJS.ProcessEnv = process.env): string {
	const agentDir = env.PI_CODING_AGENT_DIR?.trim();
	if (agentDir) {
		return join(agentDir, "models.json");
	}
	return join(homedir(), ".pi", "agent", "models.json");
}

export function parseModelSpec(spec: string): { provider: string; modelId: string } {
	const trimmed = spec.trim();
	const slash = trimmed.indexOf("/");
	if (slash <= 0 || slash === trimmed.length - 1 || /\s/.test(trimmed)) {
		throw new Error(`invalid model spec (expected provider/model): ${spec}`);
	}
	return {
		provider: trimmed.slice(0, slash),
		modelId: trimmed.slice(slash + 1),
	};
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null && !Array.isArray(value);
}

function resolveSecret(raw: unknown, label: string, env: NodeJS.ProcessEnv): string | undefined {
	if (raw === undefined || raw === null) return undefined;
	if (typeof raw !== "string") {
		throw new Error(`invalid ${label} type in models.json`);
	}
	const trimmed = raw.trim();
	if (!trimmed) return undefined;
	if (trimmed.startsWith("!")) {
		throw new Error(`command-based ${label} is not supported by local-model-status`);
	}
	if (Object.prototype.hasOwnProperty.call(env, trimmed)) {
		const envVal = env[trimmed]?.trim();
		return envVal || undefined;
	}
	return trimmed;
}

export function loadLocalEndpoint(
	spec: string,
	options: Pick<ProbeOptions, "modelsFile" | "env"> = {},
): LocalEndpointConfig {
	const { provider, modelId } = parseModelSpec(spec);
	const env = options.env ?? process.env;
	const modelsFile = options.modelsFile ?? defaultModelsFile(env);

	if (!existsSync(modelsFile)) {
		throw new Error(`models.json not found (${modelsFile})`);
	}

	let parsed: unknown;
	try {
		parsed = JSON.parse(readFileSync(modelsFile, "utf-8"));
	} catch (error) {
		const message = error instanceof Error ? error.message : String(error);
		throw new Error(`failed to read models.json (${message})`);
	}

	if (!isRecord(parsed)) {
		throw new Error("models.json root must be a JSON object");
	}
	const providers = parsed.providers;
	if (!isRecord(providers) || !(provider in providers)) {
		throw new Error(`provider '${provider}' not configured in models.json`);
	}
	const providerCfg = providers[provider];
	if (!isRecord(providerCfg)) {
		throw new Error(`provider '${provider}' entry must be a JSON object`);
	}
	if (typeof providerCfg.baseUrl !== "string" || !providerCfg.baseUrl.trim()) {
		throw new Error(`provider '${provider}' has no baseUrl`);
	}

	const baseUrl = providerCfg.baseUrl.trim().replace(/\/+$/, "");
	const apiKey = resolveSecret(providerCfg.apiKey, "apiKey", env);
	const headers: Record<string, string> = {};
	if (isRecord(providerCfg.headers)) {
		for (const [key, value] of Object.entries(providerCfg.headers)) {
			const cleanKey = key.trim();
			if (!cleanKey) continue;
			const resolved = resolveSecret(value, `header '${cleanKey}'`, env);
			if (resolved !== undefined) {
				headers[cleanKey] = resolved;
			}
		}
	}

	return { spec, provider, modelId, baseUrl, apiKey, headers };
}

export function modelsEndpointUrl(baseUrl: string): string {
	const clean = baseUrl.replace(/\/+$/, "");
	return clean.endsWith("/models") ? clean : `${clean}/models`;
}

export function directHttpGet(
	url: string,
	options: {
		headers: Record<string, string>;
		timeoutMs: number;
		signal?: AbortSignal;
	},
): Promise<HttpGetResponse> {
	return new Promise((resolve, reject) => {
		const parsed = new URL(url);
		const client = parsed.protocol === "https:" ? https : http;
		let settled = false;

		const finish = (fn: () => void) => {
			if (settled) return;
			settled = true;
			cleanup();
			fn();
		};

		const req = client.request(
			parsed,
			{
				method: "GET",
				headers: options.headers,
				timeout: options.timeoutMs,
			},
			(res) => {
				const chunks: Buffer[] = [];
				res.on("data", (chunk: Buffer | string) => {
					chunks.push(typeof chunk === "string" ? Buffer.from(chunk) : chunk);
				});
				res.on("end", () => {
					finish(() =>
						resolve({
							status: res.statusCode ?? 0,
							body: Buffer.concat(chunks).toString("utf-8"),
						}),
					);
				});
				res.on("error", (error) => finish(() => reject(error)));
			},
		);

		const onAbort = () => {
			const abortError = new Error("aborted");
			abortError.name = "AbortError";
			req.destroy(abortError);
		};

		const cleanup = () => {
			options.signal?.removeEventListener("abort", onAbort);
		};

		if (options.signal) {
			if (options.signal.aborted) {
				onAbort();
				return;
			}
			options.signal.addEventListener("abort", onAbort, { once: true });
		}

		req.on("timeout", () => {
			const timeoutError = new Error(`timeout (${options.timeoutMs / 1000}s)`);
			timeoutError.name = "TimeoutError";
			req.destroy(timeoutError);
		});
		req.on("error", (error) => finish(() => reject(error)));
		req.end();
	});
}

function describeRequestError(error: unknown, timeoutMs: number): string {
	if (error instanceof Error) {
		if (error.name === "TimeoutError" || error.message.toLowerCase().includes("timed out")) {
			return `timeout (${timeoutMs / 1000}s)`;
		}
		const code = (error as NodeJS.ErrnoException).code;
		if (code === "ECONNREFUSED" || error.message.toLowerCase().includes("connection refused")) {
			return "connection refused";
		}
		if (code) {
			return `network error (${code})`;
		}
		return `network error (${error.message})`;
	}
	return `request error (${String(error)})`;
}

export async function probeLocalModel(
	spec: string = DEFAULT_LOCAL_MODEL_SPEC,
	options: ProbeOptions = {},
): Promise<LocalModelProbeResult> {
	const timeoutMs = options.timeoutMs ?? DEFAULT_PROBE_TIMEOUT_MS;
	let provider = "";
	let modelId = "";
	try {
		({ provider, modelId } = parseModelSpec(spec));
	} catch (error) {
		return {
			ok: false,
			spec,
			provider,
			modelId,
			reason: error instanceof Error ? error.message : String(error),
			availableModels: [],
		};
	}

	let endpoint: LocalEndpointConfig;
	try {
		endpoint = loadLocalEndpoint(spec, options);
	} catch (error) {
		return {
			ok: false,
			spec,
			provider,
			modelId,
			reason: error instanceof Error ? error.message : String(error),
			availableModels: [],
		};
	}

	const headers: Record<string, string> = {
		Accept: "application/json",
		...endpoint.headers,
	};
	if (endpoint.apiKey && !Object.keys(headers).some((key) => key.toLowerCase() === "authorization")) {
		headers.Authorization = `Bearer ${endpoint.apiKey}`;
	}

	const transport = options.transport ?? directHttpGet;
	let response: HttpGetResponse;
	try {
		response = await transport(modelsEndpointUrl(endpoint.baseUrl), {
			headers,
			timeoutMs,
			signal: options.signal,
		});
	} catch (error) {
		if (options.signal?.aborted || (error instanceof Error && error.name === "AbortError")) {
			throw error;
		}
		return {
			ok: false,
			spec,
			provider,
			modelId,
			baseUrl: endpoint.baseUrl,
			reason: describeRequestError(error, timeoutMs),
			availableModels: [],
		};
	}

	if (response.status < 200 || response.status >= 300) {
		return {
			ok: false,
			spec,
			provider,
			modelId,
			baseUrl: endpoint.baseUrl,
			reason: `HTTP ${response.status} from /models`,
			availableModels: [],
		};
	}

	let payload: unknown;
	try {
		payload = JSON.parse(response.body);
	} catch {
		return {
			ok: false,
			spec,
			provider,
			modelId,
			baseUrl: endpoint.baseUrl,
			reason: "invalid JSON from /models",
			availableModels: [],
		};
	}

	const rawItems = isRecord(payload) ? payload.data : payload;
	if (!Array.isArray(rawItems)) {
		return {
			ok: false,
			spec,
			provider,
			modelId,
			baseUrl: endpoint.baseUrl,
			reason: "unexpected /models response shape",
			availableModels: [],
		};
	}

	const availableModels = rawItems
		.filter((item): item is { id: string } => isRecord(item) && typeof item.id === "string" && item.id.length > 0)
		.map((item) => item.id);

	if (!availableModels.includes(modelId)) {
		const listed = availableModels.length > 0 ? availableModels.slice(0, 5).join(", ") : "none";
		return {
			ok: false,
			spec,
			provider,
			modelId,
			baseUrl: endpoint.baseUrl,
			reason: `model '${modelId}' not loaded (available: ${listed})`,
			availableModels,
		};
	}

	return {
		ok: true,
		spec,
		provider,
		modelId,
		baseUrl: endpoint.baseUrl,
		reason: "available",
		availableModels,
	};
}

export function formatLocalModelSummary(result: LocalModelProbeResult): string {
	if (result.ok) {
		const loaded = result.availableModels.slice(0, 5).join(", ");
		return loaded ? `${result.spec}: available (loaded: ${loaded})` : `${result.spec}: available`;
	}
	return `${result.spec}: unavailable (${result.reason})`;
}
