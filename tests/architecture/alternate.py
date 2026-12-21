from .operations import product_tool
from .settings import Settings
from .shared.security.identity import Credentials
from .shared.tool import Catalog

load_credentials = Credentials.load


def build_catalog(settings: Settings, http) -> Catalog:
    return Catalog([product_tool])
