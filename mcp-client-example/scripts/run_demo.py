"""Ejecuta la secuencia de demo usando los paquetes instalados."""

import asyncio
import sys

from agent_demo.main import main

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
