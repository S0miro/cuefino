"""Render the public Cuefino catalogue using only local inputs."""
import argparse
from datetime import date
from html import escape
import json
from pathlib import Path
import re
from string import Template
import sys
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://s0miro.github.io/cuefino/"
PRODUCT_IDS = ("cut", "script", "subtitle", "suite")
EDITIONS = {"beta": "無料ベータ", "paid": "有料版"}
LIVE_LABELS = {"beta": "無料ベータ公開中", "paid": "有料版販売中"}
FEATURE_STATES = {"development": "開発中", "candidate": "検証中", "verified": "確認済み"}
OFFER_STATES = {"development": "開発中", "preparing": "公開準備中", "paused": "配布停止中"}
SLUG = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
BOOTH_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)*booth\.pm", re.ASCII)
BOOTH_PATH = re.compile(r"/(?:ja/|en/)?items/[0-9]+/?")
MARKER = '<!-- {edge} GENERATED: {name} -->'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def keys(value, expected, location):
    require(isinstance(value, dict) and value.keys() == set(expected.split()),
            f"{location}: expected fields {expected}")


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def strings(value):
    return isinstance(value, list) and all(nonempty(item) for item in value)


def unique_strings(value):
    return strings(value) and len(set(value)) == len(value)


def iso_date(value):
    return nonempty(value) and date.fromisoformat(value).isoformat() == value


def booth_url_is_valid(value):
    if not nonempty(value) or not value.isascii() or re.search(r"[\s\x00-\x1f\x7f?#]", value):
        return False
    try:
        url = urlsplit(value)
    except ValueError:
        return False
    # Same public item-route allowlist as the original booth.js. Match the
    # whole authority so credentials, ports and misleading hostnames fail.
    host = url.netloc.lower()
    return (url.scheme == "https"
            and host != "manage.booth.pm"
            and bool(BOOTH_HOST.fullmatch(host))
            and bool(BOOTH_PATH.fullmatch(url.path)))


def validate(products, updates):
    require(isinstance(products, list), "products: expected a list")
    product_ids = []
    for product in products:
        keys(product, "id name short_name purpose summary audience workflow verification pending environment features offers related", "product")
        slug = product["id"]
        require(isinstance(slug, str) and SLUG.fullmatch(slug), "product: invalid id")
        require(slug not in product_ids, f"duplicate product id: {slug}")
        product_ids.append(slug)
        for field in ("name", "short_name", "purpose", "summary", "pending", "environment"):
            require(nonempty(product[field]), f"{slug}.{field}: expected text")
        for field in ("audience", "verification"):
            require(product[field] is None or nonempty(product[field]), f"{slug}.{field}: expected text or null")
        require(strings(product["workflow"]), f"{slug}.workflow: expected text entries")
        require(unique_strings(product["related"]), f"{slug}.related: expected unique ids")

        features = product["features"]
        require(isinstance(features, list), f"{slug}.features: expected a list")
        feature_states = {}
        for feature in features:
            keys(feature, "id name state", f"{slug}.features")
            fid = feature["id"]
            require(nonempty(fid) and SLUG.fullmatch(fid) and fid not in feature_states,
                    f"{slug}.features: invalid or duplicate feature id")
            require(nonempty(feature["name"]) and feature["state"] in tuple(FEATURE_STATES),
                    f"{slug}.{fid}: invalid name or state")
            feature_states[fid] = feature["state"]

        keys(product["offers"], "beta paid", f"{slug}.offers")
        for edition, offer in product["offers"].items():
            location = f"{slug}.offers.{edition}"
            keys(offer, "state booth_url price_jpy release_date features", location)
            state, url = offer["state"], offer["booth_url"]
            price, release_date, scope = offer["price_jpy"], offer["release_date"], offer["features"]
            require(state in (*OFFER_STATES, "live"), f"{location}: unknown state")
            if state == "live":
                require(booth_url_is_valid(url), f"{location}: live offer requires an approved public BOOTH item URL")
                require(scope, f"{location}: live offer requires a defined feature scope")
            else:
                require(url is None, f"{location}: only a live offer may contain a BOOTH URL")
            require(price is None or (type(price) is int and (price == 0 if edition == "beta" else price > 0)),
                    f"{location}: invalid yen price")
            require(release_date is None or iso_date(release_date), f"{location}: invalid release date")
            if scope is not None:
                require(unique_strings(scope) and set(scope) <= feature_states.keys(),
                        f"{location}: invalid or unknown feature ids")
                if state == "live":
                    require(all(feature_states[id_] != "development" for id_ in scope),
                            f"{location}: development feature in live scope")

    require(set(product_ids) == set(PRODUCT_IDS), "expected cut, script, subtitle and suite")
    for product in products:
        slug = product["id"]
        require(set(product["related"]) <= set(product_ids) - {slug},
                f"{slug}.related: unknown or self-referencing product")
    require(isinstance(updates, list), "updates: expected a list")
    for entry in updates:
        keys(entry, "date products title summary", "update")
        require(iso_date(entry["date"]) and nonempty(entry["title"]) and nonempty(entry["summary"]),
                "update: expected date, title and summary")
        require(unique_strings(entry["products"]) and entry["products"]
                and set(entry["products"]) <= set(product_ids), "update: invalid product ids")


def template(filename, **values):
    source = (ROOT / "tools" / "templates" / filename).read_text(encoding="utf-8")
    return Template(source).substitute(values)


def offer_label(edition, offer):
    state = offer["state"]
    return LIVE_LABELS[edition] if state == "live" else EDITIONS[edition] + OFFER_STATES[state]


def status(product):
    offers = product["offers"]
    for state in ("live", "preparing", "paused"):
        labels = [offer_label(edition, offers[edition]) for edition in EDITIONS
                  if offers[edition]["state"] == state]
        if labels:
            return "・".join(labels)
    return "将来の製品構想" if product["id"] == "suite" else "開発中"


def cards(products, prefix, two=False):
    entries = [template("card.html", id=p["id"], purpose=escape(p["purpose"]),
                        name=escape(p["name"]), summary=escape(p["summary"]),
                        status=status(p), href=f'{prefix}{p["id"]}/') for p in products]
    modifier = " two" if two else ""
    return f'<div class="overview-grid lineup-grid{modifier}">\n' + "".join(entries) + "</div>"


def product_links(products, prefix):
    return " · ".join(f'<a href="{prefix}{p["id"]}/">{escape(p["short_name"])}</a>' for p in products)


def status_summary(products, prefix):
    entries = [f'<a href="{prefix}{p["id"]}/">{escape(p["short_name"])}</a>（{status(p)}）'
               for p in products]
    return "<p>製品ごとの提供状況 · " + "、".join(entries) + "。</p>"


def comparison(products):
    headings = "".join(
        f'<th scope="col" class="product-{p["id"]}"><a href="../{p["id"]}/">{escape(p["short_name"])}</a></th>'
        for p in products
    )
    values = [
        ("目的", [escape(p["purpose"]) for p in products]),
        ("主な機能", ["、".join(escape(f["name"]) for f in p["features"]) or "検討中" for p in products]),
        ("開発状況", [escape(p["verification"] or p["pending"]) for p in products]),
        ("提供状況", [status(p) for p in products]),
    ]
    rows = []
    for label, cells in values:
        data = "".join(f"<td>{cell}</td>" for cell in cells)
        rows.append(f'<tr><th scope="row">{label}</th>{data}</tr>')
    return ('<table>\n<caption>製品比較</caption>\n'
            f'<thead><tr><th scope="col">項目</th>{headings}</tr></thead>\n'
            '<tbody>\n' + "\n".join(rows) + "\n</tbody>\n</table>")


def render_product(product, catalogue):
    features = product["features"]
    feature_names = {f["id"]: f["name"] for f in features}
    offers = product["offers"]
    summaries, links = [], []
    for edition in EDITIONS:
        offer = offers[edition]
        label = offer_label(edition, offer)
        price = offer["price_jpy"]
        price_text = f"{price:,}円" if price is not None else "価格未定"
        date_text = offer["release_date"] or "公開日未定"
        if offer["state"] == "live":
            if price is None:
                price_text = "無料" if edition == "beta" else "価格はBOOTHで確認"
            date_text = offer["release_date"] or "公開日未掲載"
        scope = "、".join(escape(feature_names[fid]) for fid in offer["features"] or [])
        summaries.append(f"<dt>{label}</dt><dd>{price_text}・{date_text}。提供範囲 · {scope or '検討中'}</dd>")
        if offer["state"] == "live":
            links.append(f'<a class="button outline" href="{escape(offer["booth_url"])}" rel="noreferrer">'
                         f'BOOTHで{EDITIONS[edition]}を見る</a>')

    feature_items = []
    for item in features:
        available = [EDITIONS[e] for e in EDITIONS if offers[e]["state"] == "live"
                     and item["id"] in (offers[e]["features"] or [])]
        tags = "・".join([FEATURE_STATES[item["state"]], *available])
        feature_items.append(f'<li>{escape(item["name"])} <small>（{tags}）</small></li>')
    sections = []
    if feature_items:
        audience = f'<p><strong>こんな方に</strong>　{escape(product["audience"])}</p>' if product["audience"] else ""
        demo = ('<p class="lineup-followup"><a href="../features/#subtitles">字幕の説明用デモを試す →</a></p>'
                if product["id"] == "subtitle" else "")
        sections.append('<section id="features" class="content-section info-block" tabindex="-1"><h2>主な機能</h2>'
                        + audience + '<ul class="lineup-list">' + "".join(feature_items) + "</ul>" + demo + "</section>")
    if product["workflow"]:
        steps = "".join(f"<li>{escape(step)}</li>" for step in product["workflow"])
        sections.append('<section id="workflow" class="content-section info-block" tabindex="-1"><h2>利用の流れ</h2>'
                        f'<ol class="lineup-list">{steps}</ol></section>')

    slug = product["id"]
    return template(
        "product.html", id=slug, canonical=f"{BASE_URL}{slug}/",
        name=escape(product["name"]), summary=escape(product["summary"]), purpose=escape(product["purpose"]),
        status=status(product), features_and_workflow="\n".join("    " + section for section in sections),
        verification=escape(product["verification"] or "検証範囲は検討中です。"),
        pending=escape(product["pending"]), environment=escape(product["environment"]),
        offer_details="<dl>" + "".join(summaries) + "</dl>", booth_links="".join(f"        {link}\n" for link in links),
        related=cards([catalogue[id_] for id_ in product["related"]], "../", two=True),
    )


def render_updates(updates, catalogue):
    entries = []
    for entry in sorted(updates, key=lambda entry: entry["date"], reverse=True):
        day = entry["date"]
        links = product_links([catalogue[id_] for id_ in entry["products"]], "../")
        entries.append('<article class="content-section info-block">'
                       f'<h2>{escape(entry["title"])}</h2><p><time datetime="{day}">{day}</time> · {links}</p>'
                       f'<p>{escape(entry["summary"])}</p></article>')
    return template("updates.html", name="更新履歴", canonical=BASE_URL + "updates/",
                    summary="Cuefinoシリーズの公開更新履歴です。",
                    entries="\n      ".join(entries) or "<p>掲載できる公開更新はまだありません。</p>")


def managed_page(path, blocks):
    source = (ROOT / path).read_text(encoding="utf-8")
    for name, content in blocks.items():
        begin = MARKER.format(edge="BEGIN", name=name)
        end = MARKER.format(edge="END", name=name)
        require(source.count(begin) == source.count(end) == 1, f"{path}: missing or duplicate {name} markers")
        start = source.index(begin) + len(begin)
        finish = source.index(end)
        require(start <= finish and "GENERATED:" not in source[start:finish], f"{path}: invalid {name} block")
        source = source[:start] + "\n" + content + "\n" + source[finish:]
    return source


def sitemap():
    root = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for route in ("", "features/", "guide/", "safety/", "about/", "faq/", "preregister/",
                  *(f"{slug}/" for slug in PRODUCT_IDS), "updates/"):
        ET.SubElement(ET.SubElement(root, "url"), "loc").text = BASE_URL + route
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8") + "\n"


def outputs(products, updates):
    catalogue = {p["id"]: p for p in products}
    main_products = [catalogue[slug] for slug in PRODUCT_IDS[:-1]]
    suite = catalogue["suite"]
    workflow = []
    for product, mark in zip(main_products, ("✂", "≡", "Aa")):
        slug = product["id"]
        workflow.append(f'<li class="product-{slug}"><a href="{slug}/">'
                        f'<span class="workflow-mark" aria-hidden="true">{mark}</span>'
                        f'<span><strong>{escape(product["short_name"])}</strong><small>{escape(product["purpose"])}</small></span>'
                        '<span aria-hidden="true">→</span></a></li>')
    suite_panel = ('<div class="suite-panel"><div>'
                   f'<p class="product-status">{status(suite)}</p><h2>{escape(suite["name"])}</h2></div>'
                   f'<div><p>{escape(suite["summary"])}</p>'
                   '<p><a href="suite/">Suite の詳細 →</a></p></div></div>')
    return {
        "index.html": managed_page("index.html", {
            "workflow": '<ul class="workflow-links">\n' + "\n".join(workflow) + "\n</ul>",
            "cards": cards(main_products, ""), "suite": suite_panel,
            "status": status_summary(products, ""),
        }),
        "features/index.html": managed_page("features/index.html", {
            "comparison": comparison(main_products), "cards": cards(main_products, "../"),
        }),
        **{f"{route}/index.html": managed_page(f"{route}/index.html", {"status": status_summary(products, "../")})
           for route in ("guide", "faq")},
        **{f"{slug}/index.html": render_product(catalogue[slug], catalogue) for slug in PRODUCT_IDS},
        "updates/index.html": render_updates(updates, catalogue),
        "sitemap.xml": sitemap(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify generated files without writing")
    args = parser.parse_args()
    try:
        products, updates = [json.loads((ROOT / "content" / name).read_text(encoding="utf-8"))
                             for name in ("products.json", "updates.json")]
        validate(products, updates)
        files = outputs(products, updates)
        stale = []
        for name, content in files.items():
            path = ROOT / name
            data = content.encode("utf-8")
            if path.exists() and path.read_bytes() == data:
                continue
            if args.check:
                stale.append(name)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        if stale:
            print("Regenerate: " + ", ".join(stale), file=sys.stderr)
            return 1
    except (ValueError, OSError, KeyError) as exc:
        print(f"Render failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
