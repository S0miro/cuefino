import copy
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools import render_site as site


class ItemLinks(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.urls = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "booth.pm" in attrs.get("href", ""):
            self.urls.append(attrs["href"])


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.products = json.loads((site.ROOT / "content/products.json").read_text(encoding="utf-8"))
        self.updates = []
        self.cut = next(product for product in self.products if product["id"] == "cut")
        self.cut["features"] = [
            {"id": "feature-1", "name": "Test feature 1", "state": "verified"},
            {"id": "feature-2", "name": "Test feature 2", "state": "candidate"},
        ]
        for product in self.products:
            for offer in product["offers"].values():
                offer.update(state="development", booth_url=None, price_jpy=None, release_date=None, features=None)
        self.cut["offers"]["beta"]["state"] = "preparing"
        self.catalogue = {product["id"]: product for product in self.products}

    def test_current_catalogue_and_reproducibility(self):
        site.validate(self.products, self.updates)
        first = site.outputs(self.products, self.updates)
        self.assertEqual(first, site.outputs(self.products, self.updates))
        self.assertNotIn("feedback/", first["sitemap.xml"])
        for html in first.values():
            self.assertFalse(ItemLinks(html).urls)

    def test_duplicate_and_unknown_ids(self):
        cases = [
            lambda products: products.append(copy.deepcopy(products[0])),
            lambda products: products[0]["related"].append("unknown"),
            lambda products: products[0]["features"].append(copy.deepcopy(products[0]["features"][0])),
            lambda products: products[0]["offers"]["beta"].update(features=["unknown"]),
        ]
        for change in cases:
            with self.subTest(change=change):
                products = copy.deepcopy(self.products)
                change(products)
                with self.assertRaises(ValueError):
                    site.validate(products, [])

    def test_update_entry_validation_and_escaping(self):
        self.updates.append({"date": "2026-12-10", "title": '<script>alert("text")</script>',
                             "summary": "a & b", "products": ["cut"]})
        self.cut["name"] = '<img src="test">'
        site.validate(self.products, self.updates)
        rendered = site.outputs(self.products, self.updates)
        self.assertIn("&lt;img src=&quot;test&quot;&gt;", rendered["cut/index.html"])
        self.assertIn("&lt;script&gt;", rendered["updates/index.html"])
        self.assertIn("a &amp; b", rendered["updates/index.html"])
        self.updates[0]["date"] = "2026-02-31"
        with self.assertRaises(ValueError):
            site.validate(self.products, self.updates)

    def test_booth_urls(self):
        valid = ["https://booth.pm/ja/items/1234", "https://example.booth.pm/items/5678"]
        invalid = ["", None, "http://booth.pm/items/1", "https://booth.pm.evil.test/items/1",
                   "https://booth.pm:443/items/1", "https://user@booth.pm/items/1",
                   "https://booth.pm/items/1?preview=1", "https://booth.pm/items/1#",
                   "https://manage.booth.pm/dashboard", "https://manage.booth.pm/items/1",
                   "https://booth.pm/items/%31",
                   " https://booth.pm/items/1", "https://booth.pm/items/1\n"]
        for url in valid + invalid:
            with self.subTest(url=url):
                self.assertEqual(site.booth_url_is_valid(url), url in valid)

    def test_offer_states_and_static_links(self):
        beta, paid = (self.cut["offers"][name] for name in ("beta", "paid"))
        self.assertIn("公開準備中", site.status(self.cut))
        beta["state"] = "development"
        self.assertEqual(site.status(self.cut), "開発中")
        beta["state"] = "paused"
        self.assertIn("配布停止中", site.status(self.cut))
        with self.assertRaises(ValueError):
            beta["booth_url"] = "https://booth.pm/items/1"
            site.validate(self.products, [])
        beta.update(state="live", features=["feature-1"])
        paid.update(state="live", booth_url="https://example.booth.pm/items/2",
                    features=["feature-2"], price_jpy=100)
        site.validate(self.products, [])
        self.assertEqual(site.status(self.cut), "無料ベータ公開中・有料版販売中")
        published = site.outputs(self.products, [])
        self.assertEqual(ItemLinks(published["cut/index.html"]).urls, [beta["booth_url"], paid["booth_url"]])
        for path in ("index.html", "features/index.html", "guide/index.html", "faq/index.html"):
            self.assertIn("無料ベータ公開中・有料版販売中", published[path])
        beta.update(state="paused", booth_url=None)
        site.validate(self.products, [])
        self.assertEqual(ItemLinks(site.render_product(self.cut, self.catalogue)).urls, [paid["booth_url"]])
        for url in (None, "https://example.test/items/1"):
            paid["booth_url"] = url
            with self.assertRaises(ValueError):
                site.validate(self.products, [])

    def test_check_detects_drift_and_render_preserves_manual_content(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("content", "tools", "features", "guide", "faq"):
                shutil.copytree(site.ROOT / name, root / name)
            shutil.copy(site.ROOT / "index.html", root / "index.html")
            command = [sys.executable, str(root / "tools/render_site.py")]
            subprocess.run(command, check=True, capture_output=True)
            manual_page = root / "index.html"
            manual_page.write_bytes(manual_page.read_bytes().replace(b'<main id="main"', b'<main data-manual="yes" id="main"'))
            stale = root / "cut/index.html"
            stale.write_text("stale", encoding="utf-8")
            result = subprocess.run([*command, "--check"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("cut/index.html", result.stderr)
            self.assertEqual(stale.read_text(encoding="utf-8"), "stale")
            subprocess.run(command, check=True, capture_output=True)
            subprocess.run([*command, "--check"], check=True, capture_output=True)
            self.assertIn(b'data-manual="yes"', manual_page.read_bytes())


if __name__ == "__main__":
    unittest.main()
