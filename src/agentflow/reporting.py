"""Local, self-contained HTML index for a completed analysis directory."""

import base64
from html import escape

from .theme import ASSETS, BERRY, BG, INK, SOFT


def write_report(folder, recipe, table, inputs):
    title = recipe.get("experiment", {}).get("label", "Flow analysis — review gates")
    pending = "".join(
        f"<li>{escape(p['label'])}: {escape(p['reason'])}</li>" for p in recipe.get("pending_gates", [])
    )

    def image(name, description):
        data = base64.b64encode((folder / name).read_bytes()).decode("ascii")
        return f"<img src='data:image/png;base64,{data}' alt='{escape(description, quote=True)}'>"

    sections = []
    for i, item in enumerate(inputs, 1):
        quality = item["quality"]
        messages = []
        if quality["identity_compensation"]:
            messages.append("Embedded/supplied matrix is identity: no spillover correction was applied.")
        if quality["uncompensated"]:
            messages.append("Uncompensated: no spillover correction.")
        if quality["time_nonmonotonic"]:
            messages.append("Acquisition time is nonmonotonic; inspect time QC.")
        for q in quality["upper_range_events"]:
            if q["percent"] >= 0.1:
                messages.append(
                    f"{q['detector']}: {q['at_upper_range']} events ({q['percent']:.2f}%) at/above detector upper range."
                )
        sections.append(
            f"<section><h2>{escape(item['sample_id'])}</h2><p>{escape(' '.join(messages))}</p>"
            f"<p><a href='gates-{i:04d}.gatingml.xml'>Download this sample’s Gating-ML gates</a></p>"
            + (
                image(f"gates-{i:04d}.png", f"Gate review for {item['sample_id']}")
                if (folder / f"gates-{i:04d}.png").exists()
                else "<p><em>Gate plots skipped (--no-plots).</em></p>"
            )
            + (
                image(f"time-{i:04d}.png", "Acquisition time QC")
                if (folder / f"time-{i:04d}.png").exists()
                else ""
            )
            + "</section>"
        )
    fonts = "".join(
        f"@font-face{{font-family:'{family}';src:url(data:font/ttf;base64,"
        + base64.b64encode((ASSETS / file).read_bytes()).decode()
        + ") format('truetype');}"
        for family, file in [("Manrope", "Manrope.ttf")]
    )
    html = f"""<!doctype html><html><head><meta charset='utf-8'><title>{escape(title)}</title>
<style>{fonts}body{{font:15px Manrope,sans-serif;background:{BG};margin:32px auto;max-width:1200px;color:{INK};padding:0 24px}}h1,h2{{font-family:Manrope,sans-serif;font-weight:500}}h1{{font-size:32px;color:{BERRY}}}.notice{{background:{SOFT};padding:18px;border-left:5px solid {BERRY}}}img{{max-width:100%}}.table{{overflow:auto}}table{{border-collapse:collapse;font-size:13px}}td,th{{padding:8px;border-bottom:1px solid #ddd}}a{{color:{BERRY}}}section{{margin-top:32px}}</style></head>
<body><h1>{escape(title)}</h1><p class='notice'>Draft gates are drawing aids, not biologically validated populations. Counts use all events. Fluorescence medians precede display transformations. Missing gates below were not evaluated.</p>
<h2>Unavailable / unmapped gates</h2><ul>{pending or "<li>None</li>"}</ul>
<p>Default compensation mode: <strong>{escape(recipe["compensation"]["mode"])}</strong>. Sample-sheet matrix assignments override this default; resolved matrices are in run provenance. <a href='recipe.json'>Recipe JSON</a> · <a href='reproducibility.yaml'>Recipe &amp; provenance YAML</a> · <a href='summary.csv'>Results CSV</a> · <a href='events.parquet'>All events (Parquet)</a> · <a href='run.json'>Run provenance</a></p>
<p>Plot images are embedded for offline viewing. Keep the complete run folder to open linked tables, gates and provenance.</p>
<h2>Methods and citations</h2>
<p>Analysis uses Agentflow with a modified FlowKit 1.3.2 engine. Cite the original FlowKit paper in papers, preprints and reports using these results, and identify the Agentflow version or commit from the linked run provenance.</p>
<p>White S, Quinn J, Enzor J, Staats J, Mosier SM, Almarode J, Denny TN, Weinhold KJ, Ferrari G, Chan C (2021). FlowKit: A Python toolkit for integrated manual and automated cytometry analysis workflows. Frontiers in Immunology 12:768541. <a href="https://doi.org/10.3389/fimmu.2021.768541">doi:10.3389/fimmu.2021.768541</a>.</p>
<p>Agentflow development used AI coding assistance for code and documentation, including OpenAI Codex for attribution and export changes. This does not describe upstream authors' development practices or establish scientific validation. The human maintainer remains responsible for release decisions and scientific claims.</p>
<div class='table'>{table.to_html(index=False, escape=True, float_format=lambda x: f"{x:.4g}")}</div>{"".join(sections)}</body></html>"""
    (folder / "report.html").write_text(html)
