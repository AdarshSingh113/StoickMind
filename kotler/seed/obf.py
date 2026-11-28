"""Real skincare catalogue from Open Beauty Facts (https://world.openbeautyfacts.org).

Open Beauty Facts is a free, open database of cosmetic products: names, brands, ingredient lists and photos,
contributed by people around the world. The data is under the Open Database License (ODbL) and the photos under
Creative Commons Attribution-ShareAlike. So we may use and redistribute them, as long as we give credit and keep
the same license for this derived catalogue (see kotler/seed/data/ATTRIBUTION.md).

What this module does (run it to rebuild the catalogue; the app never needs the network for this):

    python -m kotler.seed.obf

1. fetch    search Open Beauty Facts by skincare category and by name ("serum", "toner"...), politely
            (at most ~9 searches a minute, as they ask)
2. curate   keep products with an English name, a brand, a front photo and an ingredient list; map them onto our
            categories; drop duplicates (the same product in another size), makeup, hair, baby and hand care
3. derive   skin types, concerns and key ingredients FROM THE INGREDIENT LIST (salicylic acid -> acne, oily...),
            a factual description, and a demo price (Open Beauty Facts has no prices: they're labelled as demo)
4. images   download each front photo, pad it to a square on white, save it next to the drawn packshots
5. write    kotler/seed/data/real_catalog.json, one record per product, with its source link

Honest limits: Open Beauty Facts is community data. Names, brands and ingredient lists can be wrong or out of date,
and there are no prices, stock or ratings. Those come from our simulator and are labelled as demo.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "real_catalog.json"
MEDIA = HERE.parent / "web" / "media" / "products" / "obf"
OVERRIDES = HERE / "data" / "obf_overrides.json"      # photos a person reviewed: rotate or leave out
SITE = "https://world.openbeautyfacts.org"
UA = {"User-Agent": "KotlerAI-catalog-import/1.0 (open-source learning project)"}
FIELDS = ("code,product_name,product_name_en,brands,image_front_url,ingredients_text,ingredients_text_en,quantity,"
          "categories_tags,lang,unique_scans_n")

CATEGORY_QUERIES = ["en:cleansers", "en:facial-creams", "en:sunscreen", "en:lip-balms", "en:body-creams"]
TERM_QUERIES = ["serum", "niacinamide", "vitamin c", "toner", "eye cream", "face wash", "moisturiser", "body lotion",
                "hyaluronic"]
# How many products per category in the catalogue: enough choice for the agents, small enough to commit photos.
QUOTA = {"face_wash": 10, "moisturizer": 12, "serum": 12, "sunscreen": 10, "toner": 6, "lip_care": 6,
         "eye_care": 5, "body_care": 8}


# ------------------------------------------------------------------ 1. fetch
def fetch(pause: float = 7.0) -> dict[str, dict]:
    import requests
    found: dict[str, dict] = {}

    def keep(products):
        for p in products:
            found.setdefault(p["code"], p)

    for tag in CATEGORY_QUERIES:
        for page in (1, 2):
            r = requests.get(f"{SITE}/api/v2/search", headers=UA, timeout=120, params={
                "categories_tags": tag, "fields": FIELDS, "page_size": 100, "page": page, "sort_by": "unique_scans_n",
                "states_tags": "en:front-photo-selected"})
            r.raise_for_status()
            keep(r.json().get("products", []))
            time.sleep(pause)
    for term in TERM_QUERIES:
        r = requests.get(f"{SITE}/cgi/search.pl", headers=UA, timeout=120, params={
            "search_terms": term, "search_simple": 1, "action": "process", "json": 1, "page_size": 100,
            "fields": FIELDS, "sort_by": "unique_scans_n"})
        r.raise_for_status()
        keep(r.json().get("products", []))
        time.sleep(pause)
    return found


# ------------------------------------------------------------------ 2. curate
EXCLUDE = re.compile(r"\b(hand|hands|foot|feet|baby|babies|kids?|hair|shampoo|conditioner|deodorant|anti-?perspirant|"
                     r"mascara|foundation|concealer|lipstick|lip ?gloss|eyeliner|eyeshadow|nail|tooth|mouthwash|"
                     r"perfume|parfum|eau de|shav\w*|after ?shave|beard|tattoo|intimate|tampon|soap bar|dog|cat|"
                     r"self[- ]tan\w*|tanning|bronz\w*|makeup|make-up|primer|blush|powder|cushion|bb cream|cc cream|"
                     r"sample|travel size|mini|set|kit|bundle|refill|teeth|elseve|elvive|d3|supplement|capsules?|"
                     r"mosquito|moustiques?|insect|repellent|dissolvant|polish|remover|wipes|pads|respectissime|"
                     r"bebe|bébé|skin so soft)\b", re.I)
EXCLUDE_TAGS = re.compile(r"make-?up-removers|hair|baby|babies|children|insect|repellent|nail|tooth|food-supplements|"
                          r"deodorant|shaving|perfume|fragrances", re.I)
# Open Beauty Facts is multilingual: many names are French, Spanish, Dutch, Turkish... We want English ones.
FOREIGN = re.compile(r"\b(crema|crème|creme de|soin|visage|peaux?|lèvres|hydratant\w*|nettoyant|démaquillant|lait|"
                     r"agua|micelar|loción|hidratante|facial de|noche|día|para|piel|solar|protector|protección|"
                     r"gesicht\w*|feuchtigkeit\w*|pflege|nacht\w*|tagescreme|reinigung\w*|für|und|mit|"
                     r"dag|nachtcreme|gezicht|huid|reinigings\w*|yüz|krem|canlandırıcı|canlandirici|temizleyici|"
                     r"viso|idratante|detergente|corpo|mizellen\w*|douceur|et|du|des|avec|sans|aux?|fps|toque|seco)\b",
                     re.I)
# Product lines that belong to one brand: fixes community entries like "Effaclar ... by Alani".
LINE_BRANDS = {"effaclar": "La Roche-Posay", "anthelios": "La Roche-Posay", "cicaplast": "La Roche-Posay",
               "toleriane": "La Roche-Posay", "lipikar": "La Roche-Posay", "liftactiv": "Vichy", "minéral 89": "Vichy",
               "revitalift": "L'Oréal Paris", "sensibio": "Bioderma", "hydrabio": "Bioderma", "atoderm": "Bioderma"}
CATEGORY_RULES = [   # first match wins: the most specific words first
    ("sunscreen", r"\bspf|sunscreen|sun ?cream|sun ?screen|sun ?lotion|sun ?fluid|\buv\b|anthelios|sun protect"),
    ("eye_care", r"\beye\b|eyes|under[- ]eye|eye contour"),
    ("lip_care", r"\blip\b|lips|lip balm|chapstick|lip care"),
    ("body_care", r"\bbody\b|body butter|body milk"),
    ("toner", r"\btoner\b|\btonic\b|toning"),
    ("serum", r"\bserum\b|\bessence\b|ampoule|booster|concentrate"),
    ("face_wash", r"cleans\w*|face ?wash|facial wash|foaming|micellar|wash gel|cleanser"),
    ("moisturizer", r"moistur\w*|\bcream\b|creme|gel[- ]cream|lotion|hydrat\w*|\bbalm\b|day care|night care|emulsion"),
]
FACE_HINT = re.compile(r"face|facial|\bday\b|night|moistur", re.I)

KNOWN_BRANDS = {"cerave": "CeraVe", "la roche-posay": "La Roche-Posay", "bioderma": "Bioderma", "nivea": "Nivea",
                "neutrogena": "Neutrogena", "cetaphil": "Cetaphil", "garnier": "Garnier", "himalaya": "Himalaya",
                "cosrx": "COSRX", "eucerin": "Eucerin", "vaseline": "Vaseline", "the ordinary": "The Ordinary",
                "l'oréal paris": "L'Oréal Paris", "l'oreal paris": "L'Oréal Paris", "burt's bees": "Burt's Bees",
                "blistex": "Blistex", "avène": "Avène", "avene": "Avène", "vichy": "Vichy", "olay": "Olay",
                "simple": "Simple", "dove": "Dove", "carmex": "Carmex", "aveeno": "Aveeno", "bioré": "Bioré",
                "hada labo tokyo": "Hada Labo Tokyo", "paula's choice": "Paula's Choice", "mixa": "Mixa",
                "uriage": "Uriage", "svr": "SVR", "isntree": "Isntree", "beauty of joseon": "Beauty of Joseon",
                "some by mi": "Some By Mi", "skin1004": "SKIN1004", "anua": "Anua", "round lab": "Round Lab",
                "pond's": "Pond's", "ponds": "Pond's", "lakmé": "Lakmé", "lakme": "Lakmé", "mamaearth": "Mamaearth",
                "minimalist": "Minimalist", "plum": "Plum", "biotique": "Biotique", "lotus herbals": "Lotus Herbals",
                "torriden": "Torriden", "the derma co": "The Derma Co", "byoma": "BYOMA", "tonymoly": "TONYMOLY",
                "elf": "e.l.f.", "e.l.f.": "e.l.f.", "kiehl's": "Kiehl's", "skin1004": "SKIN1004", "nuxe": "Nuxe"}
# Rough price tiers for the DEMO prices (Open Beauty Facts has none). Dermatology brands cost more than mass brands.
PREMIUM = {"La Roche-Posay", "Avène", "Bioderma", "Eucerin", "Vichy", "Uriage", "SVR", "Paula's Choice", "CeraVe",
           "Cetaphil", "Kiehl's", "Clinique"}
MASS = {"Nivea", "Vaseline", "Himalaya", "Dove", "Pond's", "Garnier", "Blistex", "Carmex", "Mixa", "Biotique",
        "Lotus Herbals", "Simple"}
# Typical Indian online prices (₹), so budget questions ("moisturizer under 500") have real answers.
BASE_PRICE = {"face_wash": 299, "moisturizer": 399, "serum": 549, "sunscreen": 449, "toner": 349, "lip_care": 149,
              "eye_care": 549, "body_care": 349}
TYPICAL_SIZE = {"face_wash": 150, "moisturizer": 50, "serum": 30, "sunscreen": 50, "toner": 200, "lip_care": 5,
                "eye_care": 15, "body_care": 250}


def _brand(raw: str | None, name: str = "") -> str | None:
    for line, brand in LINE_BRANDS.items():
        if line in name.lower():
            return brand
    first = (raw or "").split(",")[0].strip()
    if not first:
        return None
    key = first.lower().replace("’", "'")
    known = KNOWN_BRANDS.get(key) or KNOWN_BRANDS.get(key.rstrip("."))
    first = first.rstrip(".") if not known else first
    if known:
        return known
    return first.title() if first.islower() or (first.isupper() and len(first) > 5) else first


def _english(text: str) -> bool:
    """Latin script, mostly plain ASCII (allows é, ®, ™...). Rejects Turkish/Cyrillic/CJK product names."""
    if not text or re.search(r"[Ѐ-ӿ؀-ۿ぀-ヿ一-鿿가-힯ğışĞİŞ]", text):
        return False
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) > 0.9


def _clean_name(name: str, brand: str) -> str:
    name = re.split(r"\s+/\s+|\s+\(|\s+-\s+(?=[A-Z][a-z]+ [a-z])", name.replace("’", "'"))[0]   # drop translated tails
    name = re.sub(r"\s+", " ", name).strip(" -–|,")
    name = re.sub(r"\b\d+[.,]?\d*\s?(ml|g|oz|fl\.? ?oz)\b", "", name, flags=re.I).strip(" -–,")
    if name.isupper() or name.islower():
        name = name.title()
    name = re.sub(rf"^{re.escape(brand)}\s*[-–:]?\s*", "", name, flags=re.I)   # we add the brand once, ourselves
    plain = re.sub(r"[^a-z0-9]", "", brand.lower())
    first, _, rest = name.partition(" ")
    if rest and re.sub(r"[^a-z0-9]", "", first.lower()) == plain:          # "e.l.f." + "Elf eye cream"
        name = rest
    name = f"{brand} {name}" if name else brand
    if len(name) > 70:
        name = name[:70].rsplit(" ", 1)[0]
    return re.sub(r"\s+", " ", name).strip(" -–,")


def _size(q: str | None) -> tuple[str, float | None]:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(ml|g|gr|grams?)\b", q or "", re.I)
    if not m:
        return "", None
    value = float(m.group(1).replace(",", "."))
    unit = "ml" if m.group(2).lower() == "ml" else "g"
    return f"{round(value) if value >= 10 else value:g} {unit}", value


def category(name: str, tags: list[str], brand: str = "") -> str | None:
    """The product type comes from its NAME. Community category tags are only used to exclude things: they put
    'CeraVe Cleanser' in body care and a bare 'Effaclar' in cleansers."""
    if EXCLUDE.search(f"{brand} {name}") or any(EXCLUDE_TAGS.search(t) for t in tags):
        return None                    # the brand counts too: "Elseve" (hair care) + "Hydra Hyaluronic Serum"
    for cat, pattern in CATEGORY_RULES:
        if re.search(pattern, name, re.I):
            if cat == "moisturizer" and not FACE_HINT.search(name) and "en:facial-creams" not in tags:
                return None          # "cream" alone could be anything
            return cat
    return None


# ------------------------------------------------------------------ 3. derive (from the ingredient list)
# INCI pattern -> (key ingredient shown to customers, concerns it's chosen for, skin types it suits)
ACTIVES = [
    (r"salicylic acid", "salicylic acid", ["acne", "blackheads"], ["oily", "combination"]),
    (r"niacinamide", "niacinamide", ["large pores", "oiliness", "uneven tone"], ["oily", "combination", "normal"]),
    (r"ascorbic acid|ascorbyl|ascorbate", "vitamin C", ["dullness", "dark spots"], ["normal", "combination"]),
    (r"retinol|retinal\b|retinyl", "retinol", ["fine lines", "texture"], ["normal", "combination"]),
    (r"hyaluronic|hyaluronate", "hyaluronic acid", ["dehydration"], ["all"]),
    (r"ceramide", "ceramides", ["dryness", "damaged barrier"], ["dry", "sensitive"]),
    (r"glycolic acid", "glycolic acid", ["texture", "dullness"], ["normal", "oily"]),
    (r"lactic acid", "lactic acid", ["texture", "dryness"], ["normal", "dry"]),
    (r"azelaic acid", "azelaic acid", ["redness", "acne"], ["sensitive", "oily"]),
    (r"arbutin|tranexamic", "alpha arbutin", ["dark spots", "pigmentation"], ["all"]),
    (r"zinc (pca|gluconate|sulfate)|zinc oxide", "zinc", ["oiliness"], ["oily"]),
    (r"centella|madecassoside|asiaticoside", "centella", ["redness", "irritation"], ["sensitive"]),
    (r"panthenol", "panthenol", ["irritation"], ["sensitive", "dry"]),
    (r"allantoin", "allantoin", ["irritation"], ["sensitive"]),
    (r"aloe barbadensis|aloe vera", "aloe vera", ["irritation", "sunburn"], ["all"]),
    (r"urea", "urea", ["dryness", "rough skin"], ["dry"]),
    (r"shea butter|butyrospermum", "shea butter", ["dryness"], ["dry"]),
    (r"squalane", "squalane", ["dryness"], ["dry", "normal"]),
    (r"caffeine", "caffeine", ["puffiness", "dark circles"], ["all"]),
    (r"tea tree|melaleuca", "tea tree", ["acne"], ["oily"]),
    (r"azadirachta|neem", "neem", ["acne"], ["oily"]),
    (r"snail secretion", "snail mucin", ["dehydration", "texture"], ["all"]),
    (r"petrolatum|paraffinum liquidum|mineral oil", "petrolatum", ["dryness"], ["dry"]),
    (r"glycerin", "glycerin", ["dehydration"], ["all"]),
]
_ACT = [(re.compile(p, re.I), k, c, s) for p, k, c, s in ACTIVES]
NAME_SKIN = [(r"oily|acne|blemish|effaclar|mattif|oil[- ]control|oil[- ]free|pores?", ["oily", "combination"]),
             (r"dry skin|very dry|for dry|nourish|xera|intens", ["dry"]),     # not "Dry Touch"
             (r"sensitive|calm|sooth|toleriane|cicaplast|gentle|fragrance[- ]free|hypoallergenic", ["sensitive"]),
             (r"normal to dry", ["normal", "dry"]), (r"normal to oily|combination", ["combination", "normal"])]
CATEGORY_CONCERN = {"sunscreen": ["sun protection", "tan"], "lip_care": ["dry lips"], "eye_care": ["dark circles"],
                    "body_care": ["dryness"], "face_wash": [], "moisturizer": [], "serum": [], "toner": []}
NOUN = {"face_wash": "face cleanser", "moisturizer": "face moisturizer", "serum": "face serum",
        "sunscreen": "sunscreen", "toner": "toner", "lip_care": "lip care product", "eye_care": "eye cream",
        "body_care": "body care product"}
USAGE = {"face_wash": "Massage onto damp skin morning and evening, then rinse.",
         "moisturizer": "Apply to clean skin morning and/or evening.",
         "serum": "Apply a few drops to clean skin before moisturizer.",
         "sunscreen": "Apply generously as the last morning step; reapply every 2 hours in the sun.",
         "toner": "Apply after cleansing with a cotton pad or your hands.",
         "lip_care": "Apply to lips as often as needed.",
         "eye_care": "Pat gently around the eye area, morning and evening.",
         "body_care": "Apply to the body after a shower."}


def derive(name: str, cat: str, inci: str) -> dict:
    actives, concerns, skins = [], list(CATEGORY_CONCERN[cat]), []
    for pattern, key, cons, sk in _ACT:
        if pattern.search(inci) or pattern.search(name):
            actives.append(key)
            concerns += cons
            skins += sk
    for pattern, sk in NAME_SKIN:
        if re.search(pattern, name, re.I):
            skins = sk + skins            # what the product says about itself comes first
    skins = [s for s in dict.fromkeys(skins) if s != "all"][:3] or ["all"]
    spf = re.search(r"spf\s?(\d{2})", name, re.I)
    if spf:
        actives.insert(0, f"SPF {spf.group(1)}")
    return {"key_ingredients": list(dict.fromkeys(actives))[:4], "concerns": list(dict.fromkeys(concerns))[:3],
            "skin_types": skins}


def describe(p: dict) -> str:
    s = p["skin_types"]
    skin = "all skin types" if s == ["all"] else f"{', '.join(s[:-1]) + ' and ' if len(s) > 1 else ''}{s[-1]} skin"
    parts = [f"A {NOUN[p['category']]} from {p['brand']} for {skin}."]
    if p["key_ingredients"]:
        parts.append(f"Key ingredients: {', '.join(p['key_ingredients'])}.")
    if p["concerns"]:
        parts.append(f"Chosen for: {', '.join(p['concerns'])} (based on its ingredients).")
    parts.append(USAGE[p["category"]])
    return " ".join(parts)


def demo_price(code: str, cat: str, brand: str, size: float | None) -> tuple[float, float]:
    """Deterministic DEMO price in rupees: category base x brand tier x size, rounded to ..49 / ..99."""
    tier = 1.5 if brand in PREMIUM else 0.7 if brand in MASS else 1.0
    scale = min(max(((size or TYPICAL_SIZE[cat]) / TYPICAL_SIZE[cat]) ** 0.5, 0.7), 1.6)
    raw = BASE_PRICE[cat] * tier * scale
    price = max(99, round(raw / 50) * 50 - 1)
    h = int(hashlib.sha256(code.encode()).hexdigest(), 16)
    mrp = price if h % 3 == 0 else round(price * (1.1 + (h % 7) / 50) / 50) * 50 - 1
    return float(price), float(max(mrp, price))


def overrides() -> dict:
    return json.loads(OVERRIDES.read_text()) if OVERRIDES.exists() else {"rotate": {}, "exclude": {}}


def curate(raw: dict[str, dict], quota: dict[str, int] = QUOTA) -> list[dict]:
    pool: dict[str, list[dict]] = {c: [] for c in quota}
    excluded = overrides().get("exclude", {})
    seen: set[tuple[str, str]] = set()
    # Products with a known size first (a price needs one), then the most scanned (popular, better checked).
    for p in sorted(raw.values(), key=lambda p: (not _size(p.get("quantity"))[1], -(p.get("unique_scans_n") or 0))):
        if p["code"] in excluded:
            continue
        name = p.get("product_name_en") or (p.get("product_name") if p.get("lang") == "en" else None)
        inci = p.get("ingredients_text_en") or p.get("ingredients_text") or ""
        brand = _brand(p.get("brands"), name or "")
        image = p.get("image_front_url")
        if not (name and brand and image and _english(name) and _english(brand) and len(inci) > 40 and _english(inci)):
            continue
        if FOREIGN.search(re.split(r"\s+/\s+|\s+\(", name)[0]):
            continue
        cat = category(name, p.get("categories_tags") or [], brand)
        if cat is None:
            continue
        name = _clean_name(name, brand)
        key = (brand.lower(), re.sub(r"[^a-z]", "", name.lower()))
        if key in seen or len(name) < len(brand) + 4:
            continue                       # same product in another size, or just "Brand Cream"
        seen.add(key)
        size_label, size = _size(p.get("quantity"))
        price, mrp = demo_price(p["code"], cat, brand, size)
        item = {"code": p["code"], "name": name, "brand": brand, "category": cat, "size": size_label or "1 unit",
                "price": price, "mrp": mrp, **derive(name, cat, inci), "ingredients": inci[:1500],
                "source_url": f"{SITE}/product/{p['code']}", "image_source_url": _photo_url(image)}
        item["description"] = describe(item)
        pool[cat].append(item)
    out = []
    for cat, n in quota.items():
        per_brand: dict[str, int] = {}
        for item in pool[cat]:          # most scanned first, at most 3 per brand per category: variety
            if per_brand.get(item["brand"], 0) < 3 and sum(1 for o in out if o["category"] == cat) < n:
                per_brand[item["brand"]] = per_brand.get(item["brand"], 0) + 1
                out.append(item)
    return out


def _photo_url(url: str) -> str:
    """Ask for the 400px version of the front photo (smaller download, plenty for product cards)."""
    return re.sub(r"\.(\d+|full)\.jpg$", ".400.jpg", url)


# ------------------------------------------------------------------ 4. images + 5. write
def slug(item: dict) -> str:
    return f"obf-{item['code']}"


def save_photo(content: bytes, path: Path, size: int = 480, rotate: int = 0) -> None:
    """Pad to a square on white, so cards show the whole product (photos come in every shape)."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(content))).convert("RGB")   # phone photos store rotation
    if rotate:
        im = im.rotate(rotate, expand=True)                                          # reviewed by a person
    im.thumbnail((size - 40, size - 40))
    canvas = Image.new("RGB", (size, size), "white")
    canvas.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
    canvas.save(path, "JPEG", quality=84, optimize=True, progressive=True)


def download_images(items: list[dict], pause: float = 0.5) -> list[dict]:
    import requests
    MEDIA.mkdir(parents=True, exist_ok=True)
    rotations = overrides().get("rotate", {})
    ok = []
    for item in items:
        path = MEDIA / f"{slug(item)}.jpg"
        if not path.exists():
            r = requests.get(item["image_source_url"], headers=UA, timeout=60)
            if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
                continue
            try:
                save_photo(r.content, path, rotate=int(rotations.get(item["code"], 0)))
            except Exception:
                continue                   # a broken image: leave the product out rather than show nothing
            time.sleep(pause)
        item["image_url"] = f"/media/products/obf/{slug(item)}.jpg"
        ok.append(item)
    return ok


def write(items: list[dict]) -> None:
    DATA.parent.mkdir(parents=True, exist_ok=True)
    payload = {"source": "Open Beauty Facts (https://world.openbeautyfacts.org)",
               "license": "Data: Open Database License (ODbL) 1.0. Photos: Creative Commons BY-SA. "
                          "See kotler/seed/data/ATTRIBUTION.md.",
               "prices": "Demo prices in INR, generated by kotler.seed.obf.demo_price. Open Beauty Facts has no prices.",
               "products": items}
    DATA.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")


ATTRIBUTION = HERE / "data" / "ATTRIBUTION.md"


def write_attribution(items: list[dict]) -> None:
    lines = [
        "# Real product catalogue: credits and license",
        "",
        "The real skincare catalogue (`real_catalog.json`) and its photos (`kotler/web/media/products/obf/`) come from",
        "[Open Beauty Facts](https://world.openbeautyfacts.org), a free, collaborative database of cosmetic products.",
        "",
        "- **Product data** © Open Beauty Facts contributors, available under the",
        "  [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Individual contents",
        "  under the [Database Contents License](https://opendatacommons.org/licenses/dbcl/1-0/). This derived",
        "  catalogue is shared under the same ODbL license.",
        "- **Product photos** © their contributors on Open Beauty Facts, under",
        "  [Creative Commons Attribution-ShareAlike](https://creativecommons.org/licenses/by-sa/3.0/). We padded them",
        "  to squares and rotated two that were uploaded sideways; the edited photos are shared under the same license.",
        "",
        "What is ours, not theirs: the categories, skin types, concerns and descriptions were derived from the names",
        "and ingredient lists by `kotler/seed/obf.py`. **Prices, stock and ratings are demo values**: Open Beauty Facts",
        "has none. Brand names and logos belong to their owners; this project is not affiliated with any of them.",
        "",
        "Rebuild: `python -m kotler.seed.obf`",
        "",
        "| Product | Source |",
        "|---|---|",
    ]
    lines += [f"| {i['name'].replace('|', '/')} | [{i['code']}]({i['source_url']}) |" for i in items]
    ATTRIBUTION.write_text("\n".join(lines) + "\n")


def load() -> list[dict]:
    """The committed real catalogue (empty list if it was never imported)."""
    if not DATA.exists():
        return []
    return json.loads(DATA.read_text())["products"]


def main(argv: list[str] | None = None) -> None:
    import argparse
    ap = argparse.ArgumentParser(description="Import a real skincare catalogue from Open Beauty Facts.")
    ap.add_argument("--raw", help="use a saved search result (JSON) instead of fetching")
    ap.add_argument("--save-raw", help="save the search results here")
    args = ap.parse_args(argv)
    raw = json.loads(Path(args.raw).read_text()) if args.raw else fetch()
    if args.save_raw:
        Path(args.save_raw).write_text(json.dumps(raw))
    items = download_images(curate(raw))
    write(items)
    write_attribution(items)
    by = {}
    for i in items:
        by[i["category"]] = by.get(i["category"], 0) + 1
    print(f"{len(items)} products from {len({i['brand'] for i in items})} brands: {by}")


if __name__ == "__main__":
    main()
