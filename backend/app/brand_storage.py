from dataclasses import dataclass
import json
import re
from typing import Optional
import unicodedata
import httpx

from .schemas import StorageLocation


@dataclass(frozen=True)
class BrandStorageRule:
    id: str
    display_brand: str
    brand_aliases: tuple[str, ...]
    recommended_storage: StorageLocation
    instructions: str
    product_keywords: tuple[str, ...] = ()
    exclude_keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class BrandStorageMatch:
    rule: BrandStorageRule
    recommended_storage: StorageLocation
    instructions: str
    is_specific: bool  # True when matched both brand and specific product line


def _normalize_text(text: str) -> str:
    """Lowercase, strip accents, and normalize punctuation to spaces."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    # Preserve possessives like Hellmann's -> hellmanns as well as spacing
    compact_apos = re.sub(r"['’`]", "", ascii_text.lower())
    cleaned = re.sub(r"[^a-z0-9\s]", " ", compact_apos)
    return re.sub(r"\s+", " ", cleaned).strip()


def _contains_phrase(haystack_norm: str, phrase: str) -> bool:
    if not haystack_norm or not phrase:
        return False
    phrase_norm = _normalize_text(phrase)
    if not phrase_norm:
        return False
    return bool(re.search(rf"(?:^|\s){re.escape(phrase_norm)}(?:$|\s)", haystack_norm))


# Curated manufacturer / brand storage standards registry
BRAND_STORAGE_STANDARDS: tuple[BrandStorageRule, ...] = (
    # --- Spreads & Nut Butters ---
    BrandStorageRule(
        id="ferrero_nutella",
        display_brand="Ferrero Nutella",
        brand_aliases=("ferrero", "nutella"),
        product_keywords=("nutella", "hazelnut", "spread"),
        recommended_storage="pantry",
        instructions=(
            "Ferrero standard: Store at room temperature (18–24°C / 64–75°F) in a cool, dry cupboard "
            "away from heat and direct sunlight. Do not refrigerate, as chilling hardens the spread and alters texture; keep lid tightly closed."
        ),
    ),
    BrandStorageRule(
        id="skippy_jif_peanut_butter",
        display_brand="Skippy / Jif",
        brand_aliases=("skippy", "jif"),
        product_keywords=("peanut butter", "pb", "creamy", "crunchy", "extra crunchy", "natural"),
        exclude_keywords=("stir",),
        recommended_storage="pantry",
        instructions=(
            "Skippy/Jif standard: Store unopened and after opening in a cool, dry pantry at room temperature "
            "with the lid tightly sealed (refrigeration is not required and makes the spread stiff). Use within 2–3 months of opening for peak flavor."
        ),
    ),
    BrandStorageRule(
        id="smuckers_adams_natural_pb",
        display_brand="Smucker's / Adams Natural",
        brand_aliases=("smuckers", "smucker", "adams", "teddie", "crazy richards"),
        product_keywords=("peanut butter", "almond butter", "natural", "pb"),
        recommended_storage="fridge",
        instructions=(
            "Smucker's/Adams Natural standard: Store unopened in a cool, dry pantry. Stir thoroughly upon opening, "
            "then refrigerate at ≤4°C (40°F) after opening to prevent natural oil separation and maintain freshness."
        ),
    ),
    BrandStorageRule(
        id="bonne_maman_smuckers_jam",
        display_brand="Bonne Maman / Smucker's",
        brand_aliases=("bonne maman", "smuckers", "smucker", "welchs", "st dalfour"),
        product_keywords=("jam", "jelly", "preserves", "marmalade", "spread", "confiture"),
        exclude_keywords=("peanut", "almond"),
        recommended_storage="pantry",
        instructions=(
            "Store unopened jar in a cool, dry pantry away from light. Refrigerate promptly after opening at ≤4°C (40°F) "
            "and always use a clean utensil to prevent mold; enjoy within 1–3 months of opening."
        ),
    ),
    # --- Condiments & Sauces ---
    BrandStorageRule(
        id="heinz_ketchup",
        display_brand="Heinz",
        brand_aliases=("heinz",),
        product_keywords=("ketchup", "tomato ketchup", "catsup"),
        recommended_storage="pantry",
        instructions=(
            "Heinz standard: Store unopened in a cool, dry pantry. Refrigerate at ≤4°C (40°F) after opening "
            "for best taste, color, and quality; shake well before each use."
        ),
    ),
    BrandStorageRule(
        id="hellmanns_best_foods_mayo",
        display_brand="Hellmann's / Best Foods",
        brand_aliases=("hellmanns", "hellmann", "best foods", "bestfoods"),
        product_keywords=("mayo", "mayonnaise", "dressing", "real"),
        recommended_storage="pantry",
        instructions=(
            "Hellmann's/Best Foods standard: Store unopened in a cool, dry pantry—do not freeze (freezing breaks the emulsion). "
            "Refrigerate immediately after opening at 2–4°C (36–40°F) with the cap tightly sealed."
        ),
    ),
    BrandStorageRule(
        id="kewpie_mayo",
        display_brand="Kewpie",
        brand_aliases=("kewpie",),
        product_keywords=("mayo", "mayonnaise"),
        recommended_storage="pantry",
        instructions=(
            "Kewpie standard: Store unopened in a cool, dark place away from direct sunlight. After opening, refrigerate promptly "
            "at 1–10°C (34–50°F), avoid freezing or placing near 0°C vents (which causes oil separation), and consume within 1 month."
        ),
    ),
    BrandStorageRule(
        id="kikkoman_soy_sauce",
        display_brand="Kikkoman",
        brand_aliases=("kikkoman",),
        product_keywords=("soy sauce", "shoyu", "tamari", "teriyaki", "ponzu"),
        recommended_storage="pantry",
        instructions=(
            "Kikkoman standard: Store unopened in a cool, dark pantry away from heat. Refrigerate at ≤4°C (40°F) after opening "
            "to preserve its rich aroma, bright reddish-brown color, and umami flavor (best within 6 months opened)."
        ),
    ),
    BrandStorageRule(
        id="lee_kum_kee_sauce",
        display_brand="Lee Kum Kee",
        brand_aliases=("lee kum kee", "lkk"),
        product_keywords=("oyster", "hoisin", "soy", "chili", "sauce", "black bean"),
        recommended_storage="pantry",
        instructions=(
            "Lee Kum Kee standard: Store unopened in a cool, dry cupboard. Refrigerate promptly after opening at ≤4°C (40°F), "
            "wipe the bottle rim clean before recapping, and keep tightly closed."
        ),
    ),
    BrandStorageRule(
        id="tabasco_sauce",
        display_brand="Tabasco",
        brand_aliases=("tabasco", "mcilhenny"),
        product_keywords=("pepper sauce", "hot sauce", "tabasco", "sauce", "sriracha", "habanero", "chipotle"),
        recommended_storage="pantry",
        instructions=(
            "Tabasco standard: Store in a cool, dry pantry away from direct light and heat—its aged vinegar base is shelf-stable "
            "even after opening (refrigeration is optional and helps preserve bright color). Cap tightly after use."
        ),
    ),
    BrandStorageRule(
        id="huy_fong_sriracha",
        display_brand="Huy Fong",
        brand_aliases=("huy fong", "huyfong"),
        product_keywords=("sriracha", "chili", "sambal", "garlic"),
        recommended_storage="pantry",
        instructions=(
            "Huy Fong standard: Store unopened in a cool, dry pantry away from direct sunlight. After opening, store in a cool, dry place "
            "or refrigerate at ≤4°C (40°F) to slow natural color darkening and keep the bright garlic-chili flavor fresh."
        ),
    ),
    # --- Plant-Based Milks (Aseptic vs Chilled) ---
    BrandStorageRule(
        id="plant_milk_aseptic",
        display_brand="Oatly / Silk / Almond Breeze (Shelf-Stable)",
        brand_aliases=("oatly", "silk", "almond breeze", "blue diamond", "califia", "planet oat"),
        product_keywords=("shelf stable", "aseptic", "uht", "barista", "ambient", "original barista"),
        exclude_keywords=("chilled", "refrigerated"),
        recommended_storage="pantry",
        instructions=(
            "Aseptic/UHT standard: Store unopened carton in a cool, dry pantry at room temperature (do not freeze). "
            "Shake well before serving, refrigerate immediately after opening at ≤4°C (40°F), and consume within 7 days."
        ),
    ),
    BrandStorageRule(
        id="plant_milk_chilled",
        display_brand="Oatly / Silk / Almond Breeze (Chilled)",
        brand_aliases=("oatly", "silk", "almond breeze", "blue diamond", "califia", "planet oat"),
        product_keywords=("oat", "almond", "soy", "coconut", "milk", "oatmilk", "almondmilk", "soymilk", "creamer"),
        exclude_keywords=("shelf stable", "aseptic", "uht", "barista"),
        recommended_storage="fridge",
        instructions=(
            "Chilled carton standard: Keep continuously refrigerated at 1–4°C (34–40°F) on an interior shelf even before opening—do not freeze. "
            "Shake well before pouring and consume within 7–10 days of opening."
        ),
    ),
    # --- Dairy & Eggs ---
    BrandStorageRule(
        id="horizon_organic_aseptic_milk",
        display_brand="Horizon Organic (Shelf-Stable)",
        brand_aliases=("horizon", "horizon organic"),
        product_keywords=("shelf stable", "aseptic", "uht", "single serve", "milk box", "boxes"),
        recommended_storage="pantry",
        instructions=(
            "Horizon Organic UHT standard: Store unopened aseptic cartons in a cool, dry pantry (no refrigeration needed until opened). "
            "Chill before serving; once opened, refrigerate at ≤4°C (40°F) and consume within 7 days."
        ),
    ),
    BrandStorageRule(
        id="horizon_fairlife_milk",
        display_brand="Horizon Organic / Fairlife",
        brand_aliases=("horizon", "horizon organic", "fairlife", "organic valley"),
        product_keywords=("milk", "whole milk", "2%", "skim", "chocolate milk", "half and half", "cream"),
        exclude_keywords=("shelf stable", "aseptic", "uht", "single serve", "cheese", "butter"),
        recommended_storage="fridge",
        instructions=(
            "Horizon/Fairlife standard: Keep continuously refrigerated at 1–4°C (34–40°F) on an interior fridge shelf (not the warmer door). "
            "Consume within 7 days of opening (up to 14 days for Fairlife ultra-filtered) and never past the printed date."
        ),
    ),
    BrandStorageRule(
        id="chobani_fage_yogurt",
        display_brand="Chobani / Fage",
        brand_aliases=("chobani", "fage", "oikos", "siggis", "stonyfield", "yoplait", "dannon"),
        product_keywords=("yogurt", "yoghurt", "greek", "skyr", "flip", "kefir"),
        recommended_storage="fridge",
        instructions=(
            "Chobani/Fage standard: Keep continuously refrigerated at 1–4°C (34–40°F); do not freeze (freezing breaks the smooth yogurt texture). "
            "Reseal lid tightly after opening and consume within 5–7 days."
        ),
    ),
    BrandStorageRule(
        id="kerrygold_butter",
        display_brand="Kerrygold",
        brand_aliases=("kerrygold", "land o lakes", "land olakes", "plugra", "president", "vital farms"),
        product_keywords=("butter", "salted", "unsalted", "irish butter"),
        recommended_storage="fridge",
        instructions=(
            "Kerrygold standard: Keep refrigerated at ≤4°C (40°F) tightly wrapped in its original foil or a covered butter dish "
            "to prevent absorbing fridge odors (a small portion of salted butter may stay covered on a cool counter 1–2 days). Freeze extra blocks tightly wrapped up to 6 months."
        ),
    ),
    BrandStorageRule(
        id="philadelphia_cream_cheese",
        display_brand="Philadelphia",
        brand_aliases=("philadelphia",),
        product_keywords=("cream cheese", "neufchatel", "whipped", "spread"),
        recommended_storage="fridge",
        instructions=(
            "Philadelphia standard: Keep continuously refrigerated at 1–4°C (34–40°F) in its original sealed tub or foil; "
            "do not freeze (freezing causes crumbly, watery texture). Reseal tightly after opening and consume within 10 days."
        ),
    ),
    BrandStorageRule(
        id="yakult_probiotic",
        display_brand="Yakult",
        brand_aliases=("yakult",),
        product_keywords=("yakult", "probiotic", "drink", "light", "fermented"),
        recommended_storage="fridge",
        instructions=(
            "Yakult standard: Keep continuously refrigerated at 1–4°C (34–40°F) at all times to keep live probiotics active—do not freeze "
            "or leave at room temperature. Drink immediately once the foil seal is opened."
        ),
    ),
    BrandStorageRule(
        id="marigold_uht_drinks",
        display_brand="Marigold (UHT / Ambient)",
        brand_aliases=("marigold",),
        product_keywords=("uht", "ambient", "shelf stable", "packet", "asian drink", "chrysanthemum", "soy", "soya"),
        exclude_keywords=("hl", "fresh", "chilled", "yogurt", "yoghurt", "peel fresh"),
        recommended_storage="pantry",
        instructions=(
            "Marigold UHT standard: Store unopened UHT cartons or packets in a cool, dry pantry away from direct sunlight; "
            "shake well and chill before serving. Refrigerate at ≤4°C (40°F) after opening and consume within 3–5 days."
        ),
    ),
    BrandStorageRule(
        id="marigold_chilled_dairy",
        display_brand="Marigold (HL Milk / Chilled Dairy)",
        brand_aliases=("marigold",),
        product_keywords=("hl", "milk", "fresh", "peel fresh", "yogurt", "yoghurt", "dairy", "low fat", "chocolate", "strawberry", "banana", "juice"),
        exclude_keywords=("uht", "evaporated", "condensed", "creamer", "sweetened"),
        recommended_storage="fridge",
        instructions=(
            "Marigold chilled dairy standard: Keep continuously refrigerated at 2–4°C (36–40°F) on an interior fridge shelf even before opening; "
            "do not freeze. Shake well before pouring, recap tightly, and consume within 3–5 days of opening."
        ),
    ),
    BrandStorageRule(
        id="meiji_chilled_dairy",
        display_brand="Meiji (Fresh Milk / Yogurt)",
        brand_aliases=("meiji", "cp meiji", "cp-meiji"),
        product_keywords=("milk", "fresh milk", "low fat", "deluxe", "lactose free", "yogurt", "yoghurt", "bulgaria", "paigen", "probiotic", "kefir", "cream", "dairy"),
        exclude_keywords=("biscuit", "cracker", "chocolate", "panda", "yan yan", "cookie", "apollo", "almond", "macadamia", "gummy", "candy"),
        recommended_storage="fridge",
        instructions=(
            "Meiji chilled dairy standard: Keep continuously refrigerated at 2–4°C (36–40°F) on an interior fridge shelf (not the warmer door) "
            "even before opening; do not freeze. Recap tightly after each use and consume within 3–5 days of opening."
        ),
    ),
    BrandStorageRule(
        id="branded_cheese",
        display_brand="Sargento / Tillamook / Kraft",
        brand_aliases=("sargento", "tillamook", "kraft", "cabot", "babybel", "laughing cow"),
        product_keywords=("cheese", "cheddar", "mozzarella", "parmesan", "swiss", "provolone", "gouda", "shredded", "slices"),
        recommended_storage="fridge",
        instructions=(
            "Keep refrigerated at 1–4°C (34–40°F). Press excess air out and reseal zipper pouch tightly (or wrap blocks in parchment inside a zip bag) "
            "after each use; consume shredded cheese within 5–7 days and blocks within 2–3 weeks of opening."
        ),
    ),
    BrandStorageRule(
        id="branded_eggs",
        display_brand="Vital Farms / Eggland's Best",
        brand_aliases=("vital farms", "egglands best", "happy egg", "pete and gerrys"),
        product_keywords=("egg", "eggs", "pasture raised", "organic"),
        exclude_keywords=("butter",),
        recommended_storage="fridge",
        instructions=(
            "Keep refrigerated at ≤4°C (40°F) in the original protective carton on an interior shelf (not the fridge door) "
            "to minimize temperature swings, moisture loss, and odor absorption."
        ),
    ),
    # --- Beverages & Coffee ---
    BrandStorageRule(
        id="coca_cola_pepsi",
        display_brand="Coca-Cola / Pepsi",
        brand_aliases=("coca cola", "cocacola", "coke", "pepsi", "sprite", "fanta", "dr pepper", "mountain dew", "schweppes"),
        product_keywords=(),
        recommended_storage="pantry",
        instructions=(
            "Coca-Cola/Pepsi standard: Store unopened cans or bottles in a cool, dry place (10–25°C) away from direct sunlight and heat; "
            "never freeze. Chill before serving; reseal bottles tightly and refrigerate after opening to preserve carbonation (best within 2–3 days)."
        ),
    ),
    BrandStorageRule(
        id="nescafe_instant_coffee",
        display_brand="Nescafé",
        brand_aliases=("nescafe", "folgers", "maxwell house", "mount hagen"),
        product_keywords=("coffee", "espresso", "gold", "clasico", "taster", "instant", "decaf"),
        recommended_storage="pantry",
        instructions=(
            "Nescafé standard: Store in a cool, dry cupboard away from steam, heat, and direct sunlight. Always use a completely dry spoon "
            "and close the lid tightly immediately after use to prevent clumping and preserve aroma."
        ),
    ),
    BrandStorageRule(
        id="whole_bean_ground_coffee",
        display_brand="Starbucks / Lavazza / Peet's",
        brand_aliases=("starbucks", "lavazza", "peets", "illy", "blue bottle", "dunkin"),
        product_keywords=("coffee", "espresso", "roast", "beans", "ground", "pike place"),
        exclude_keywords=("frappuccino", "cold brew", "iced", "ready to drink"),
        recommended_storage="pantry",
        instructions=(
            "Store in an opaque, airtight container in a cool, dry, dark cupboard at room temperature—avoid the fridge or freezer, "
            "where condensation degrades coffee oils. Enjoy within 2–4 weeks of opening for peak aroma."
        ),
    ),
    BrandStorageRule(
        id="chilled_juice",
        display_brand="Tropicana / Simply / Minute Maid",
        brand_aliases=("tropicana", "simply", "minute maid", "naked", "bolthouse"),
        product_keywords=("juice", "orange", "lemonade", "apple", "smoothie", "grapefruit"),
        recommended_storage="fridge",
        instructions=(
            "Keep continuously refrigerated at 1–4°C (34–40°F) even before opening. Shake well before pouring, recap tightly, "
            "and consume within 7–10 days of opening."
        ),
    ),
    BrandStorageRule(
        id="pokka_rtd_drinks",
        display_brand="Pokka",
        brand_aliases=("pokka",),
        product_keywords=(),
        exclude_keywords=("powder", "tea bag", "teabag"),
        recommended_storage="pantry",
        instructions=(
            "Pokka standard: Store unopened bottles, cans, or packets in a cool, dry place away from direct sunlight and heat; "
            "chill before serving. Refrigerate promptly at ≤4°C (40°F) after opening and consume within 2–3 days."
        ),
    ),
    BrandStorageRule(
        id="yeos_asian_drinks",
        display_brand="Yeo's",
        brand_aliases=("yeos", "yeo", "yeo hiap seng"),
        product_keywords=(),
        exclude_keywords=("sauce", "paste", "curry", "oil", "noodle", "sardine", "tuna", "mackerel", "chicken"),
        recommended_storage="pantry",
        instructions=(
            "Yeo's standard: Store unopened packets, cans, or bottles in a cool, dry place away from direct sunlight; "
            "shake well and chill before serving. Refrigerate at ≤4°C (40°F) after opening and consume within 2–3 days."
        ),
    ),
    BrandStorageRule(
        id="milo_uht_rtd",
        display_brand="Milo (UHT / Ready-to-Drink)",
        brand_aliases=("milo", "nestle milo"),
        product_keywords=("uht", "packet", "pack", "carton", "can", "bottle", "ready to drink", "rtd", "iced", "drink", "tetra", "200ml", "240ml", "1l"),
        exclude_keywords=("powder", "tin", "refill", "pouch", "sachet", "3 in 1", "3in1", "cereal", "nuggets", "bar"),
        recommended_storage="pantry",
        instructions=(
            "Milo UHT/RTD standard: Store unopened packets, cans, or cartons in a cool, dry place away from direct sunlight; "
            "shake well and chill before serving. Refrigerate at ≤4°C (40°F) after opening and consume within 2–3 days (enjoy single-serve packets immediately)."
        ),
    ),
    BrandStorageRule(
        id="milo_powder",
        display_brand="Milo (Powder)",
        brand_aliases=("milo", "nestle milo"),
        product_keywords=(),
        exclude_keywords=("uht", "packet", "carton", "can", "bottle", "ready to drink", "rtd", "drink", "tetra", "200ml", "240ml", "1l", "cereal", "nuggets", "bar"),
        recommended_storage="pantry",
        instructions=(
            "Milo Powder standard: Store tin or refill pouch in a cool, dry cupboard away from heat and humidity. "
            "Always use a clean, completely dry spoon and reseal the lid or pouch tightly (or transfer to an airtight container) immediately after use to prevent clumping."
        ),
    ),
    # --- Pantry, Grains, Cereal & Pasta ---
    BrandStorageRule(
        id="general_mills_kelloggs_cereal",
        display_brand="General Mills / Kellogg's",
        brand_aliases=("general mills", "cheerios", "kelloggs", "kellogg", "post", "cascadian farm", "special k", "frosted flakes"),
        product_keywords=("cereal", "cheerios", "flakes", "crunch", "granola", "puffs", "bran", "oats", "chexs", "chex", "lucky charms", "froot loops"),
        recommended_storage="pantry",
        instructions=(
            "General Mills/Kellogg's standard: Store in a cool, dry pantry away from heat and moisture. After opening, press out excess air "
            "and roll down the inner plastic liner tightly (or transfer to an airtight container) to maintain crispness."
        ),
    ),
    BrandStorageRule(
        id="barilla_sauce_pesto",
        display_brand="Barilla (Sauce / Pesto)",
        brand_aliases=("barilla", "raos", "rao", "prego", "ragu", "classico", "bertolli"),
        product_keywords=("sauce", "pesto", "marinara", "alfredo", "bolognese", "arrabbiata", "basilico"),
        recommended_storage="pantry",
        instructions=(
            "Barilla/Pasta Sauce standard: Store unopened jar in a cool, dry pantry. Refrigerate promptly after opening at ≤4°C (40°F) "
            "with the lid tightly sealed and consume within 5 days (5–7 days for pesto)."
        ),
    ),
    BrandStorageRule(
        id="barilla_dry_pasta",
        display_brand="Barilla",
        brand_aliases=("barilla", "de cecco", "ronzoni", "garofalo", "banza"),
        product_keywords=("pasta", "spaghetti", "penne", "fusilli", "rigatoni", "fettuccine", "linguine", "macaroni", "rotini", "farfalle", "lasagne", "orzo"),
        exclude_keywords=("sauce", "pesto", "fresh", "refrigerated"),
        recommended_storage="pantry",
        instructions=(
            "Barilla standard: Store dry pasta in a cool, dry pantry (15–25°C) away from humidity and strong odors. "
            "After opening, close the box tightly or transfer to an airtight container to keep moisture out."
        ),
    ),
    BrandStorageRule(
        id="quaker_oats",
        display_brand="Quaker",
        brand_aliases=("quaker", "bobs red mill"),
        product_keywords=("oats", "oatmeal", "rolled oats", "steel cut", "quick oats", "old fashioned"),
        recommended_storage="pantry",
        instructions=(
            "Quaker standard: Store in a cool, dry pantry away from heat and humidity. After opening, snap the canister lid tightly shut "
            "or seal in an airtight container to prevent moisture absorption and keep oats fresh."
        ),
    ),
    BrandStorageRule(
        id="campbells_progresso_soup",
        display_brand="Campbell's / Progresso",
        brand_aliases=("campbells", "campbell", "progresso", "amys", "pacific foods"),
        product_keywords=("soup", "broth", "stock", "chili", "stew", "chowder"),
        recommended_storage="pantry",
        instructions=(
            "Store unopened cans/cartons in a cool, dry pantry (10–25°C); do not freeze. After opening, transfer unused portions "
            "to a covered glass or plastic container (never store in an open metal can) and refrigerate at ≤4°C (40°F) for 3–4 days."
        ),
    ),
    BrandStorageRule(
        id="chocolate_bars",
        display_brand="Lindt / Hershey's / Ghirardelli",
        brand_aliases=("lindt", "hersheys", "hershey", "ghirardelli", "godiva", "cadbury", "milka", "toblerone", "ferrero rocher"),
        product_keywords=("chocolate", "truffle", "cocoa", "bar", "kisses", "rocher"),
        exclude_keywords=("milk", "syrup", "nutella"),
        recommended_storage="pantry",
        instructions=(
            "Store in a cool, dry place at 15–20°C (59–68°F) away from heat, direct sunlight, and strong odors. "
            "Avoid refrigerating unless room temperature exceeds 25°C, as fridge condensation causes sugar bloom."
        ),
    ),
    BrandStorageRule(
        id="ruffles_fritolay_calbee_chips",
        display_brand="Ruffles / Frito-Lay / Lay's / Calbee",
        brand_aliases=("ruffles", "frito lay", "fritolay", "lays", "calbee", "cheetos", "tostitos", "twisties"),
        product_keywords=(),
        exclude_keywords=("dip", "salsa"),
        recommended_storage="pantry",
        instructions=(
            "Ruffles/Frito-Lay/Calbee standard: Store unopened bags in a cool, dry pantry away from direct sunlight and heat. "
            "After opening, press out excess air and reseal the bag tightly with a clip (or transfer to an airtight container) to keep chips crisp."
        ),
    ),
    BrandStorageRule(
        id="packaged_snacks",
        display_brand="Oreo / Doritos / Pringles",
        brand_aliases=("oreo", "nabisco", "doritos", "pringles", "cheez it", "goldfish", "ritz", "kettle"),
        product_keywords=("cookies", "chips", "crackers", "crisps", "oreo", "doritos", "pringles", "pretzels"),
        recommended_storage="pantry",
        instructions=(
            "Store unopened in a cool, dry pantry away from direct sunlight. After opening, reseal the package tightly "
            "(press pull-tab shut, clip bag closed, or snap lid firmly) to keep moisture out and maintain crunch."
        ),
    ),
    BrandStorageRule(
        id="asian_instant_noodles",
        display_brand="Koka / Nissin / Indomie",
        brand_aliases=("koka", "nissin", "indomie", "myojo", "nongshim", "samyang"),
        product_keywords=(),
        exclude_keywords=("frozen", "chilled", "fresh", "sauce"),
        recommended_storage="pantry",
        instructions=(
            "Koka/Nissin/Indomie standard: Store unopened instant noodle packets or cups in a cool, dry pantry away from direct sunlight, "
            "humidity, and strong odors. Once opened, cook promptly and do not leave rehydrated noodles at room temperature."
        ),
    ),
    # --- Frozen & Ice Cream ---
    BrandStorageRule(
        id="ben_jerrys_haagen_dazs",
        display_brand="Ben & Jerry's / Häagen-Dazs",
        brand_aliases=("ben and jerrys", "ben jerrys", "ben jerry", "haagen dazs", "haagendazs", "talenti", "breyers", "magnum", "halo top"),
        product_keywords=(),
        recommended_storage="freezer",
        instructions=(
            "Ben & Jerry's/Häagen-Dazs standard: Keep frozen solid at or below -18°C (0°F) in the back of the freezer (avoid the warmer freezer door) "
            "to prevent temperature swings and ice crystals. Return promptly after scooping and never refreeze once melted."
        ),
    ),
    # --- Meat & Poultry ---
    BrandStorageRule(
        id="tyson_perdue_frozen_poultry",
        display_brand="Tyson / Perdue (Frozen)",
        brand_aliases=("tyson", "perdue", "foster farms", "just bare"),
        product_keywords=("frozen", "nuggets", "tenders", "strips", "patties", "wings", "popcorn chicken", "breaded"),
        recommended_storage="freezer",
        instructions=(
            "Tyson/Perdue Frozen standard: Keep frozen solid at or below -18°C (0°F) in the original resealable pouch; "
            "press excess air out and zip tightly after removing portions. Cook from frozen as directed and do not refreeze once thawed."
        ),
    ),
    BrandStorageRule(
        id="tyson_perdue_fresh_poultry",
        display_brand="Tyson / Perdue (Fresh)",
        brand_aliases=("tyson", "perdue", "foster farms", "bell and evans", "butterball"),
        product_keywords=("chicken", "turkey", "poultry", "breast", "thigh", "drumstick", "wings", "tenderloin", "ground"),
        exclude_keywords=("frozen", "nuggets", "patties", "breaded"),
        recommended_storage="fridge",
        instructions=(
            "Tyson/Perdue Fresh standard: Keep raw poultry on the coldest bottom shelf of the refrigerator at 0–4°C (32–40°F) "
            "in leak-proof packaging to prevent cross-contamination. Cook or freeze tightly wrapped within 1–2 days (or by the sell-by date)."
        ),
    ),
)


def match_brand_storage_standard(
    name: str,
    brand: Optional[str] = None,
    category: Optional[str] = None,
) -> Optional[BrandStorageMatch]:
    """Match a branded grocery product against our curated manufacturer storage standards."""
    brand_norm = _normalize_text(brand or "")
    name_norm = _normalize_text(name or "")
    combined_norm = f"{brand_norm} {name_norm}".strip()
    if not combined_norm:
        return None

    best_score = 0.0
    best_match: Optional[BrandStorageMatch] = None

    for rule in BRAND_STORAGE_STANDARDS:
        # 1. Check brand alias match (in explicit brand field or in product name)
        brand_hit_in_brand = any(_contains_phrase(brand_norm, alias) for alias in rule.brand_aliases)
        brand_hit_in_name = any(_contains_phrase(name_norm, alias) for alias in rule.brand_aliases)
        if not (brand_hit_in_brand or brand_hit_in_name):
            continue

        # 2. Check disqualifying exclude keywords
        if rule.exclude_keywords and any(
            _contains_phrase(combined_norm, ex) for ex in rule.exclude_keywords
        ):
            continue

        # 3. Check product keywords if specified
        is_specific = False
        if rule.product_keywords:
            matched_kw = [kw for kw in rule.product_keywords if _contains_phrase(combined_norm, kw)]
            if not matched_kw:
                continue
            is_specific = True
            # Longer/more specific keyword matches score higher
            kw_bonus = min(30.0, max(len(kw) for kw in matched_kw) * 1.5 + len(matched_kw) * 4.0)
        else:
            # Brand-wide rule (e.g., Coca-Cola, Ben & Jerry's)
            is_specific = True
            kw_bonus = 10.0

        score = (60.0 if brand_hit_in_brand else 50.0) + kw_bonus
        if score > best_score:
            best_score = score
            best_match = BrandStorageMatch(
                rule=rule,
                recommended_storage=rule.recommended_storage,
                instructions=rule.instructions,
                is_specific=is_specific,
            )

    return best_match


async def query_gemini_brand_storage(
    name: str,
    brand: Optional[str],
    category: Optional[str],
    preferred_storage: Optional[StorageLocation],
    api_key: str,
) -> Optional[tuple[StorageLocation, str]]:
    """Query Gemini 2.5 Flash for a brand's official storage standard, with safe fallback."""
    clean_name = (name or "").strip()
    clean_brand = (brand or "").strip()
    if not api_key or not clean_name or not clean_brand:
        return None

    prompt = (
        f"Provide the official manufacturer/brand storage standard for the grocery product:\n"
        f"- Brand: {clean_brand}\n"
        f"- Product: {clean_name}\n"
        f"- Category: {category or 'Other'}\n"
        f"Return ONLY valid JSON with this exact structure: "
        '{"storage_location": "pantry", "storage_instructions": "..."}\n'
        "Rules:\n"
        "- storage_location must be one of: fridge, freezer, pantry, counter (representing the primary recommended storage for the unopened/typical state).\n"
        "- storage_instructions must be 1–2 concise sentences stating the brand's specific unopened and after-opening storage requirements, ideal temperature if applicable (e.g., ≤4°C / 40°F, -18°C / 0°F, room temperature), and key preservation tips."
    )

    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, params={"key": api_key}, json=payload)
            if resp.status_code != 200:
                return None
            body = resp.json()
            candidates = body.get("candidates") or []
            if not candidates:
                return None
            text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
            parsed = json.loads(text)
            loc = str(parsed.get("storage_location") or "").strip().lower()
            instructions = str(parsed.get("storage_instructions") or "").strip()
            if loc not in ("fridge", "freezer", "pantry", "counter") or not instructions:
                return None
            return loc, instructions  # type: ignore[return-value]
    except Exception:
        return None
