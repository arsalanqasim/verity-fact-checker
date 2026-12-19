"""Loopback-only live app monitor. Reads the optional, sanitized application log."""
import argparse
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from src.pipeline.usage_monitor import summarize


def render(log, hours, threshold):
    data = summarize(log, hours, threshold)
    state = ("Budget threshold reached" if data["alert"] else
             "Incomplete cost data" if data["unpriced_calls"] else
             "Below budget threshold" if data["runs"] else "Waiting for requests")
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    p95 = data["p95_latency_ms"]
    cards = (("Agent runs", data["runs"]), ("Failed runs", data["errors"]),
             ("P95 latency", f"{p95:,.0f} ms" if p95 is not None else "No data"),
             ("Known model cost", f'${data["known_cost_usd"]:.6f}'))
    blocks = "".join(f"<article>{title}<strong>{value}</strong></article>" for title, value in cards)
    table = ""
    for stage, event in data["stages"].items():
        model = stage in ("planning", "synthesis")
        table += "<tr><td>" + escape(stage.title()) + "</td>"
        table += f'<td>{event["calls"]}</td><td>{event["errors"]}</td>'
        table += (f'<td>{event["known_input_tokens"]:,}</td><td>{event["known_output_tokens"]:,}</td>'
                  f'<td>${event["known_cost_usd"]:.6f}</td>' if model else "<td>—</td>" * 3)
        table += "</tr>"
    percent = 100 * data["known_cost_usd"] / threshold
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta http-equiv="refresh" content="10"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Verity | Agent usage</title>
<style>
*{{box-sizing:border-box}}body{{font:16px/1.5 system-ui;background:#eef4f2;color:#14333b;margin:0}}
main{{max-width:1080px;margin:auto;padding:34px 4%}}small{{color:#076b58;font-weight:bold;letter-spacing:.09em}}
h1{{margin:.2em 0;font-size:clamp(28px,5vw,44px);letter-spacing:-.04em}}p{{font-size:14px}}
div{{display:grid;grid-template-columns:repeat(auto-fit,minmax(192px,1fr));gap:12px}}
section,article{{background:white;padding:20px;border-radius:14px;border:1px solid #d8e3df;overflow:auto}}
strong{{display:block;font-size:26px;color:#096753}}section{{margin-top:16px}}h2{{margin:0;font-size:20px}}
progress{{width:100%;accent-color:{'#b4481e' if data['alert'] else '#137761'}}}
table{{width:100%;white-space:nowrap;border-collapse:collapse}}td,th{{border-bottom:1px solid #ddd;padding:12px;text-align:right}}
td:first-child,th:first-child{{text-align:left}}
</style><main><small>VERITY &nbsp; / &nbsp; LOCAL AGENT MONITOR</small><h1>Agent usage</h1>
<p>Last {hours:g} hours · {when} · Refreshes every 10 seconds</p><div>{blocks}</div>
<section><h2>{state}</h2><p>{percent:.2f}% of the ${threshold:g} alert threshold · {data['unpriced_calls']} unpriced calls</p>
<progress value="{min(100, percent)}" max="100"></progress>
<p>Estimates cover reported Gemini text usage. Missing usage and external search fees are excluded. This alert does not stop requests.</p></section>
<section><h2>Stage breakdown</h2><table><thead><tr><th>Stage</th><th>Calls</th><th>Errors</th>
<th>Input tokens</th><th>Output tokens</th><th>Known cost</th></tr></thead><tbody>{table}</tbody></table>
<p>Search errors can occur even when the agent successfully abstains. Quality requires labeled cases and is measured separately.</p></section></main></html>"""


def handler(log, hours, threshold):
    class Monitor(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != "/" or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.send_error(404)
                return
            try:
                body = render(log, hours, threshold).encode()
            except (ValueError, OSError, KeyError, TypeError):
                self.send_error(503, "Usage log temporarily unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)
    return Monitor


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--alert-usd", type=float, default=1.0)
    p.add_argument("--port", type=int, default=8765)
    args = p.parse_args()
    args.log.touch(exist_ok=True)
    render(args.log, args.hours, args.alert_usd)
    with HTTPServer(("127.0.0.1", args.port), handler(args.log, args.hours, args.alert_usd)) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
