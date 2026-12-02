"""Render reports from the authorized snapshot of a saved investigation."""

import csv
from html import escape
from io import StringIO

from .delivery import Analysis, Evidence
from .fixtures import HUB_LABELS


def delivery_csv(run_id: str, result: Analysis, evidence: Evidence) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("run_id", "dataset", "hubs", "month", "on_time", "eligible", "on_time_percent"))
    scope = ", ".join(HUB_LABELS[hub] for hub in evidence.scope)
    for row in result.observations:
        writer.writerow((run_id, evidence.dataset, scope, row.month, row.on_time, row.eligible, row.rate_percent))
    return output.getvalue()


def delivery_report(run_id: str, result: Analysis, evidence: Evidence) -> str:
    rows = "".join(
        f"<tr><th scope='row'>{escape(row.month)}</th><td>{row.on_time}</td>"
        f"<td>{row.eligible}</td><td>{row.rate_percent:.1f}%</td></tr>"
        for row in result.observations if row.rate_percent is not None
    )
    scope = ", ".join(HUB_LABELS[hub] for hub in evidence.scope)
    citation = result.policy.citation if result.policy else None
    policy = (
        f"<h2>Policy evidence</h2><p>{escape(citation.title)} · "
        f"{escape(citation.doc_key)} v{citation.revision} §{escape(citation.section)}</p>"
        f"<blockquote>{escape(citation.excerpt)}</blockquote>"
        if citation else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OpsPilot AI · Delivery report</title>
<style>
body {{ font: 16px/1.55 system-ui, sans-serif; color: #172439; margin: 2rem auto; padding: 0 1rem; max-width: 48rem; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ padding: .5rem; text-align: left; border-bottom: 1px solid #b7c6d4; }}
pre {{ white-space: pre-wrap; overflow-wrap: anywhere; font-size: .8rem; }}
@media print {{ body {{ margin: 0; padding: 0; color: black; }} }}
</style>
</head>
<body>
<main>
<h1>Delivery performance report</h1>
<p>Harbor Finch Logistics · Synthetic data</p>
<p>{escape(result.summary)}</p>
<table>
<caption>On-time deliveries by reporting month</caption>
<thead><tr><th scope="col">Month</th><th scope="col">On time</th><th scope="col">Eligible</th><th scope="col">Rate</th></tr></thead>
<tbody>{rows}</tbody>
</table>
<h2>Delivery evidence</h2>
<dl>
<dt>Investigation</dt><dd>{escape(run_id)}</dd>
<dt>Dataset</dt><dd>{escape(evidence.dataset)}</dd>
<dt>Authorized hubs</dt><dd>{escape(scope)}</dd>
<dt>Reporting time zone</dt><dd>Asia/Singapore</dd>
</dl>
<pre>{escape(evidence.query)}</pre>
{policy}
</main>
</body>
</html>
"""
