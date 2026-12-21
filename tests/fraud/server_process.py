"""Proceso externo con ambiente acotado: tanto la copia adaptada como la instalación."""
import asyncio
import os

import pytest


def server_environment(config, port):
    env = {key: os.environ[key] for key in (
        "FRAUD_PUBLIC_KEY_FILE", "FRAUD_GATEWAY_SERVER_TOKEN", "FRAUD_SERVER_MOCKS_TOKEN",
        "FRAUD_MCP_AUDIENCE", "SERVER_SECURITY__CAS_URL", "SERVER_CLIENTS__BANK_URL",
        "SERVER_CLIENTS__PAYMENT_URL", "SERVER_LLM__MOCK_URL", "SYSTEMROOT", "TEMP", "TMP",
    ) if key in os.environ}
    env.update(APP_PROFILE="local", SERVER_CONFIG_DIR=str(config), SERVER_HTTP__PORT=str(port),
               FASTMCP_CHECK_FOR_UPDATES="off", OTEL_SDK_DISABLED="true")
    return env


async def wait_for_startup(proc, port):
    async with asyncio.timeout(30):
        while proc.poll() is None:
            try:
                _, writer = await asyncio.open_connection("127.0.0.1", port)
            except OSError:
                await asyncio.sleep(.1)
            else:
                writer.close()
                await writer.wait_closed()
                return
        pytest.fail("The installed Server stopped before startup")
