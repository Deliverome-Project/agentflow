"""Run outside the checkout's editable environment against the built wheel."""

import importlib.util
import io
import json
import subprocess
import sys
import tempfile
from importlib.metadata import distribution
from pathlib import Path

import numpy as np

import agentflow
from agentflow import flowkit as fk
from agentflow.theme import ASSETS, setup_plots
from agentflow.vendor_info import vendor_identity

assert importlib.util.find_spec("flowkit") is None
assert "site-packages" in str(Path(fk.__file__))
strategy = fk.GatingStrategy()
strategy.add_gate(fk.gates.RectangleGate("positive", [fk.Dimension("A-A", range_min=50)]), ("root",))
stream = io.BytesIO()
fk.export_gatingml(strategy, stream)
stream.seek(0)
restored = fk.parse_gating_xml(stream)
sample = fk.Sample(np.array([[20.0], [80.0]]), sample_id="s", channel_labels=["A-A"])
np.testing.assert_array_equal(restored.gate_sample(sample).get_gate_membership("positive"), [False, True])
assert (Path(fk.__file__).parent / "LICENSE").exists()
assert vendor_identity()["upstream_version"] == "1.3.2"
print("Installed wheel: vendored imports, XML resources, license and provenance passed.")

assert (ASSETS / "Manrope-OFL.txt").is_file()
assert (ASSETS / "PlayfairDisplay-OFL.txt").is_file()
setup_plots()
assert importlib.util.find_spec("PySide6") is None
print("Offline fonts and headless installation passed.")

assert (ASSETS.parent / "icons/chevron.svg").is_file()
assert (ASSETS.parent / "icons/check.svg").is_file()

# Release packaging must retain the original-code MIT license as well as upstream notices.
dist = distribution("agentflow-cytometry")
assert agentflow.__version__ == dist.version
licenses = [p for p in dist.files if str(p).endswith(".dist-info/licenses/LICENSE")]
assert len(licenses) == 1
text = dist.locate_file(licenses[0]).read_text()
assert "MIT License" in text and "Copyright (c) 2026 Becca Carlson" in text
print("Original-code MIT license included in installed distribution.")

# End-to-end CLI smoke test from the installed wheel (version, schema, demo, fast batch run).
version_out = subprocess.run(
    [sys.executable, "-m", "agentflow.cli", "--version"],
    check=True,
    capture_output=True,
    text=True,
).stdout.strip()
assert dist.version in version_out, f"Unexpected --version output: {version_out!r}"

schema_out = subprocess.run(
    [sys.executable, "-m", "agentflow.cli", "schema"],
    check=True,
    capture_output=True,
    text=True,
).stdout
schema_doc = json.loads(schema_out)
assert schema_doc["$schema"].startswith("https://json-schema.org/")

with tempfile.TemporaryDirectory(prefix="agentflow-wheel-smoke-") as tmp:
    demo_dir = Path(tmp) / "demo"
    run_dir = Path(tmp) / "run"
    subprocess.run(
        [sys.executable, "-m", "agentflow.cli", "demo", "--out", str(demo_dir)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "agentflow.cli",
            "run",
            str(demo_dir / "workflow" / "samples.csv"),
            "--recipe",
            str(demo_dir / "workflow" / "recipe.json"),
            "--out",
            str(run_dir),
            "--no-plots",
            "--no-events",
        ],
        check=True,
        capture_output=True,
    )
    assert (run_dir / "summary.csv").is_file()
    assert (run_dir / "reproducibility.yaml").is_file()
print("Installed wheel CLI smoke checks (--version, schema, demo, batch run) passed.")
