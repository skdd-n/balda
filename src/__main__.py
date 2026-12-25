from __future__ import annotations

import asyncio
import logging
import sys

from .app import run_bot
from .config import ConfigError, Settings


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    log = logging.getLogger("balda")

    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        log.error("Ошибка конфигурации: %s", exc)
        raise SystemExit(2) from exc

    try:
        asyncio.run(run_bot(settings))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
