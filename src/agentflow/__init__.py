"""Agentflow: reproducible, recipe-driven flow cytometry."""

from importlib.metadata import PackageNotFoundError, version

from ._vendor import flowkit
from .engine import analyze_sample, load_recipe, save_recipe

try:
    __version__ = version("agentflow-cytometry")
except PackageNotFoundError:  # pragma: no cover - uninstalled source tree
    __version__ = "0.0.0+unknown"

__all__ = ["__version__", "analyze_sample", "flowkit", "load_recipe", "save_recipe"]
