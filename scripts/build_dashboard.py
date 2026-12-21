"""Build a portable, dependency-free report from completed Verity benchmark runs."""
import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path

LABELS = ("True", "False", "Unverifiable")
FIELDS = ("id model provider label prediction citations supporting_ids evidence_ids "
          "latency_ms input_tokens output_tokens cost_usd status error timestamp "
          "data_sha256 prompt_sha256 prompt_variant split").split()


def load_runs(paths):
    runs = []
    for path in paths:
        groups = defaultdict(dict)
        for i, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip():
                continue
            raw = json.loads(line)
            row = {k: raw.get(k) for k in FIELDS}
            for key in ("citations", "supporting_ids", "evidence_ids"):
                values = row[key] or []
                if not isinstance(values, list):
                    raise ValueError(f"Expected list at {path}:{i} {key}")
                row[key] = list(dict.fromkeys(map(str, values)))
            if row["status"] not in ("ok", "error") or row["label"] not in LABELS or (
                row["status"] == "ok" and row["prediction"] not in LABELS
            ):
                raise ValueError(f"Unexpected label/status at {path}:{i}")
            for key in ("input_tokens", "output_tokens", "latency_ms", "cost_usd"):
                value = row[key]
                if value is not None and (type(value) not in (int, float)
                                          or value < 0 or not math.isfinite(value)):
                    raise ValueError(f"Invalid {key} at {path}:{i}")
            tag = re.search(r"(?:^|[._-])(dev|test)(?:[._-]|$)", Path(path).stem, re.I)
            row["split"] = row["split"] or raw.get("dataset_split") or (tag[1].lower() if tag else "")
            row["prompt_variant"] = row["prompt_variant"] or raw.get("protocol") or ""
            group = tuple(row[k] for k in ("provider", "model", "data_sha256", "prompt_sha256",
                                           "prompt_variant", "split"))
            case_id = str(row["id"])
            if not row["model"] or row["id"] is None or case_id in groups[group]:
                raise ValueError(f"Missing model/id or duplicate case at {path}:{i}")
            groups[group][case_id] = row
        if not groups:
            raise ValueError(f"No benchmark rows in {path}")
        runs.extend(list(rows.values()) for rows in groups.values())
    return runs


def joint_match(r):
    return (r["prediction"] == r["label"]
                and set(r["citations"]) == set(r["supporting_ids"])
                and set(r["citations"]).issubset(r["evidence_ids"])
                and bool(r["citations"]) == (r["label"] != "Unverifiable"))


def summarize(rows):
    ok = [r for r in rows if r["status"] == "ok"]
    matrix = [[sum(r["label"] == a and r["prediction"] == b for r in ok)
               for b in LABELS] for a in LABELS]
    f1 = []
    for i in range(3):
        denom = sum(matrix[i]) + sum(r[i] for r in matrix)
        f1.append(2 * matrix[i][i] / denom if denom else 0)
    cited = [(c, r) for r in ok for c in r["citations"]]
    hits = sum(c in r["supporting_ids"] and c in r["evidence_ids"] for c, r in cited)
    times = sorted(r["latency_ms"] for r in ok if r["latency_ms"] is not None)
    costs = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    def quantile(p):
        return times[math.ceil(p * len(times)) - 1] if times else None

    # Require exact reference-set agreement, including empty citations on abstentions.
    joint = sum(joint_match(r) for r in ok)
    provider = re.sub("[^a-z]", "", str(rows[0]["provider"]).lower())
    local = provider in {"llamacpp", "llamacpplocal", "localllamacpp", "local"}
    return dict(joint=joint, local=local, matrix=matrix, f1=sum(f1) / 3 if ok else None,
                hits=hits, cited=len(cited), p50=quantile(.5), p95=quantile(.95),
                timed=len(times), errors=len(rows) - len(ok),
                correct=sum(matrix[i][i] for i in range(3)),
                priced=len(costs), cost=sum(costs) if costs else None,
                rows=rows)


def build(paths, output):
    report = [summarize(run) for run in load_runs(paths)]
    payload = json.dumps(report, ensure_ascii=True, allow_nan=False).replace("<", r"\u003c")
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_bytes(HTML.replace("@DATA@", payload).encode("utf-8"))


HTML = r"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>Verity | Evaluation monitor</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#183039;background:#f1f4f3;font:15px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{background:#102d35;color:white;padding:22px 0 62px}main,.wrap{width:min(1140px,93%);margin:auto}
main{margin-top:-38px;padding-bottom:50px}h1,h2,p{margin:0}h1{letter-spacing:-.04em;font-size:clamp(28px,4vw,44px);line-height:1.2}
h2{font-size:18px;letter-spacing:-.02em;margin-bottom:8px}small,p{font-size:13px;color:#536a72}
header small{color:#9be2cd;font:600 12px monospace;letter-spacing:.12em}
.row{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header .row{margin-top:16px}section,article{padding:20px;background:white;border:1px solid #dce5e2;border-radius:14px;min-width:0}
section,.grid{margin-bottom:14px}.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}.pair{grid-template-columns:1fr 1fr}
article b{font-size:clamp(23px,3vw,32px);display:block;letter-spacing:-.04em;color:#086555;overflow-wrap:anywhere}
button,select,input{padding:10px 12px;border:1px solid #b7cbc6;border-radius:7px;color:inherit;background:white;max-width:100%;font:inherit;font-size:14px}
button,select,summary{cursor:pointer}button:hover,summary:hover{color:#00604e;background:#e4f7f0}
header select{background:#214650;color:#fff;border-color:#56757b;max-width:min(100%,420px)}
.scroll{overflow:auto}table{border-collapse:collapse;text-align:right;width:100%;font-size:14px;white-space:nowrap}
th,td{padding:10px 8px;border-bottom:1px solid #e3ece8}th{font-size:12px;color:#536a72}th:first-child,td:first-child{text-align:left}
.chosen{background:#ecf9f4}.matrix{border-spacing:4px;border-collapse:separate}
.matrix td,.matrix th{text-align:center;padding:5px;border:0}.matrix td{padding:0}.matrix button{border:0;background:transparent;width:100%;font-weight:650}
.bar{display:flex;height:9px;background:#eef2f1;margin:6px 0 12px;border-radius:5px;overflow:hidden}
.bar span{background:#147463}.warn{color:#973e24}.good{color:#006653}details{border-bottom:1px solid #e0e8e5;padding:7px 0;overflow-wrap:anywhere}
summary{padding:6px}summary span{display:inline-block;min-width:17%;font-size:14px}details p{padding:4px 12px}
code{overflow-wrap:anywhere}#cases{max-height:530px;overflow:auto}.pair section{margin-bottom:0}
@media(max-width:850px){.grid{grid-template-columns:1fr 1fr}.pair{grid-template-columns:1fr}article,section{padding:14px}summary span{min-width:43%}}
@media(max-width:460px){.grid{gap:8px}article{padding:9px}small,p{font-size:12px}.matrix th,.matrix button{font-size:11px;padding:6px 2px}}
</style>
<header><div class="wrap"><small>VERITY &nbsp; / &nbsp; OFFLINE SNAPSHOT</small>
<div class="row"><h1>Evaluation monitor</h1><select id="run" aria-label="Benchmark run"></select></div></div></header>
<main><div id="stats" class="grid"></div>
<section><h2>Run comparison</h2><p id="scope"></p><div id="compare" class="scroll"></div>
<p><span id="joint"></span> Compare scores only for matched cases and settings. Macro F1 averages all three classes, assigning zero to absent classes. Failed requests are excluded from quality and timing metrics.</p></section>
<div class="grid pair"><section><h2>Verdict breakdown</h2><p>Rows show reference labels. Columns show predictions. Select a cell to inspect its cases.</p><div class="scroll" id="matrix"></div></section>
<section><h2>Usage and cost</h2><div id="usage"></div></section></div>
<section style="border-left:4px solid #478676">
<h2>What-if API pricing</h2>
<p>Hypothetical USD spend for this run using observed token counts. These editable sample prices are independent of recorded cost. Tokenizers differ across models.</p>
<div class="row" style="margin:12px 0">
<label>Input USD per million<br><input type="number" min="0" step="any" id="inRate" value="0.25"></label>
<label>Output USD per million<br><input type="number" min="0" step="any" id="outRate" value="1.50"></label>
<div>Hypothetical total<br><b id="estimate" style="font-size:24px" aria-live="polite"></b></div>
</div><p id="coverage"></p></section>
<section><div class="row"><h2>Case explorer</h2><input type="search" id="search" placeholder="Find a case ID" aria-label="Find case ID">
<select id="filter" aria-label="Case filter"><option value="all">All cases</option><option value="issues">All issues</option><option value="wrong">Wrong verdict</option><option value="error">Request error</option><option value="sources">Citation issue</option><option value="slow">At or above p95</option></select></div>
<p id="count"></p><div id="cases"></div></section>
<section><h2>Measurement notes</h2><p id="meta"></p>
<p>Citation ID precision counts distinct cited IDs per response matching both supplied evidence and reference IDs, independent of verdict. In single-document cases, copying the available ID can earn a match without demonstrating semantic support. Joint accuracy requires a correct verdict and exactly the reference IDs, or a correct abstention with no citations. Errors count as joint failures. Citation issues include unsupported IDs and missing citations for a definite answer. Percentiles use nearest rank. Token counts reflect reported usage. Cost estimates use supplied rates and recorded tokens. Unpriced rows are excluded from subtotals. Billing and provider invoices may differ.</p></section></main>
<script>
const runs=@DATA@, $=id=>document.getElementById(id), labels=['True','False','Unverifiable'];
const esc=x=>String(x??'—').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'","&#39;");
const pct=(n,d)=>d?(100*n/d).toFixed(1)+'%':'—',ms=n=>n==null?'—':Math.round(n).toLocaleString()+' ms',money=n=>n==null?'Unknown':n>0&&n<.000001?'&lt;$0.000001':'$'+n.toFixed(6);
const title=(s,i)=>String(i+1).padStart(2,'0')+' · '+[s.rows[0].model,s.rows[0].split,s.rows[0].prompt_variant||s.rows[0].prompt_sha256?.slice(0,8)].filter(Boolean).join(' · ');
const cost=s=>s.local?'No API fee':money(s.cost)+(s.priced&&s.priced<s.rows.length?' *':'');
const active=()=>runs[+$('run').value];
runs.forEach((s,i)=>$('run').add(new Option(title(s,i),i)));
function render(){
 const s=active(),n=s.rows.length,ok=n-s.errors;
 $('stats').innerHTML=[['Macro F1',s.f1==null?'—':s.f1.toFixed(3),s.correct+' correct of '+ok+' completed'],['Citation ID precision',pct(s.hits,s.cited),s.hits+' of '+s.cited+' cited IDs matched'],['P95 latency',ms(s.p95),'P50 · '+ms(s.p50)+' · n='+s.timed],[s.local?'Local inference':'Estimated cost',cost(s),s.local?'Hardware and electricity excluded':s.priced+' of '+n+' requests priced']].map(([t,a,b])=>'<article><small>'+t+'</small><b>'+a+'</b><p>'+b+'</p></article>').join('');
 $('compare').innerHTML='<table><tr><th>Run</th><th>Provider</th><th>Cases</th><th>Errors</th><th>Macro F1</th><th>Accuracy</th><th>Joint accuracy</th><th>P95</th><th>Est. USD</th></tr>'+runs.map((r,i)=>'<tr class="'+(s===r?'chosen':'')+'"><td><button data-run="'+i+'">'+esc(title(r,i))+'</button></td>'+[esc(r.rows[0].provider),r.rows.length,r.errors,r.f1?.toFixed(3)??'—',pct(r.correct,r.rows.length-r.errors),pct(r.joint,r.rows.length),ms(r.p95),cost(r)].map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</table>';
 $('joint').textContent=s.joint+' / '+n+' correct verdicts with exact citation sets (including correct empty abstentions).';
 $('matrix').innerHTML='<table class="matrix"><tr><th>Ref ↓</th>'+labels.map(l=>'<th>'+l+'</th>').join('')+'</tr>'+s.matrix.map((r,i)=>'<tr><th>'+labels[i]+'</th>'+r.map((v,j)=>'<td style="background:rgba('+(i===j?'39,178,139':'238,128,79')+','+(.045+.42*v/Math.max(1,...r))+')"><button data-cell="'+i+j+'" aria-label="'+labels[i]+' predicted '+labels[j]+'">'+v+'</button></td>').join('')+'</tr>').join('')+'</table>';
 $('usage').innerHTML=['input_tokens','output_tokens'].map((k,i)=>{
 let a=s.rows.map(r=>r[k]).filter(x=>x!=null);
 return '<div class="row"><span>'+(i?'Output':'Input')+' tokens</span><strong>'+(a.length?a.reduce((x,y)=>x+y,0).toLocaleString():'Unknown')+'</strong></div><p>Usage reported for '+a.length+' / '+n+'</p><div class="bar"><span style="width:'+100*a.length/n+'%"></span></div>'}).join('')+(s.local?'<p>Local inference · No API fee. Hardware and electricity excluded.</p>':'<p>Estimated mean per priced request · '+money(s.priced?s.cost/s.priced:null)+'</p><p>'+(!s.priced?'No prices available. Unknown costs are not free.':s.priced<n?'* Partial subtotal. Some requests lack pricing.':'All requests have a recorded estimate.')+'</p>');
 calculate();
 const r=s.rows[0];
 $('scope').textContent=String(r.data_sha256||'').startsWith('0910963a9dc2')||String(r.data_sha256||'').startsWith('d02ac6f5b450')?'SciFact · One claim and one supplied abstract per case. Test and development cases are separate. Each pair of prompts uses the same cases. Web search and Slack delivery are outside this benchmark.':'';
 $('meta').textContent='Dataset SHA-256 '+(r.data_sha256||'unavailable')+' · Prompt SHA-256 '+(r.prompt_sha256||'unavailable');
 $('meta').style.overflowWrap='anywhere';
 $('filter').value='all';$('search').value='';explore();
}
function calculate(){
 const rows=active().rows, rates=[$('inRate').valueAsNumber,$('outRate').valueAsNumber];
 const known=rows.filter(r=>r.input_tokens!=null&&r.output_tokens!=null);
 const total=known.reduce((sum,r)=>sum+r.input_tokens*rates[0]+r.output_tokens*rates[1],0)/1e6;
 $('estimate').innerHTML=!known.length?'Unknown':rates.some(v=>!Number.isFinite(v)||v<0)||!Number.isFinite(total)?'Check prices':money(total);
 $('coverage').textContent=known.length+' of '+rows.length+' requests have both token counts.'+(known.length<rows.length?' Missing rows excluded.':'');
}
$('inRate').oninput=$('outRate').oninput=calculate;
function explore(){
 const s=active(),f=$('filter').value,q=$('search').value.trim().toLowerCase();
 const rows=s.rows.flatMap(r=>{
 const error=r.status==='error', wrong=!error&&r.prediction!==r.label;
 const sources=!error&&(r.citations.some(c=>!r.supporting_ids.includes(c)||!r.evidence_ids.includes(c))||(!r.citations.length&&r.prediction!=='Unverifiable'));
 const slow=!error&&r.latency_ms!=null&&r.latency_ms>=s.p95;
 const cell=String(labels.indexOf(r.label))+labels.indexOf(r.prediction);
 if(!String(r.id).toLowerCase().includes(q)||!(f==='all'||({wrong,error,sources,slow,issues:error||wrong||sources})[f]||(!error&&cell===f)))return [];
 const flags=[error?'Error':'',wrong?'Wrong verdict':'',sources?'Citation issue':''].filter(Boolean).join(' · ');
 return ['<details><summary><span>'+esc(r.id)+'</span><span class="'+(flags?'warn':'good')+'">'+(flags||'Matched')+'</span><span>'+esc(r.label)+' → '+esc(error?'—':r.prediction)+'</span><span>'+ms(r.latency_ms)+'</span><span>'+(s.local?'No API fee':money(r.cost_usd))+'</span></summary><p>'+esc(r.timestamp)+' · Input '+esc(r.input_tokens)+' · Output '+esc(r.output_tokens)+'</p><p>Supplied IDs · '+esc(r.evidence_ids.join(', ')||'None')+'<br>Reference IDs · '+esc(r.supporting_ids.join(', ')||'None')+'<br>Cited IDs · '+esc(r.citations.join(', ')||'None')+'</p>'+(error?'<p class="warn">'+esc(r.error)+'</p>':'')+'</details>'];
 });
 $('count').textContent=rows.length+' of '+s.rows.length+' requests · Reference → prediction · Time · Estimated cost';
 $('cases').innerHTML=rows.join('')||'<p>No matching requests.</p>';
}
$('compare').onclick=e=>{if(e.target.dataset.run!=null){$('run').value=e.target.dataset.run;render()}};
$('matrix').onclick=e=>{
 const v=e.target.dataset.cell;if(!v)return;
 const f=$('filter');if(f.options.length>6)f.remove(6);
 f.add(new Option(labels[v[0]]+' → '+labels[v[1]],v));f.value=v;$('search').value='';explore();f.focus();
};
$('filter').onchange=explore;$('search').oninput=explore;$('run').onchange=render;render();
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", nargs="+", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    build(args.input, args.output)
