#!/usr/bin/env node
/**
 * Create a least-privilege Vikunja MCP API token for a Bot User and store it
 * in the local 0600 credential file referenced by shared/mcp/vikunja.json.
 */
import { chmodSync, lstatSync, mkdirSync, readFileSync, realpathSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { stdin, stdout, stderr } from "node:process";
import readline from "node:readline/promises";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(SCRIPT_DIR, "..");
const DEFAULT_MCP_DECLARATION = path.join(REPO_ROOT, "shared", "mcp", "vikunja.json");
const CREDENTIAL_SUBDIR = path.join(".config", "agent-environment", "credentials");

const DEFAULT_TITLE = "agent-mcp-minimal";
const DEFAULT_EXPIRES_DAYS = 365;

export const ALLOWED_ROUTE_SIGNATURES = new Set([
  // Projects & Kanban views (read-only) + moving a task across buckets
  "GET /projects",
  "GET /projects/{}",
  "GET /projects/{}/tasks",
  "GET /projects/{}/views",
  "GET /projects/{}/views/{}",
  "GET /projects/{}/views/{}/tasks",
  "GET /projects/{}/views/{}/buckets",
  "GET /projects/{}/views/{}/buckets/tasks",
  "PUT /projects/{}/views/{}/buckets/{}/tasks",
  "POST /projects/{}/views/{}/buckets/{}/tasks",
  // Tasks: read, create, update (no DELETE)
  "GET /tasks",
  "GET /tasks/{}",
  "POST /projects/{}/tasks",
  "PUT /projects/{}/tasks",
  "PUT /tasks/{}",
  "PATCH /tasks/{}",
  "POST /tasks/{}",
  // Labels: read & create (no update/delete on label definitions)
  "GET /labels",
  "GET /labels/{}",
  "POST /labels",
  "PUT /labels",
  // Task-label links: read, attach, detach (detach is required to remove `refined`)
  "GET /tasks/{}/labels",
  "POST /tasks/{}/labels",
  "PUT /tasks/{}/labels",
  "DELETE /tasks/{}/labels/{}",
  // Comments: read & append-only create (no update/delete)
  "GET /tasks/{}/comments",
  "GET /tasks/{}/comments/{}",
  "POST /tasks/{}/comments",
  "PUT /tasks/{}/comments",
]);

export function loadMcpDefaults(mcpPath = DEFAULT_MCP_DECLARATION, homeDir = os.homedir()) {
  const raw = JSON.parse(readFileSync(mcpPath, "utf8"));
  if (typeof raw?.url !== "string" || !raw.url) {
    throw new Error(`Missing url in ${mcpPath}`);
  }
  const baseUrl = new URL(raw.url).origin;
  const credentialName = raw?.headers?.Authorization?.credential;
  const outputPath =
    typeof credentialName === "string" && credentialName
      ? path.join(homeDir, CREDENTIAL_SUBDIR, credentialName)
      : null;
  return { baseUrl, credentialName: credentialName ?? null, outputPath };
}

export function normalizeRoutePath(routePath) {
  return String(routePath || "")
    .replace(/^\/api\/v[12](?=\/|$)/, "")
    .replace(/(:[^/]+|\{[^}]+\})/g, "{}")
    .replace(/\/+$/, "");
}

export function selectMinimalPermissions(routes) {
  if (!routes || typeof routes !== "object" || Array.isArray(routes)) {
    throw new Error("Invalid /api/v2/routes response: expected an object");
  }

  const permissions = {};
  const matched = [];

  for (const [group, actions] of Object.entries(routes)) {
    if (!actions || typeof actions !== "object") continue;
    for (const [action, detail] of Object.entries(actions)) {
      if (!detail || typeof detail !== "object") continue;
      const method = String(detail.method || "").toUpperCase();
      const normPath = normalizeRoutePath(detail.path);
      const signature = `${method} ${normPath}`;
      const isMcp = group === "mcp" || normPath === "/mcp";
      if (isMcp || ALLOWED_ROUTE_SIGNATURES.has(signature)) {
        (permissions[group] ??= []).push(action);
        matched.push({ group, action, signature });
      }
    }
  }

  const missing = [];
  if (!matched.some((m) => m.group === "mcp" || m.signature.endsWith(" /mcp"))) {
    missing.push("mcp access");
  }
  if (!matched.some((m) => m.signature === "GET /projects")) {
    missing.push("GET /projects");
  }
  if (!matched.some((m) => m.signature.endsWith(" /projects/{}/views/{}/buckets/{}/tasks"))) {
    missing.push("task bucket update");
  }
  if (
    !matched.some(
      (m) =>
        m.signature === "POST /tasks/{}/comments" ||
        m.signature === "PUT /tasks/{}/comments",
    )
  ) {
    missing.push("task comments create");
  }
  if (missing.length > 0) {
    throw new Error(`Required routes were not matched in /api/v2/routes: ${missing.join(", ")}`);
  }

  return { permissions, matched };
}

export function selectBot(bots, requestedUsername) {
  if (!Array.isArray(bots) || bots.length === 0) {
    throw new Error("No bot users found for this account. Create one in Vikunja Settings first.");
  }
  if (requestedUsername) {
    const found = bots.find((b) => b.username === requestedUsername);
    if (!found) {
      const available = bots.map((b) => b.username).join(", ");
      throw new Error(`Bot "${requestedUsername}" not found. Available bots: ${available}`);
    }
    return found;
  }
  if (bots.length === 1) {
    return bots[0];
  }
  const available = bots.map((b) => `${b.username} (id=${b.id})`).join(", ");
  throw new Error(`Multiple bots found (${available}). Re-run with --bot <username>.`);
}

export function parseExpiresDays(rawValue) {
  const days = Number(rawValue);
  if (!Number.isInteger(days) || days <= 0) {
    throw new Error(`--expires-days must be a positive integer, got: ${rawValue}`);
  }
  return days;
}

export function writeCredentialFile(filePath, token) {
  const cleaned = String(token ?? "").replace(/\r?\n$/, "");
  if (!cleaned || /[\r\n]/.test(cleaned)) {
    throw new Error("Refusing to write empty or multiline token");
  }

  const dir = path.dirname(filePath);
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  const dirStat = lstatSync(dir);
  if (dirStat.isSymbolicLink() || !dirStat.isDirectory()) {
    throw new Error(`Credential directory must be a real directory: ${dir}`);
  }
  chmodSync(dir, 0o700);

  try {
    const targetStat = lstatSync(filePath);
    if (targetStat.isSymbolicLink() || !targetStat.isFile()) {
      throw new Error(`Refusing to overwrite non-regular file or symlink: ${filePath}`);
    }
  } catch (err) {
    if (err?.code !== "ENOENT") throw err;
  }

  const tmpPath = path.join(dir, `.${path.basename(filePath)}.tmp.${process.pid}.${Date.now()}`);
  try {
    writeFileSync(tmpPath, `${cleaned}\n`, { encoding: "utf8", mode: 0o600, flag: "wx" });
    chmodSync(tmpPath, 0o600);
    renameSync(tmpPath, filePath);
  } catch (err) {
    try {
      unlinkSync(tmpPath);
    } catch {
      // Ignore cleanup failure when surfacing the primary error.
    }
    throw err;
  }
}

async function apiRequest(fetchImpl, baseUrl, apiPath, { jwt, method = "GET", body } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (jwt) {
    headers.Authorization = `Bearer ${jwt}`;
  }
  const res = await fetchImpl(new URL(apiPath, baseUrl), {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  return { ok: res.ok, status: res.status, data, rawText: text };
}

async function promptLine(promptText) {
  const rl = readline.createInterface({ input: stdin, output: stderr });
  try {
    return (await rl.question(promptText)).trim();
  } finally {
    rl.close();
  }
}

async function promptHidden(promptText) {
  if (!stdin.isTTY) {
    throw new Error(`Interactive TTY required for prompt: ${promptText.trim()}`);
  }
  stderr.write(promptText);
  return await new Promise((resolve, reject) => {
    let value = "";
    const wasRaw = Boolean(stdin.isRaw);
    stdin.setRawMode(true);
    stdin.resume();
    stdin.setEncoding("utf8");

    const cleanup = () => {
      stdin.off("data", onData);
      stdin.setRawMode(wasRaw);
      stdin.pause();
    };

    const onData = (chunk) => {
      for (const ch of chunk) {
        if (ch === "\u0003") {
          cleanup();
          stderr.write("\n");
          reject(new Error("Aborted by user"));
          return;
        }
        if (ch === "\r" || ch === "\n") {
          cleanup();
          stderr.write("\n");
          resolve(value.trim());
          return;
        }
        if (ch === "\u007f" || ch === "\b") {
          value = value.slice(0, -1);
          continue;
        }
        if (ch >= " ") {
          value += ch;
        }
      }
    };

    stdin.on("data", onData);
  });
}

async function readStdinAll() {
  const chunks = [];
  for await (const chunk of stdin) {
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString("utf8").trim();
}

export async function authenticate({
  fetchImpl = fetch,
  baseUrl,
  jwt,
  jwtFromStdin = false,
  promptJwt = false,
  username,
  promptLineFn = promptLine,
  promptHiddenFn = promptHidden,
  readStdinFn = readStdinAll,
}) {
  if (jwt) return jwt.trim();
  if (jwtFromStdin) {
    const token = (await readStdinFn()).trim();
    if (!token) throw new Error("Empty JWT received on stdin");
    return token;
  }
  if (promptJwt) {
    const token = await promptHiddenFn("Owner JWT: ");
    if (!token) throw new Error("JWT cannot be empty");
    return token;
  }

  const user = username || (await promptLineFn("Vikunja owner username: "));
  if (!user) throw new Error("Username cannot be empty");
  const password = await promptHiddenFn("Vikunja owner password: ");
  if (!password) throw new Error("Password cannot be empty");

  let login = await apiRequest(fetchImpl, baseUrl, "/api/v1/login", {
    method: "POST",
    body: { username: user, password },
  });

  if (login.status === 412) {
    const totp = await promptLineFn("TOTP passcode: ");
    if (!totp) throw new Error("TOTP passcode is required");
    login = await apiRequest(fetchImpl, baseUrl, "/api/v1/login", {
      method: "POST",
      body: { username: user, password, totp_passcode: totp },
    });
  }

  if (!login.ok || !login.data?.token) {
    throw new Error(`Login failed (${login.status}): ${login.data?.message || login.data?.detail || login.rawText}`);
  }
  return login.data.token;
}

export async function createVikunjaBotToken({
  fetchImpl = fetch,
  baseUrl,
  jwt,
  botUsername = null,
  title = DEFAULT_TITLE,
  expiresDays = DEFAULT_EXPIRES_DAYS,
  dryRun = false,
  now = () => new Date(),
}) {
  const botsRes = await apiRequest(fetchImpl, baseUrl, "/api/v2/user/bots", { jwt });
  if (!botsRes.ok) {
    throw new Error(`Failed to list bots (${botsRes.status}): ${botsRes.rawText}`);
  }
  const bots = Array.isArray(botsRes.data) ? botsRes.data : (botsRes.data?.items || []);
  const bot = selectBot(bots, botUsername);

  const routesRes = await apiRequest(fetchImpl, baseUrl, "/api/v2/routes", { jwt });
  if (!routesRes.ok) {
    throw new Error(`Failed to list routes (${routesRes.status}): ${routesRes.rawText}`);
  }
  const { permissions, matched } = selectMinimalPermissions(routesRes.data);
  const expiresAt = new Date(now().getTime() + expiresDays * 86400 * 1000).toISOString();

  if (dryRun) {
    return { dryRun: true, bot, title, expiresAt, permissions, matched, created: null };
  }

  const createdRes = await apiRequest(fetchImpl, baseUrl, "/api/v2/tokens", {
    jwt,
    method: "POST",
    body: {
      owner_id: bot.id,
      title,
      expires_at: expiresAt,
      permissions,
    },
  });
  if (!createdRes.ok || !createdRes.data?.token) {
    throw new Error(`Failed to create token (${createdRes.status}): ${createdRes.rawText}`);
  }

  return { dryRun: false, bot, title, expiresAt, permissions, matched, created: createdRes.data };
}

function usage() {
  return `Usage: ./scripts/create-vikunja-bot-token.mjs [options]

Create a least-privilege Vikunja MCP API token for a Bot User and save it to
the local 0600 credential file declared in shared/mcp/vikunja.json.

Options:
  --bot <username>      Target bot username (auto-selected when only one exists)
  --title <name>        Token title (default: ${DEFAULT_TITLE})
  --expires-days <n>    Validity in days (default: ${DEFAULT_EXPIRES_DAYS})
  --base-url <url>      Vikunja base URL (default: from shared/mcp/vikunja.json)
  --username <name>     Owner username for /api/v1/login (prompted if omitted)
  --jwt                 Prompt (hidden) for owner JWT instead of password login
  --jwt-stdin           Read owner JWT from stdin (also honors VIKUNJA_JWT env)
  --output <path>       Credential file path (default: ~/.config/agent-environment/credentials/<name>)
  --no-write            Do not write credential file; print token to stdout instead
  --dry-run             Resolve bot and permissions without creating a token
  -h, --help            Show this help message
`;
}

async function main() {
  const { values } = parseArgs({
    options: {
      bot: { type: "string" },
      title: { type: "string", default: DEFAULT_TITLE },
      "expires-days": { type: "string", default: String(DEFAULT_EXPIRES_DAYS) },
      "base-url": { type: "string" },
      username: { type: "string" },
      jwt: { type: "boolean", default: false },
      "jwt-stdin": { type: "boolean", default: false },
      output: { type: "string" },
      "no-write": { type: "boolean", default: false },
      "dry-run": { type: "boolean", default: false },
      help: { type: "boolean", short: "h", default: false },
    },
    allowPositionals: false,
  });

  if (values.help) {
    stdout.write(usage());
    return;
  }

  const defaults = loadMcpDefaults();
  const baseUrl = (values["base-url"] || defaults.baseUrl).replace(/\/+$/, "");
  const expiresDays = parseExpiresDays(values["expires-days"]);
  const outputPath = values.output ? path.resolve(values.output) : defaults.outputPath;

  if (!values["no-write"] && !values["dry-run"] && !outputPath) {
    throw new Error("Could not derive credential output path; pass --output <path> or --no-write.");
  }

  const jwt = await authenticate({
    baseUrl,
    jwt: process.env.VIKUNJA_JWT,
    jwtFromStdin: values["jwt-stdin"],
    promptJwt: values.jwt,
    username: values.username,
  });

  const result = await createVikunjaBotToken({
    baseUrl,
    jwt,
    botUsername: values.bot ?? null,
    title: values.title,
    expiresDays,
    dryRun: values["dry-run"],
  });

  if (result.dryRun) {
    stdout.write(
      JSON.stringify(
        {
          dry_run: true,
          base_url: baseUrl,
          bot: { id: result.bot.id, username: result.bot.username },
          title: result.title,
          expires_at: result.expiresAt,
          output_path: values["no-write"] ? null : outputPath,
          permissions: result.permissions,
        },
        null,
        2,
      ) + "\n",
    );
    return;
  }

  if (values["no-write"]) {
    stdout.write(`${result.created.token}\n`);
    stderr.write(
      `Created token #${result.created.id} for ${result.bot.username} (expires ${result.expiresAt}).\n`,
    );
    return;
  }

  writeCredentialFile(outputPath, result.created.token);
  stdout.write(
    `Created token #${result.created.id} for ${result.bot.username} (id=${result.bot.id}, expires ${result.expiresAt}).\n` +
      `Saved 0600 credential to ${outputPath}\n` +
      `Next: run ./scripts/setup.sh --harness agy and restart agy (Pi reads the file dynamically).\n`,
  );
}

const isDirectExecution = (() => {
  if (!process.argv[1]) return false;
  try {
    return realpathSync(fileURLToPath(import.meta.url)) === realpathSync(process.argv[1]);
  } catch {
    return false;
  }
})();

if (isDirectExecution) {
  main().catch((err) => {
    stderr.write(`Error: ${err.message}\n`);
    process.exitCode = 1;
  });
}
