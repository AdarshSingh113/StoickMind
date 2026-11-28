# Round 9: A real product catalogue, with real photos

Until now every product in Glow & Co. was invented, with drawn packshots. Now the store sells **69 real skincare
products from 48 brands** (CeraVe, La Roche-Posay, Himalaya, Mamaearth, The Derma Co, Plum, Nivea, Neutrogena,
COSRX…), with their real ingredient lists and real photos, taken from
[Open Beauty Facts](https://world.openbeautyfacts.org).

---

## 1. Why this dataset

We looked for real data with real product images, and checked each **license** first, because the repo is public
and screenshots go on LinkedIn:

| Dataset | What it has | Why not / why |
|---|---|---|
| H&M (Kaggle) | real products, photos, 31M purchases | non-commercial, no redistribution: can't go in a public repo |
| Amazon Reviews 2023 | beauty products, reviews, image links | images are Amazon's; license unclear |
| UCI Online Retail II | real transactions, CC BY 4.0 | no images, gift shop, not skincare |
| **Open Beauty Facts** | real cosmetics, ingredients, photos | **open: ODbL data, CC BY-SA photos.** Allowed to share with credit |

Open Beauty Facts has no prices, stock or sales. So: **real products, simulated shoppers.** Customers and orders are
still generated, and the app says so.

---

## 2. From community data to a catalogue

`python -m kotler.seed.obf` rebuilds everything:

1. **fetch:** search by skincare category and by name ("serum", "toner"…), at most ~9 searches a minute, as Open
   Beauty Facts asks.
2. **curate:** keep products with an English name, a brand, a photo and an ingredient list.
3. **derive from the ingredient list:** salicylic acid → acne, oily skin; ceramides → dryness, dry skin;
   caffeine → puffiness. That gives skin types, concerns, key ingredients and a factual description. No AI
   involved, so nothing is invented.
4. **demo prices:** typical Indian price points by category × brand tier × size, labelled as demo everywhere.
5. **photos:** downloaded, padded to squares, and committed (1.5 MB).
6. **credits:** `kotler/seed/data/ATTRIBUTION.md` lists every product with its source link, and the store shows a
   "source" link on each product.

---

## 3. What community data looks like (and the rule each problem needed)

| Real data | Rule |
|---|---|
| Names in French, Spanish, Turkish, Dutch ("Agua micelar", "Crema Facial de Noche") | English names only: script check + common foreign words; translated tails cut off ("Lotion / Loción…") |
| Wrong products: a hair serum, a teeth whitener, vitamin D drops, a mosquito repellent, a nail-polish remover ("Dissolvant") | exclusion words, checked on the brand too ("Elseve" is hair care), and excluded category tags |
| Wrong category tags: "CeraVe Cleanser" tagged body care, a bare "Effaclar" tagged cleanser | the product type comes from the **name**; tags are only used to exclude |
| Wrong brand: an Effaclar cleanser under "Alani" | known product lines fix the brand (Effaclar → La Roche-Posay) |
| Brand twice, lowercase names, "e.l.f. Elf eye cream" | brand added once, names title-cased |
| The same product in three sizes | one per brand + name |
| "SPF20" not seen as sunscreen; "Dry Touch" read as "for dry skin" | patterns fixed, with a test for each |
| Sideways photos, a photo of the side of a box, a blurry one | a person reviewed every photo; `obf_overrides.json` rotates two and leaves two out |

**The lesson:** open data is real, and it's also messy. The value is in the cleaning rules, and each rule has a
test built from the real example that needed it (`tests/test_real_catalog.py`).

---

## 4. How the app switched over

- New databases use the real catalogue (`KOTLER_CATALOG=real`, the default). `KOTLER_CATALOG=demo` gives the old
  hand-written one.
- The **test suite** keeps the demo catalogue (`tests/conftest.py`): its tests check specific products and must
  run offline. The real catalogue has its own tests.
- Everything else was already category-based (search, routines, journeys, ML features), so it works unchanged. The
  demo inbox chat now names real products from whatever catalogue is loaded.
- The store shows each product's source link and a credit line; prompts now call Glow & Co. an online skincare
  **store** (it sells other brands).

---

## 5. Checked on the real catalogue

- **Real-model eval:** the shopping + skin-quiz suite ran on Gemini against the real products: 26 / 26. (9 cases hit
  Google's "high demand" errors on the first run and passed when re-run.)
- **Screenshots and tour** were retaken on a fresh real-catalogue database with real chats and a real campaign.
- **A bug it found:** the campaign results page crashed (500) on a campaign that *worked*. `p < 0.05 and uplift > 0`
  returns a numpy bool when the first part is true, and the API can't turn that into JSON. The old demo campaigns
  were never significant, so it never showed. The statistics now return plain Python numbers, and the test checks it.

Not affiliated with any brand shown.
