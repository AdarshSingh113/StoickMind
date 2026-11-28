"""The real skincare catalogue from Open Beauty Facts: the committed data, the curation rules (each one learned from
real community data), and the app running on it."""

import io
import json
import re
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kotler import db
from kotler.seed import obf
from kotler.seed.generate import generate

ROOT = Path(__file__).resolve().parent.parent
ITEMS = obf.load()


# ------------------------------------------------------------------ the committed data
def test_catalogue_is_complete_and_credited():
    assert len(ITEMS) >= 60 and {i["category"] for i in ITEMS} == set(obf.QUOTA)
    for i in ITEMS:
        assert i["name"] and i["brand"] and i["description"] and i["ingredients"], i["code"]
        assert 0 < i["price"] <= i["mrp"], i["code"]
        assert re.fullmatch(r"https://world\.openbeautyfacts\.org/product/\d+", i["source_url"])
        assert (ROOT / "kotler/web" / i["image_url"].lstrip("/")).is_file(), i["image_url"]
    photos = {p.stem for p in obf.MEDIA.glob("*.jpg")}
    assert photos == {obf.slug(i) for i in ITEMS}                         # no stray or missing photos
    credits = (ROOT / "kotler/seed/data/ATTRIBUTION.md").read_text()
    assert "ODbL" in credits and "CC BY-SA" not in credits or "ShareAlike" in credits
    assert all(i["source_url"] in credits for i in ITEMS)
    meta = json.loads(obf.DATA.read_text())
    assert "Demo prices" in meta["prices"] and "ODbL" in meta["license"]


def test_reviewed_overrides_are_applied():
    excluded = obf.overrides()["exclude"]
    assert excluded and not {i["code"] for i in ITEMS} & set(excluded)


# ------------------------------------------------------------------ curation rules (from real data)
def raw(code, name, brands="Brand", tags=(), inci="Aqua, Glycerin, Niacinamide, Sodium Hyaluronate, Phenoxyethanol",
        quantity="50 ml", lang="en", scans=10):
    return {code: {"code": code, "product_name": name, "brands": brands, "categories_tags": list(tags), "lang": lang,
                   "ingredients_text": inci, "quantity": quantity, "unique_scans_n": scans,
                   "image_front_url": f"https://images.openbeautyfacts.org/images/products/{code}/front_en.5.full.jpg"}}


@pytest.mark.parametrize("name,brand,tags,expect", [
    ("Cleanser", "CeraVe", ["en:body-creams"], "face_wash"),                # type from the NAME, not community tags
    ("Effaclar", "La Roche-Posay", ["en:cleansers"], None),                  # a bare line name says nothing
    ("Sun Protect & Moisture, SPF20", "Nivea", [], "sunscreen"),             # SPF written without a space
    ("Hydra Hyaluronic Serum", "Elseve", [], None),                           # hair care
    ("V34 Teeth Brightening Colour Corrector", "Angel", [], None),
    ("Lotion anti-moustiques", "Cinq sur cinq", [], None),
    ("Agua micelar", "Garnier", [], None),                                  # not English
    ("Crema Facial de Noche", "Eucerin", ["en:facial-creams"], None),
    ("Ultra Facial Cream", "Kiehl's", ["en:facial-creams"], "moisturizer"),
    ("Body Toner Pistachio", "Knock", [], "body_care"),
    ("Eye Make Up Remover Pads", "Simple", [], None),
])
def test_curation_rules(name, brand, tags, expect):
    items = obf.curate(raw("1", name, brand, tags), quota={c: 5 for c in obf.QUOTA})
    assert (items[0]["category"] if items else None) == expect


def test_brand_fixes_names_and_duplicates():
    data = {**raw("1", "Effaclar Purifying Foaming Gel Cleanser for Oily Skin", "Alani"),        # wrong brand
            **raw("2", "L’Oréal Paris Revitalift Serum", "L'oréal paris"),                        # brand twice
            **raw("3", "CeraVe Foaming Cleanser 236 ml", "CeraVe", quantity="236 ml", scans=50),
            **raw("4", "CeraVe Foaming Cleanser 473 ml", "CeraVe", quantity="473 ml", scans=5),   # same, other size
            **raw("5", "elf eye cream", "e.l.f.", quantity="14 g")}
    by = {i["code"]: i for i in obf.curate(data, quota={c: 9 for c in obf.QUOTA})}
    assert by["1"]["brand"] == "La Roche-Posay"
    assert by["2"]["name"] == "L'Oréal Paris Revitalift Serum"
    assert "3" in by and "4" not in by
    assert by["5"]["name"] == "e.l.f. Eye Cream"


def test_derived_from_ingredients():
    acne = obf.derive("Anti-acne serum", "serum", "Aqua, Salicylic Acid, Niacinamide")
    assert "salicylic acid" in acne["key_ingredients"] and "acne" in acne["concerns"] and "oily" in acne["skin_types"]
    dry = obf.derive("Barrier cream for dry skin", "moisturizer", "Aqua, Ceramide NP, Butyrospermum Parkii Butter")
    assert dry["skin_types"][0] == "dry" and "ceramides" in dry["key_ingredients"]
    sun = obf.derive("Sun Protect & Dry Touch SPF50", "sunscreen", "Aqua, Glycerin")
    assert sun["key_ingredients"][0] == "SPF 50" and "dry" not in sun["skin_types"] and "tan" in sun["concerns"]


def test_demo_prices_are_deterministic_and_sensible():
    a = obf.demo_price("123", "serum", "CeraVe", 30)
    assert a == obf.demo_price("123", "serum", "CeraVe", 30)
    assert obf.demo_price("1", "lip_care", "Vaseline", 10)[0] < obf.demo_price("1", "serum", "Vichy", 30)[0]
    assert all(p >= 99 and str(int(p)).endswith("49") or str(int(p)).endswith("99") for p, _ in [a])


def test_photos_are_squared_and_rotated(tmp_path):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (200, 100), "red").save(buf, "JPEG")
    obf.save_photo(buf.getvalue(), tmp_path / "a.jpg", size=120, rotate=90)
    im = Image.open(tmp_path / "a.jpg")
    assert im.size == (120, 120) and im.getpixel((60, 60))[0] > 200 and im.getpixel((5, 60)) == (255, 255, 255)


# ------------------------------------------------------------------ the app on the real catalogue
@pytest.fixture
def real_db(tmp_path, monkeypatch):
    path = tmp_path / "real.db"
    monkeypatch.setattr("kotler.config.DB_PATH", path)
    for k in ("KOTLER_ADMIN_PASSWORD", "RENDER", "KOTLER_PRODUCTION"):
        monkeypatch.delenv(k, raising=False)
    generate(n_customers=80, months=3, seed=3, end_date=datetime(2026, 11, 14), db_path=path, catalog_name="real")
    db.ensure_schema(path)
    return path


def test_generated_database_uses_real_products(real_db):
    rows = db.query_df("SELECT name, brand, source_url, image_url FROM products")
    assert len(rows) == len(ITEMS) and rows.brand.notna().all() and rows.source_url.str.contains("openbeautyfacts").all()
    assert db.query_one("SELECT COUNT(*) AS n FROM order_items")["n"] > 50


def test_agent_search_finds_real_products(real_db):
    from kotler.agent.tools import ToolContext, search_products
    r = search_products(ToolContext(), category="moisturizer", skin_type="dry", max_price=500)
    assert r["products"] and all(p["price_inr"] <= 500 for p in r["products"])
    names = {p["name"] for p in search_products(ToolContext(), category="sunscreen")["products"]}
    assert names <= {i["name"] for i in ITEMS if i["category"] == "sunscreen"}


def test_store_credits_the_source_and_demo_chat_names_real_products(real_db):
    from kotler import server
    from kotler.api import auth
    auth._attempts.clear()
    c = TestClient(server.app)
    page = c.get("/store").text
    assert "Open Beauty Facts" in page and 'class="src"' in page and "demo values" in page
    c.post("/api/v1/auth/login", json={"password": "kotler"})
    c.post("/api/v1/inbox/demo")
    kavya = next(x for x in c.get("/api/v1/inbox").json()["conversations"] if x["agent_slug"] == "kavya")
    text = " ".join(m["text"] for m in c.get(f"/api/v1/inbox/{kavya['channel']}/{kavya['external_id']}").json()["messages"])
    assert any(i["name"] in text for i in ITEMS)
