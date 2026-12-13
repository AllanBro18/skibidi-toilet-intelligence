#!/usr/bin/env python3
"""Generate a shared random MQTT topic prefix and InfluxDB token into server/.env and firmware/secrets.h."""

from __future__ import annotations

import argparse
from pathlib import Path
import secrets


ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_EXAMPLE = ROOT_DIR / "server" / ".env.example"
ENV_TARGET = ROOT_DIR / "server" / ".env"
SECRETS_EXAMPLE = ROOT_DIR / "firmware" / "secrets.example.h"
SECRETS_TARGET = ROOT_DIR / "firmware" / "secrets.h"


def init_environment(force: bool = False) -> None:
    prefix = secrets.token_hex(8)
    influx_token = secrets.token_hex(16)

    if ENV_TARGET.exists() and not force:
        print(f"Skipping {ENV_TARGET} (already exists; pass --force to overwrite).")
    else:
        template = ENV_EXAMPLE.read_text(encoding="utf-8")
        content = (
            template.replace("REPLACE_WITH_RANDOM_PREFIX", prefix)
            .replace("REPLACE_WITH_RANDOM_TOKEN", influx_token)
        )
        ENV_TARGET.write_text(content, encoding="utf-8")
        print(f"Created {ENV_TARGET}")

    if SECRETS_TARGET.exists() and not force:
        print(f"Skipping {SECRETS_TARGET} (already exists; pass --force to overwrite).")
    else:
        # If server/.env already existed and wasn't overwritten, reuse its MQTT_TOPIC_PREFIX.
        active_prefix = prefix
        if ENV_TARGET.exists():
            for line in ENV_TARGET.read_text(encoding="utf-8").splitlines():
                if line.startswith("MQTT_TOPIC_PREFIX="):
                    val = line.split("=", 1)[1].strip()
                    if val and val != "REPLACE_WITH_RANDOM_PREFIX":
                        active_prefix = val
                    break

        template = SECRETS_EXAMPLE.read_text(encoding="utf-8")
        SECRETS_TARGET.write_text(
            template.replace("REPLACE_WITH_RANDOM_PREFIX", active_prefix),
            encoding="utf-8",
        )
        print(f"Created {SECRETS_TARGET} (MQTT_TOPIC_PREFIX={active_prefix})")

    print("\nNext for Wokwi Web:")
    print("  Upload firmware/secrets.h as a tab alongside sketch.ino, config.h, session_detector.h, diagram.json, libraries.txt.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize .env and firmware/secrets.h with random secrets.")
    parser.add_argument("--force", action="store_true", help="Overwrite existing .env and firmware/secrets.h")
    args = parser.parse_args()
    init_environment(force=args.force)


if __name__ == "__main__":
    main()
