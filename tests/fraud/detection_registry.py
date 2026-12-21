from mcp_server.features.detect_duplicates.tool import detect_duplicates
from mcp_server.features.schema import schema
from mcp_server.settings import Settings
from mcp_server.shared.security.identity import Credentials
from mcp_server.shared.tool import Catalog

load_credentials = Credentials.load


def build_catalog(settings: Settings, http) -> Catalog:
    return Catalog([detect_duplicates(window=60)], schema=schema)
