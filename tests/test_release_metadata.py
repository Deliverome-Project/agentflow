"""Release metadata, version consistency, and README link guards."""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import yaml

import agentflow

ROOT = Path(__file__).resolve().parents[1]


def _pyproject_version() -> str:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return data["project"]["version"]


def test_version_consistent_across_package_citation_and_changelog():
    expected = _pyproject_version()
    assert agentflow.__version__ == expected

    citation = yaml.safe_load((ROOT / "CITATION.cff").read_text(encoding="utf-8"))
    assert str(citation.get("version")) == expected
    assert citation.get("date-released")

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{expected}]" in changelog


def test_cli_version_flag_matches_package():
    result = subprocess.run(
        [sys.executable, "-m", "agentflow.cli", "--version"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == f"agentflow {_pyproject_version()}"


def test_zenodo_metadata_is_valid_and_current():
    data = json.loads((ROOT / ".zenodo.json").read_text(encoding="utf-8"))
    assert data["license"] == "mit"
    assert data["creators"]
    assert "early evaluation release" not in data["description"].lower()


def test_readme_relative_links_exist():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    links = [
        match.group(1).split("#", 1)[0]
        for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text)
        if not match.group(1).startswith(("http://", "https://", "mailto:", "#"))
    ]
    assert links, "Expected relative links in README.md"
    missing = [target for target in links if target and not (ROOT / target).exists()]
    assert not missing, f"Broken README links: {missing}"
