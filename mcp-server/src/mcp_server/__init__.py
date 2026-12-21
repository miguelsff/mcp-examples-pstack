from typing import TYPE_CHECKING

from .settings import load_settings

if TYPE_CHECKING:
    from .registry import Settings

__all__ = ["Settings", "load_settings"]


def __getattr__(name: str):
    # Importar una regla o el núcleo compartido no debe cargar el catálogo.
    if name == "Settings":
        from .registry import Settings

        return Settings
    raise AttributeError(name)
