"""Rating packets for the validation tasks (PROTOCOL.md §6, RATING_GUIDE.md).

    python rating.py items   --run data/main --out data/rating
    python rating.py packets --out data/rating
    python rating.py check   data/rating/sheet-A.csv
    python rating.py kappa   first.csv second.csv

`items` picks the items and fixes their order: Task A is every archived
repository in the *Top* stratum; Task B is every package with a matched
advisory or lifecycle signal (all of them, if fewer than 100) and a random
100 without. Both draws use the frozen seed, and the order is random, so no
rater meets the items by rank.

`packets` fetches, once, the text each item shows (RATING_GUIDE.md, "Item")
and writes it as one page per task. Every rater reads the same snapshot, so
no rating depends on when it was done; the snapshot (`packets.jsonl`) and
every HTTP response (`raw.jsonl.gz`) are archived with the ratings. A
packet holds no rank, no dependent count and no other rater's answer.

`check` validates a filled sheet; `kappa` reports Cohen's kappa between
two raters' sheets for the same task. Standard library only, and
independent of OpenPulse, like collect.py.
"""

import argparse
import base64
import csv
import html
import json
import os
import random
import re
import sys
import urllib.parse
from collections import Counter

from collect import ECOSYSTEMS, Http, go_escape, now

#: data/FREEZE.md: the seed fixed before any frame data was collected.
SEED = 20261031
#: PROTOCOL.md §6, signal matching: sample size per arm.
PER_ARM = 100
#: A README longer than this is cut, with a note and a link to the rest.
README_LIMIT = 40_000
#: Practice items per task: shown first, never counted (README.md, "Ratings").
PRACTICE = 5
#: PROTOCOL.md amendment 1: share of each task (and, in Task B, of each
#: arm) that an independent rater may rate instead of every item.
SUBSAMPLE = 0.4
#: An unmatched package shows at most this many of its OSV records.
OSV_LIMIT = 20

ANSWERS = {
    "A": ("moved", "deprecated", "replaced", "unstated"),
    "B": ("yes", "no-other", "no"),
}
#: Answers that need no evidence line (RATING_GUIDE.md: "—").
NO_EVIDENCE = {"unstated", "no"}
SHEET_FIELDS = ("item", "ecosystem", "package", "answer", "evidence", "rater", "rated_at")


# --- items -----------------------------------------------------------------


def select_items(measures, seed=SEED, per_arm=PER_ARM, practice=PRACTICE, subsample=SUBSAMPLE):
    """Items for both tasks, in a random order, without rank or counts."""
    rng = random.Random(seed)  # noqa: S311 - seeded, reproducible sampling; not a secret
    archived = [r for r in measures if r["stratum"] == "top" and r.get("archived")]
    matched = [r for r in measures if r.get("osv_matched") or r.get("eol_product")]
    unmatched = [r for r in measures if not (r.get("osv_matched") or r.get("eol_product"))]
    if len(matched) > per_arm:
        matched = rng.sample(matched, per_arm)
    unmatched = rng.sample(unmatched, min(per_arm, len(unmatched)))
    task_b = [(r, True) for r in matched] + [(r, False) for r in unmatched]
    rng.shuffle(archived)
    rng.shuffle(task_b)
    items = [
        {
            "item": f"A{i:03d}",
            "task": "A",
            "ecosystem": r["ecosystem"],
            "package": r["name"],
            "repository": r["repository"],
        }
        for i, r in enumerate(archived, 1)
    ]
    items += [
        {
            "item": f"B{i:03d}",
            "task": "B",
            "ecosystem": r["ecosystem"],
            "package": r["name"],
            "repository": r.get("repository"),
            "matched": is_matched,
            "osv_matched": r.get("osv_matched") or [],
            "eol_product": bool(r.get("eol_product")),
        }
        for i, (r, is_matched) in enumerate(task_b, 1)
    ]
    # Practice items come from outside both tasks and are drawn last, so
    # they leave the study's items and order as they were. Task A's come
    # from archived Tail repositories; Task B's from unsampled packages.
    chosen = {(i["ecosystem"], i["package"]) for i in items}
    for task in ("A", "B"):
        spare = [
            r
            for r in measures
            if (r["ecosystem"], r["name"]) not in chosen
            and (task == "B" or (r["stratum"] == "tail" and r.get("archived")))
        ]
        for i, r in enumerate(rng.sample(spare, min(practice, len(spare))), 1):
            item = {
                "item": f"{task}-P{i}",
                "task": task,
                "practice": True,
                "ecosystem": r["ecosystem"],
                "package": r["name"],
                "repository": r.get("repository"),
            }
            if task == "B":
                item.update(
                    matched=bool(r.get("osv_matched") or r.get("eol_product")),
                    osv_matched=r.get("osv_matched") or [],
                    eol_product=bool(r.get("eol_product")),
                )
            items.append(item)
            chosen.add((r["ecosystem"], r["name"]))
    # PROTOCOL.md amendment 1: a random 40% of each task, and of each arm
    # of Task B, drawn last, so every earlier draw is unchanged.
    counted = [i for i in items if not i.get("practice")]
    groups = {}
    for item in counted:
        groups.setdefault((item["task"], item.get("matched")), []).append(item)
    picked = set()
    for _key, group in sorted(groups.items(), key=lambda kv: str(kv[0])):
        picked |= {i["item"] for i in rng.sample(group, round(subsample * len(group)))}
    for item in counted:
        item["subsample"] = item["item"] in picked
    return items


def cmd_items(args):
    measures = [
        json.loads(line)
        for line in open(os.path.join(args.run, "measures.jsonl"), encoding="utf-8")
    ]
    items = select_items(measures)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "items.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
        for item in items:
            fh.write(json.dumps(item) + "\n")
    print(Counter(i["task"] for i in items), file=sys.stderr)


# --- packets ---------------------------------------------------------------


def decode_readme(body):
    """README text from GitHub's /readme response, or None."""
    if not isinstance(body, dict) or body.get("encoding") != "base64":
        return None
    try:
        return base64.b64decode(body.get("content") or "").decode("utf-8", "replace")
    except ValueError:
        return None


def cut(text, limit, link):
    if text and len(text) > limit:
        return text[:limit] + f"\n\n[... cut at {limit:,} characters; the rest: {link}]"
    return text


def registry_page(http, eco, name):
    """What the package's registry page says: description and deprecation."""
    if eco == "npm":
        quoted = urllib.parse.quote(name, safe="@")
        status, _, body = http.request(f"https://registry.npmjs.org/{quoted}/latest")
        body = body if status == 200 and isinstance(body, dict) else {}
        return {
            "url": f"https://www.npmjs.com/package/{name}",
            "status": status,
            "fields": {
                "description": body.get("description"),
                "deprecated": body.get("deprecated"),
                "version": body.get("version"),
            },
        }
    if eco == "pypi":
        status, _, body = http.request(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json")
        info = (body.get("info") or {}) if status == 200 and isinstance(body, dict) else {}
        return {
            "url": f"https://pypi.org/project/{name}/",
            "status": status,
            "fields": {
                "summary": info.get("summary"),
                "status classifiers": [
                    c for c in info.get("classifiers") or [] if c.startswith("Development Status")
                ],
                "project urls": info.get("project_urls"),
                "yanked": info.get("yanked_reason") if info.get("yanked") else None,
                "version": info.get("version"),
            },
        }
    if eco == "go":
        base = "https://proxy.golang.org/" + go_escape(name)
        status, _, body = http.request(base + "/@latest")
        version = body.get("Version") if status == 200 and isinstance(body, dict) else None
        deprecated = None
        if version:
            _, _, gomod = http.request(f"{base}/@v/{go_escape(version)}.mod")
            found = re.search(
                r"^//\s*Deprecated:.*$", gomod if isinstance(gomod, str) else "", re.M
            )
            deprecated = found.group(0) if found else None
        return {
            "url": f"https://pkg.go.dev/{name}",
            "status": status,
            "fields": {"go.mod deprecation comment": deprecated, "version": version},
        }
    raise ValueError(eco)


def packet_a(http, item):
    repo = item["repository"]
    status, _, body = http.request(f"https://api.github.com/repos/{repo}")
    meta = body if status == 200 and isinstance(body, dict) else {}
    rstatus, _, rbody = http.request(f"https://api.github.com/repos/{repo}/readme")
    readme = decode_readme(rbody) if rstatus == 200 else None
    link = f"https://github.com/{meta.get('full_name') or repo}"
    return {
        "repository": {
            "url": link,
            "status": status,
            "fields": {
                "description": meta.get("description"),
                "homepage": meta.get("homepage"),
                "archived": meta.get("archived"),
            },
        },
        "readme": cut(readme, README_LIMIT, link + "#readme"),
        "readme_status": rstatus,
        "registry": registry_page(http, item["ecosystem"], item["package"]),
    }


def osv_record(http, vid):
    status, _, body = http.request(f"https://api.osv.dev/v1/vulns/{vid}")
    body = body if status == 200 and isinstance(body, dict) else {}
    return {
        "id": vid,
        "url": f"https://osv.dev/vulnerability/{vid}",
        "status": status,
        "summary": body.get("summary"),
        "details": body.get("details"),
    }


def eol_names(item):
    """Names compared with endoflife.date products (PROTOCOL.md §4)."""
    names = [item["package"].lower()]
    if item.get("repository"):
        names.append(item["repository"].split("/")[1].lower())
    return names


def eol_record(http, product):
    status, _, body = http.request(f"https://endoflife.date/api/{urllib.parse.quote(product)}.json")
    cycles = body if status == 200 and isinstance(body, list) else []
    return {
        "product": product,
        "url": f"https://endoflife.date/{product}",
        "status": status,
        "cycles": [
            {k: c.get(k) for k in ("cycle", "releaseDate", "eol", "latest")} for c in cycles[:15]
        ],
    }


def packet_b(http, item, products):
    names = eol_names(item)
    if item["matched"]:
        osv = [osv_record(http, vid) for vid in item["osv_matched"]]
        eol = [eol_record(http, p) for p in dict.fromkeys(names) if p in products]
        return {"osv": osv, "eol": eol}
    status, _, body = http.request(
        "https://api.osv.dev/v1/query",
        data={"package": {"name": item["package"], "ecosystem": ECOSYSTEMS[item["ecosystem"]][1]}},
    )
    ids = [v["id"] for v in (body or {}).get("vulns") or []] if status == 200 else []
    return {
        "osv": [osv_record(http, vid) for vid in ids[:OSV_LIMIT]],
        "osv_total": len(ids),
        "eol_search": sorted({p for p in products for n in names if n and n in p}),
    }


def read_packets(path):
    """Packets fetched so far, by item. A line cut short by an interrupted
    run is dropped, so its item is fetched again."""
    done = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            try:
                packet = json.loads(line)
            except json.JSONDecodeError:
                continue
            done[packet["item"]] = packet
    return done


def cmd_packets(args):
    items = [
        json.loads(line) for line in open(os.path.join(args.out, "items.jsonl"), encoding="utf-8")
    ]
    http = Http(os.path.join(args.out, "raw.jsonl.gz"))
    try:
        status, _, products = http.request("https://endoflife.date/api/all.json")
        if status != 200:
            sys.exit(f"endoflife.date returned {status}")
        products = {str(p).lower() for p in products}
        path = os.path.join(args.out, "packets.jsonl")
        done = read_packets(path)
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            for i, item in enumerate(items, 1):
                if item["item"] in done:
                    continue
                body = (
                    packet_a(http, item) if item["task"] == "A" else packet_b(http, item, products)
                )
                packet = {**item, **body, "fetched_at": now()}
                fh.write(json.dumps(packet) + "\n")
                fh.flush()
                done[item["item"]] = packet
                if i % 25 == 0:
                    print(f"{i}/{len(items)}", file=sys.stderr)
    finally:
        http.close()
    # The subsample flag comes from the current items, not the stored text.
    packets = [{**done[i["item"]], "subsample": i.get("subsample", False)} for i in items]
    # Rewrite the snapshot in item order: one line per item, none torn.
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(json.dumps(p) + "\n" for p in packets)
    sets = (
        ("", "items", lambda p: not p.get("practice")),
        ("-subsample", "items, the 40% subsample", lambda p: p.get("subsample")),
        ("-practice", "practice items, not counted", lambda p: p.get("practice")),
    )
    for task, (suffix, kind, wanted) in ((t, s) for t in ANSWERS for s in sets):
        chosen = [p for p in packets if p["task"] == task and wanted(p)]
        name = task + suffix
        with open(os.path.join(args.out, f"packets-{name}.html"), "w", encoding="utf-8") as fh:
            fh.write(render(task, name, kind, chosen, guide_section(task)))
        with open(
            os.path.join(args.out, f"sheet-{name}.csv"), "w", encoding="utf-8", newline=""
        ) as fh:
            writer = csv.DictWriter(fh, SHEET_FIELDS)
            writer.writeheader()
            for p in chosen:
                writer.writerow(
                    {"item": p["item"], "ecosystem": p["ecosystem"], "package": p["package"]}
                )


# --- rendering -------------------------------------------------------------


def guide_section(task):
    """The task's section of RATING_GUIDE.md, verbatim."""
    text = open(
        os.path.join(os.path.dirname(__file__) or ".", "RATING_GUIDE.md"), encoding="utf-8"
    ).read()
    start = text.index(f"## Task {task}:")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else None].strip()


def esc(value):
    return html.escape("" if value is None else str(value))


def link(url):
    return f'<a href="{esc(url)}">{esc(url)}</a>'


def cell(value):
    return esc(json.dumps(value) if isinstance(value, (dict, list)) else value)


def fields_html(fields):
    rows = "".join(
        f"<tr><th>{esc(k)}</th><td>{cell(v)}</td></tr>"
        for k, v in fields.items()
        if v not in (None, "", [], {})
    )
    return f"<table>{rows}</table>" if rows else "<p><em>(nothing published)</em></p>"


def source_html(title, src):
    return (
        f'<h3>{esc(title)} <a href="{esc(src["url"])}">{esc(src["url"])}</a></h3>'
        + ("" if src.get("status") == 200 else f'<p class="warn">HTTP {esc(src.get("status"))}</p>')
        + fields_html(src.get("fields") or {})
    )


def item_html(p):
    title = " · ".join(esc(p[k]) for k in ("item", "ecosystem", "package"))
    head = f'<section id="{esc(p["item"])}"><h2>{title}</h2>'
    if p["task"] == "A":
        readme = p.get("readme")
        body = (
            source_html("Repository", p["repository"])
            + "<h3>README</h3>"
            + (f"<pre>{esc(readme)}</pre>" if readme else "<p><em>(no README)</em></p>")
            + source_html("Registry page", p["registry"])
        )
    else:
        body = ""
        for rec in p.get("osv") or []:
            body += (
                f'<h3>OSV {esc(rec["id"])} <a href="{esc(rec["url"])}">{esc(rec["url"])}</a></h3>'
                f"<p><strong>{esc(rec.get('summary'))}</strong></p><pre>{esc(rec.get('details'))}</pre>"
            )
        for rec in p.get("eol") or []:
            rows = "".join(
                "<tr>"
                + "".join(
                    f"<td>{esc(c.get(k))}</td>" for k in ("cycle", "releaseDate", "eol", "latest")
                )
                + "</tr>"
                for c in rec["cycles"]
            )
            body += (
                f"<h3>endoflife.date: {esc(rec['product'])} {link(rec['url'])}</h3><table><tr>"
                "<th>cycle</th><th>released</th><th>end of life</th><th>latest</th></tr>"
                f"{rows}</table>"
            )
        if not p["matched"]:
            total = p.get("osv_total", 0)
            shown = len(p.get("osv") or [])
            body = (
                f"<p>OSV records for this package: {total}"
                + (f" (first {shown} shown)" if total > shown else "")
                + "</p>"
                + body
                + "<h3>endoflife.date search</h3>"
                + (
                    "<ul>"
                    + "".join(
                        f'<li><a href="https://endoflife.date/{esc(n)}">{esc(n)}</a></li>'
                        for n in p["eol_search"]
                    )
                    + "</ul>"
                    if p.get("eol_search")
                    else "<p><em>(no product name contains this package's name)</em></p>"
                )
            )
        body = f"<p>Package repository: {esc(p.get('repository') or '(none)')}</p>" + body
    return head + body + "</section>"


STYLE = """
body{font:15px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem}
section{border-top:3px solid #444;margin-top:2.5rem;padding-top:.5rem}
pre{white-space:pre-wrap;background:#f6f6f6;padding:.75rem;max-height:30rem;overflow:auto}
table{border-collapse:collapse}
th,td{border:1px solid #ccc;padding:.2rem .5rem;text-align:left;vertical-align:top}
.warn{color:#a00}nav a{margin-right:.4rem}
"""


def render(task, name, kind, packets, guide):
    nav = "".join(f'<a href="#{esc(p["item"])}">{esc(p["item"])}</a>' for p in packets)
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>Task {name} rating packets</title>"
        f"<style>{STYLE}</style></head><body>"
        f"<h1>Task {task}: {len(packets)} {kind}</h1>"
        "<p>Rate what the text below says, not what you know from elsewhere. Record each answer, "
        f"with one line of evidence, in <code>sheet-{name}.csv</code>.</p>"
        f"<details open><summary>Rating guide</summary><pre>{esc(guide)}</pre></details>"
        f"<nav>{nav}</nav>" + "".join(item_html(p) for p in packets) + "</body></html>"
    )


# --- sheets ----------------------------------------------------------------


def read_sheet(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def check_sheet(rows):
    """Problems with a filled sheet, as messages; an empty list means valid."""
    problems = []
    tasks = {r["item"][:1] for r in rows}
    if len(tasks) != 1 or not tasks <= set(ANSWERS):
        return ["a sheet holds the items of one task"]
    allowed = ANSWERS[tasks.pop()]
    seen = Counter(r["item"] for r in rows)
    problems += [f"{item}: listed {n} times" for item, n in seen.items() if n > 1]
    raters = {(r.get("rater") or "").strip() for r in rows}
    if len(raters) != 1 or not next(iter(raters)):
        problems.append("every row needs the same, non-empty rater identifier")
    for r in rows:
        answer = (r.get("answer") or "").strip()
        if answer not in allowed:
            problems.append(f"{r['item']}: answer {answer!r} is not one of {', '.join(allowed)}")
        elif answer not in NO_EVIDENCE and not (r.get("evidence") or "").strip():
            problems.append(f"{r['item']}: `{answer}` needs a line of evidence")
        if not (r.get("rated_at") or "").strip():
            problems.append(f"{r['item']}: no rated_at time")
    return problems


def cohen_kappa(first, second):
    """Cohen's kappa for two raters' answers to the same items."""
    a = {r["item"]: r["answer"].strip() for r in first}
    b = {r["item"]: r["answer"].strip() for r in second}
    if set(a) != set(b) or not a:
        raise ValueError("the sheets must rate the same items")
    n = len(a)
    observed = sum(a[i] == b[i] for i in a) / n
    ca, cb = Counter(a.values()), Counter(b.values())
    expected = sum(ca[k] * cb[k] for k in ca) / (n * n)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def cmd_check(args):
    problems = check_sheet(read_sheet(args.sheet))
    for p in problems:
        print(p)
    sys.exit(1 if problems else 0)


def cmd_kappa(args):
    first, second = read_sheet(args.first), read_sheet(args.second)
    agree = sum(
        x["answer"].strip() == y["answer"].strip()
        for x, y in zip(
            sorted(first, key=lambda r: r["item"]),
            sorted(second, key=lambda r: r["item"]),
            strict=True,
        )
    )
    print(f"items {len(first)}  agree {agree}  kappa {cohen_kappa(first, second):.3f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("items")
    p.add_argument("--run", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("packets")
    p.add_argument("--out", required=True)
    p = sub.add_parser("check")
    p.add_argument("sheet")
    p = sub.add_parser("kappa")
    p.add_argument("first")
    p.add_argument("second")
    args = parser.parse_args()
    {"items": cmd_items, "packets": cmd_packets, "check": cmd_check, "kappa": cmd_kappa}[args.cmd](
        args
    )


if __name__ == "__main__":
    main()
