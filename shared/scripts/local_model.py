#!/usr/bin/env python3
"""Shared local-model configuration lookup, health probe, and fallback resolver.

Reads Pi's local models.json (respecting PI_CODING_AGENT_DIR) without storing
host addresses or credentials in the repository.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import ipaddress
import json
import os
from pathlib import Path
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import ProxyHandler, Request, build_opener as urllib_build_opener


@dataclass(frozen=True)
class EndpointConfig:
    spec: str
    provider: str
    model_id: str
    base_url: str
    api_key: str | None = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ProbeResult:
    ok: bool
    spec: str
    provider: str
    model_id: str
    base_url: str | None
    reason: str
    available_models: list[str] = field(default_factory=list)


def default_models_file() -> Path:
    agent_dir = os.environ.get("PI_CODING_AGENT_DIR")
    if agent_dir:
        return Path(agent_dir).expanduser() / "models.json"
    return Path.home() / ".pi" / "agent" / "models.json"


def parse_model_spec(spec: str) -> tuple[str, str]:
    spec = spec.strip()
    if "/" not in spec:
        raise ValueError(f"invalid model spec (expected provider/model): {spec!r}")
    provider, model_id = spec.split("/", 1)
    if not provider or not model_id or any(ch.isspace() for ch in spec):
        raise ValueError(f"invalid model spec (expected provider/model): {spec!r}")
    return provider, model_id


def _resolve_secret(raw: Any, label: str) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError(f"invalid {label} type in models.json")
    value = raw.strip()
    if not value:
        return None
    if value.startswith("!"):
        raise ValueError(f"command-based {label} is not supported by local_model probe")
    if value in os.environ:
        env_val = os.environ[value].strip()
        return env_val or None
    return value


def load_endpoint(
    spec: str,
    *,
    models_file: Path | None = None,
) -> EndpointConfig:
    provider, model_id = parse_model_spec(spec)
    path = models_file if models_file is not None else default_models_file()
    if not path.is_file():
        raise LookupError(f"models.json not found ({path})")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise LookupError(f"failed to read models.json ({exc})") from exc
    if not isinstance(data, dict):
        raise LookupError("models.json root must be a JSON object")

    providers = data.get("providers")
    if not isinstance(providers, dict) or provider not in providers:
        raise LookupError(f"provider '{provider}' not configured in models.json")

    provider_cfg = providers[provider]
    if not isinstance(provider_cfg, dict):
        raise LookupError(f"provider '{provider}' entry must be a JSON object")

    raw_base_url = provider_cfg.get("baseUrl")
    if not isinstance(raw_base_url, str) or not raw_base_url.strip():
        raise LookupError(f"provider '{provider}' has no baseUrl")
    base_url = raw_base_url.strip().rstrip("/")

    api_key = _resolve_secret(provider_cfg.get("apiKey"), "apiKey")

    headers: dict[str, str] = {}
    raw_headers = provider_cfg.get("headers")
    if isinstance(raw_headers, dict):
        for k, v in raw_headers.items():
            if isinstance(k, str) and k.strip():
                resolved = _resolve_secret(v, f"header '{k}'")
                if resolved is not None:
                    headers[k.strip()] = resolved

    return EndpointConfig(
        spec=spec,
        provider=provider,
        model_id=model_id,
        base_url=base_url,
        api_key=api_key,
        headers=headers,
    )


def is_local_or_private_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return addr.is_loopback or addr.is_private or addr.is_link_local


def build_opener(url: str):
    # Bypass system/TUN HTTP proxies for loopback and LAN endpoints.
    if is_local_or_private_url(url):
        return urllib_build_opener(ProxyHandler({}))
    return urllib_build_opener()


def build_auth_headers(endpoint: EndpointConfig) -> dict[str, str]:
    headers = dict(endpoint.headers)
    if endpoint.api_key and not any(k.lower() == "authorization" for k in headers):
        headers["Authorization"] = f"Bearer {endpoint.api_key}"
    return headers


def models_endpoint_url(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/models"):
        return clean
    return f"{clean}/models"


def chat_completions_url(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/chat/completions"):
        return clean
    return f"{clean}/chat/completions"


def _describe_url_error(exc: Exception, timeout: float) -> str:
    if isinstance(exc, TimeoutError):
        return f"timeout ({timeout:g}s)"
    if isinstance(exc, URLError):
        reason = exc.reason
        if isinstance(reason, TimeoutError):
            return f"timeout ({timeout:g}s)"
        if isinstance(reason, ConnectionRefusedError):
            return "connection refused"
        text = str(reason).strip()
        if "timed out" in text.lower():
            return f"timeout ({timeout:g}s)"
        if "connection refused" in text.lower():
            return "connection refused"
        return f"network error ({text or type(reason).__name__})"
    return f"request error ({exc})"


def probe_model(
    spec: str,
    *,
    timeout: float = 2.0,
    models_file: Path | None = None,
) -> ProbeResult:
    try:
        provider, model_id = parse_model_spec(spec)
    except ValueError as exc:
        return ProbeResult(
            ok=False,
            spec=spec,
            provider="",
            model_id="",
            base_url=None,
            reason=str(exc),
        )

    try:
        endpoint = load_endpoint(spec, models_file=models_file)
    except (LookupError, ValueError) as exc:
        return ProbeResult(
            ok=False,
            spec=spec,
            provider=provider,
            model_id=model_id,
            base_url=None,
            reason=str(exc),
        )

    url = models_endpoint_url(endpoint.base_url)
    headers = build_auth_headers(endpoint)
    headers.setdefault("Accept", "application/json")
    request = Request(url, headers=headers, method="GET")
    opener = build_opener(url)

    try:
        with opener.open(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            body = response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        code = exc.code
        exc.close()
        return ProbeResult(
            ok=False,
            spec=spec,
            provider=provider,
            model_id=model_id,
            base_url=endpoint.base_url,
            reason=f"HTTP {code} from /models",
        )
    except (URLError, TimeoutError, OSError) as exc:
        return ProbeResult(
            ok=False,
            spec=spec,
            provider=provider,
            model_id=model_id,
            base_url=endpoint.base_url,
            reason=_describe_url_error(exc, timeout),
        )

    if status < 200 or status >= 300:
        return ProbeResult(
            ok=False,
            spec=spec,
            provider=provider,
            model_id=model_id,
            base_url=endpoint.base_url,
            reason=f"HTTP {status} from /models",
        )

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return ProbeResult(
            ok=False,
            spec=spec,
            provider=provider,
            model_id=model_id,
            base_url=endpoint.base_url,
            reason="invalid JSON from /models",
        )

    items = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        return ProbeResult(
            ok=False,
            spec=spec,
            provider=provider,
            model_id=model_id,
            base_url=endpoint.base_url,
            reason="unexpected /models response shape",
        )

    available = [
        item["id"]
        for item in items
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]
    ]
    if model_id not in available:
        listed = ", ".join(available[:5]) if available else "none"
        return ProbeResult(
            ok=False,
            spec=spec,
            provider=provider,
            model_id=model_id,
            base_url=endpoint.base_url,
            reason=f"model '{model_id}' not loaded (available: {listed})",
            available_models=available,
        )

    return ProbeResult(
        ok=True,
        spec=spec,
        provider=provider,
        model_id=model_id,
        base_url=endpoint.base_url,
        reason="available",
        available_models=available,
    )


def resolve_model(
    preferred: str,
    *,
    fallback: str | None = None,
    timeout: float = 2.0,
    models_file: Path | None = None,
) -> dict[str, Any]:
    probe = probe_model(preferred, timeout=timeout, models_file=models_file)
    if probe.ok:
        return {
            "selected": preferred,
            "preferred": preferred,
            "fallback": fallback,
            "fallback_used": False,
            "available": True,
            "reason": probe.reason,
        }
    if fallback:
        return {
            "selected": fallback,
            "preferred": preferred,
            "fallback": fallback,
            "fallback_used": True,
            "available": False,
            "reason": probe.reason,
        }
    return {
        "selected": None,
        "preferred": preferred,
        "fallback": None,
        "fallback_used": False,
        "available": False,
        "reason": probe.reason,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Probe local OpenAI-compatible models configured in Pi's models.json."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    probe_p = sub.add_parser("probe", help="Check whether a local model is currently reachable.")
    probe_p.add_argument("--model", required=True, help="provider/model identifier")
    probe_p.add_argument("--timeout", type=float, default=2.0, help="HTTP timeout in seconds (default: 2.0)")
    probe_p.add_argument("--models-file", type=Path, default=None, help="Override models.json path")
    probe_p.add_argument("--json", action="store_true", help="Print structured JSON output")

    resolve_p = sub.add_parser("resolve", help="Select preferred local model or fall back if unavailable.")
    resolve_p.add_argument("--preferred", required=True, help="Preferred provider/model identifier")
    resolve_p.add_argument("--fallback", default=None, help="Fallback provider/model identifier")
    resolve_p.add_argument("--timeout", type=float, default=2.0, help="HTTP timeout in seconds (default: 2.0)")
    resolve_p.add_argument("--models-file", type=Path, default=None, help="Override models.json path")
    resolve_p.add_argument("--json", action="store_true", help="Print structured JSON output")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    if args.command == "probe":
        result = probe_model(args.model, timeout=args.timeout, models_file=args.models_file)
        if args.json:
            print(json.dumps(asdict(result), ensure_ascii=False))
        else:
            status = "available" if result.ok else "unavailable"
            print(f"{result.spec}: {status} ({result.reason})")
        return 0 if result.ok else 1

    resolved = resolve_model(
        args.preferred,
        fallback=args.fallback,
        timeout=args.timeout,
        models_file=args.models_file,
    )
    if args.json:
        print(json.dumps(resolved, ensure_ascii=False))
    else:
        if resolved["available"]:
            print(f"selected={resolved['selected']} (available)")
        elif resolved["fallback_used"]:
            print(
                f"selected={resolved['selected']} "
                f"(fallback from {resolved['preferred']}: {resolved['reason']})"
            )
        else:
            print(f"unavailable: {resolved['preferred']} ({resolved['reason']})", file=sys.stderr)
    return 0 if resolved["selected"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
