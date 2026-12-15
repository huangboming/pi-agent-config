# local-model-status

Lightweight Pi extension that surfaces `local-vllm/deepseek-v4.1-flash` availability in the TUI without cluttering the footer when offline.

## Behavior

- Reads the `local-vllm` endpoint (`baseUrl`, optional `apiKey` literal or env var name, optional `headers`) from Pi's local `models.json` (`PI_CODING_AGENT_DIR/models.json` or `~/.pi/agent/models.json`).
- Probes `<baseUrl>/models` with a 2-second timeout on `session_start`, every 3 minutes in the background, when switching to or from `local-vllm`, and on `/local`.
- Publishes the `"local-model"` extension status (rendered by `precision-cockpit`):
  - **Available (any active model):** `● local`
  - **Unavailable while on a non-local model:** hidden (zero visual noise)
  - **Unavailable while on `local-vllm`:** `× offline` (plus a one-time warning notification if the active local model drops from online to offline)
- `/local` runs an immediate probe and displays availability, loaded models, or the unavailability reason via `ctx.ui.notify`.
