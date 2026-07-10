#!/usr/bin/env python3
"""Minimal self-check for balancer selection logic (no network)."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("proxy_balancer", ROOT / "balancer" / "proxy_balancer.py")
mod = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules["proxy_balancer"] = mod
spec.loader.exec_module(mod)

mod.apply_config(
    {
        "proxies": [
            {"id": 1, "name": "a", "host": "1.1.1.1", "port": 1, "type": "socks5", "weight": 100, "enabled": True},
            {"id": 2, "name": "b", "host": "2.2.2.2", "port": 1, "type": "http", "weight": 200, "enabled": True},
            {"id": 3, "name": "c", "host": "3.3.3.3", "port": 1, "type": "socks5", "weight": 100, "enabled": False},
        ]
    }
)
# Prefer idle higher weight
picked = mod.pick_upstream()
assert picked and picked.name == "b", picked

mod.STATE.proxies[1].active = 10  # b busy
picked = mod.pick_upstream()
assert picked and picked.name == "a", picked

print("balancer self-check OK")
sys.exit(0)
