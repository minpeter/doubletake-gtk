"""Pure data helpers for the Doubletake GTK frontend."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any


def paired_device_ids(credentials_path: Path) -> set[str]:
    """Return device IDs with a complete saved pairing identity.

    Private key material is only length-checked in memory and is never returned.
    """
    try:
        raw = json.loads(credentials_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return set()
    if not isinstance(raw, dict):
        return set()

    paired: set[str] = set()
    for device_id, item in raw.items():
        if not isinstance(device_id, str) or not isinstance(item, dict):
            continue
        try:
            public = base64.b64decode(item.get("ed25519_public", ""), validate=True)
            seed = base64.b64decode(item.get("ed25519_seed", ""), validate=True)
        except (TypeError, ValueError):
            continue
        if item.get("pairing_id") and len(public) == 32 and len(seed) == 32:
            paired.add(device_id)
    return paired


def device_key(device: dict[str, Any]) -> str:
    return str(device.get("device_id") or device.get("ip") or "")


def update_device_cache(
    cache: dict[str, dict[str, Any]], devices: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    updated = {key: dict(value) for key, value in cache.items() if key}
    for device in devices:
        key = device_key(device)
        if not key:
            continue
        updated[key] = {
            "name": str(device.get("name") or device.get("ip") or "AirPlay"),
            "model": str(device.get("model") or "AirPlay"),
            "ip": str(device.get("ip") or ""),
            "port": int(device.get("port") or 7000),
            "device_id": str(device.get("device_id") or ""),
        }
    return updated


def merged_devices(
    discovered: list[dict[str, Any]],
    streams: list[dict[str, Any]],
    paired_ids: set[str],
    cache: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    online_ips = {str(item.get("ip") or "") for item in discovered}
    discovered_keys = {device_key(item) for item in discovered}
    by_ip = {str(item.get("ip") or ""): dict(item) for item in discovered}

    for stream in streams:
        ip = str(stream.get("device_ip") or "")
        if ip and ip not in by_ip:
            by_ip[ip] = {
                "name": str(stream.get("device") or ip),
                "model": "AirPlay",
                "ip": ip,
                "port": 7000,
                "device_id": "",
            }

    # Keep paired devices visible even when they are currently offline.
    for key, item in cache.items():
        if key in paired_ids and item.get("ip") and item["ip"] not in by_ip:
            by_ip[str(item["ip"])] = dict(item)

    stream_by_ip = {
        str(item.get("device_ip") or ""): item for item in streams
        if item.get("device_ip")
    }
    result: list[dict[str, Any]] = []
    for ip, item in by_ip.items():
        key = device_key(item)
        stream = stream_by_ip.get(ip, {})
        paired = key in paired_ids
        # Some receivers omit deviceID from mDNS. A cached paired entry with the
        # same address still identifies it without reading any key material.
        if not paired:
            paired = any(
                cache_key in paired_ids and cached.get("ip") == ip
                for cache_key, cached in cache.items()
            )
        merged = dict(item)
        merged.update(
            {
                "online": ip in online_ips or key in discovered_keys,
                "paired": paired,
                "state": str(stream.get("state") or "idle"),
                "has_audio": bool(stream.get("has_audio")),
                "audio_muted": bool(stream.get("audio_muted")),
                "credential_kind": str(stream.get("credential_kind") or ""),
            }
        )
        result.append(merged)

    state_rank = {"streaming": 0, "connecting": 1, "pin_required": 1, "idle": 2}
    result.sort(
        key=lambda item: (
            state_rank.get(item["state"], 2),
            not item["paired"],
            not item["online"],
            item.get("name", "").casefold(),
        )
    )
    return result


def load_cache(path: Path) -> dict[str, dict[str, Any]]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def save_cache(path: Path, cache: dict[str, dict[str, Any]]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    path.chmod(0o600)
