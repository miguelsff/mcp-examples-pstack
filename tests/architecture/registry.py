import os

from .operations import product_tool, sum_tool
from .settings import Settings
from .shared.security.identity import Credentials
from .shared.tool import Catalog

load_credentials = Credentials.load


def build_catalog(settings: Settings, http) -> Catalog:
    catalogs = {"first": [sum_tool], "second": [product_tool]}
    return Catalog(catalogs[os.environ["TEST_CATALOG"]])
