from datetime import date, timedelta
import re
from typing import Optional

from .brand_storage import match_brand_storage_standard
from .schemas import ShelfLifeEntry, ShelfLifeSearchResponse, StorageLocation

SHELF_LIFE_DB: list[ShelfLifeEntry] = [
    # Bakery & Bread
    ShelfLifeEntry(
        id="bread_sliced",
        name="Sliced Sandwich Bread",
        category="Bakery & Bread",
        keywords=["bread", "white bread", "wheat bread", "loaf", "toast", "sandwich bread"],
        counter_days=6,
        pantry_days=6,
        fridge_days=10,
        freezer_days=90,
        recommended_storage="counter",
        tips="Keep sealed in a cool, dry place at room temperature, or freeze slices to prevent molding.",
    ),
    ShelfLifeEntry(
        id="bread_artisan",
        name="Artisan / Sourdough Bread",
        category="Bakery & Bread",
        keywords=["sourdough", "french loaf", "baguette", "artisan bread", "ciabatta", "rustic loaf", "bakery bread"],
        counter_days=4,
        pantry_days=4,
        fridge_days=7,
        freezer_days=90,
        recommended_storage="counter",
        tips="Fresh preservative-free loaves stale faster in the fridge; keep wrapped on the counter or slice and freeze.",
    ),
    ShelfLifeEntry(
        id="bagels",
        name="Bagels",
        category="Bakery & Bread",
        keywords=["bagel", "bagels"],
        counter_days=5,
        pantry_days=5,
        fridge_days=7,
        freezer_days=90,
        recommended_storage="counter",
        tips="Pre-slice before freezing so you can toast straight from the freezer.",
    ),
    ShelfLifeEntry(
        id="croissant_pastry",
        name="Croissants & Pastries",
        category="Bakery & Bread",
        keywords=["croissant", "pastry", "muffin", "danish", "donut", "pretzel", "bun", "roll"],
        counter_days=3,
        pantry_days=3,
        fridge_days=5,
        freezer_days=60,
        recommended_storage="counter",
        tips="Store in an airtight container; refresh briefly in the oven.",
    ),
    ShelfLifeEntry(
        id="tortillas",
        name="Tortillas / Flatbread",
        category="Bakery & Bread",
        keywords=["tortilla", "tortillas", "pita", "naan", "wrap", "flatbread"],
        counter_days=7,
        pantry_days=7,
        fridge_days=21,
        freezer_days=90,
        recommended_storage="fridge",
        tips="Refrigerating opened tortillas extends freshness up to 3 weeks.",
    ),
    # Meat & Poultry
    ShelfLifeEntry(
        id="raw_chicken",
        name="Raw Chicken / Poultry",
        category="Meat & Poultry",
        keywords=["chicken", "chicken breast", "chicken thigh", "chicken wings", "poultry", "turkey", "raw chicken"],
        fridge_days=2,
        freezer_days=270,
        recommended_storage="fridge",
        tips="Keep on the coldest bottom shelf of the refrigerator (40°F / 4°C or below) or freeze immediately.",
    ),
    ShelfLifeEntry(
        id="ground_meat",
        name="Ground Beef / Minced Meat",
        category="Meat & Poultry",
        keywords=["ground beef", "minced meat", "mince", "ground pork", "ground turkey", "hamburger patty", "meat loaf", "meat"],
        fridge_days=2,
        freezer_days=120,
        recommended_storage="fridge",
        tips="Ground meats have high surface area and should be cooked or frozen within 1–2 days.",
    ),
    ShelfLifeEntry(
        id="beef_steak",
        name="Beef Steak / Roast",
        category="Meat & Poultry",
        keywords=["steak", "beef", "sirloin", "ribeye", "beef roast", "brisket", "red meat"],
        fridge_days=4,
        freezer_days=240,
        recommended_storage="fridge",
        tips="Whole cuts of beef last 3–5 days refrigerated or 6–12 months well-wrapped in the freezer.",
    ),
    ShelfLifeEntry(
        id="pork_cuts",
        name="Pork Chops / Roast",
        category="Meat & Poultry",
        keywords=["pork", "pork chop", "pork loin", "pork belly", "ribs"],
        fridge_days=4,
        freezer_days=180,
        recommended_storage="fridge",
        tips="Store refrigerated for 3–5 days or freeze in airtight wrap.",
    ),
    ShelfLifeEntry(
        id="bacon",
        name="Bacon",
        category="Meat & Poultry",
        keywords=["bacon", "pancetta"],
        fridge_days=7,
        freezer_days=30,
        recommended_storage="fridge",
        tips="Once opened, wrap tightly and consume within 7 days.",
    ),
    ShelfLifeEntry(
        id="deli_meat",
        name="Deli / Sliced Lunch Meat",
        category="Meat & Poultry",
        keywords=["deli meat", "ham", "sliced turkey", "salami", "roast beef slices", "bologna", "hotdog", "hot dog", "sausage"],
        fridge_days=5,
        freezer_days=60,
        recommended_storage="fridge",
        tips="Opened deli packages and fresh sausages stay fresh 3–5 days in the refrigerator.",
    ),
    ShelfLifeEntry(
        id="cooked_meat",
        name="Cooked Meat / Poultry Leftovers",
        category="Meat & Poultry",
        keywords=["cooked chicken", "rotisserie chicken", "cooked beef", "leftover meat"],
        fridge_days=4,
        freezer_days=90,
        recommended_storage="fridge",
        tips="Refrigerate within 2 hours of cooking and consume within 3–4 days.",
    ),
    # Seafood
    ShelfLifeEntry(
        id="fresh_fish",
        name="Fresh Fish Fillet",
        category="Seafood",
        keywords=["fish", "salmon", "cod", "tilapia", "tuna", "trout", "halibut", "seafood"],
        fridge_days=2,
        freezer_days=180,
        recommended_storage="fridge",
        tips="Fresh fish is highly perishable—use within 1–2 days or freeze.",
    ),
    ShelfLifeEntry(
        id="shrimp_shellfish",
        name="Shrimp & Shellfish",
        category="Seafood",
        keywords=["shrimp", "prawns", "crab", "lobster", "scallops", "mussels", "clams", "shellfish"],
        fridge_days=2,
        freezer_days=150,
        recommended_storage="fridge",
        tips="Keep cold in the coldest part of the fridge and cook within 1–2 days.",
    ),
    # Dairy & Eggs
    ShelfLifeEntry(
        id="milk",
        name="Fresh Milk",
        category="Dairy & Eggs",
        keywords=["milk", "whole milk", "skim milk", "dairy milk", "oat milk", "almond milk"],
        fridge_days=7,
        freezer_days=90,
        recommended_storage="fridge",
        tips="Once opened, consume milk within 5–7 days; store on an interior shelf rather than the warm fridge door.",
    ),
    ShelfLifeEntry(
        id="eggs",
        name="Fresh Eggs",
        category="Dairy & Eggs",
        keywords=["egg", "eggs", "chicken eggs", "dozen eggs"],
        fridge_days=28,
        freezer_days=365,
        recommended_storage="fridge",
        tips="Keep eggs in their original carton on an inside fridge shelf for 3–5 weeks.",
    ),
    ShelfLifeEntry(
        id="hard_cheese",
        name="Hard / Semi-Hard Cheese",
        category="Dairy & Eggs",
        keywords=["cheese", "cheddar", "parmesan", "gouda", "swiss cheese", "provolone"],
        fridge_days=28,
        freezer_days=180,
        recommended_storage="fridge",
        tips="Opened hard cheese lasts 3–4 weeks wrapped in wax/parchment paper inside a loose bag.",
    ),
    ShelfLifeEntry(
        id="soft_cheese",
        name="Soft Cheese",
        category="Dairy & Eggs",
        keywords=["mozzarella", "brie", "cream cheese", "ricotta", "cottage cheese", "feta", "goat cheese"],
        fridge_days=10,
        freezer_days=90,
        recommended_storage="fridge",
        tips="Soft cheeses have high moisture—consume within 1–2 weeks of opening.",
    ),
    ShelfLifeEntry(
        id="yogurt",
        name="Yogurt",
        category="Dairy & Eggs",
        keywords=["yogurt", "greek yogurt", "yoghurt"],
        fridge_days=10,
        freezer_days=60,
        recommended_storage="fridge",
        tips="Keep tightly sealed in the fridge for 1–2 weeks.",
    ),
    ShelfLifeEntry(
        id="butter",
        name="Butter",
        category="Dairy & Eggs",
        keywords=["butter", "salted butter", "unsalted butter"],
        counter_days=2,
        fridge_days=60,
        freezer_days=270,
        recommended_storage="fridge",
        tips="Salted butter lasts 1–2 months in the fridge; freeze extra sticks up to 9 months.",
    ),
    # Produce - Fruits
    ShelfLifeEntry(
        id="banana",
        name="Bananas",
        category="Produce - Fruits",
        keywords=["banana", "bananas", "plantain"],
        counter_days=5,
        fridge_days=9,
        freezer_days=90,
        recommended_storage="counter",
        tips="Ripen at room temperature; move ripe bananas to the fridge to slow ripening (peel darkens, fruit stays firm).",
    ),
    ShelfLifeEntry(
        id="apple",
        name="Apples",
        category="Produce - Fruits",
        keywords=["apple", "apples", "granny smith", "gala", "honeycrisp", "fuji", "red apple", "green apple"],
        counter_days=7,
        fridge_days=35,
        freezer_days=240,
        recommended_storage="fridge",
        tips="Apples stay crisp 4–6 weeks in the crisper drawer; keep away from ethylene-sensitive greens.",
    ),
    ShelfLifeEntry(
        id="orange_citrus",
        name="Oranges & Mandarins",
        category="Produce - Fruits",
        keywords=["orange", "oranges", "mandarin", "clementine", "tangerine", "grapefruit", "citrus"],
        counter_days=7,
        fridge_days=21,
        freezer_days=120,
        recommended_storage="fridge",
        tips="Store in a mesh bag in the fridge for up to 3–4 weeks.",
    ),
    ShelfLifeEntry(
        id="lemon_lime",
        name="Lemons & Limes",
        category="Produce - Fruits",
        keywords=["lemon", "lemons", "lime", "limes"],
        counter_days=7,
        fridge_days=28,
        freezer_days=120,
        recommended_storage="fridge",
        tips="Refrigerated whole lemons and limes stay juicy up to 4 weeks.",
    ),
    ShelfLifeEntry(
        id="berries",
        name="Strawberries & Berries",
        category="Produce - Fruits",
        keywords=["strawberry", "strawberries", "berries", "raspberry", "raspberries", "blackberry", "blueberry", "blueberries"],
        counter_days=1,
        fridge_days=5,
        freezer_days=240,
        recommended_storage="fridge",
        tips="Wait to wash berries until right before eating so excess moisture doesn't cause mold.",
    ),
    ShelfLifeEntry(
        id="grapes",
        name="Grapes",
        category="Produce - Fruits",
        keywords=["grape", "grapes"],
        counter_days=2,
        fridge_days=10,
        freezer_days=180,
        recommended_storage="fridge",
        tips="Store unwashed in a ventilated bag in the back of the crisper drawer.",
    ),
    ShelfLifeEntry(
        id="avocado",
        name="Avocado",
        category="Produce - Fruits",
        keywords=["avocado", "avocados", "guacamole"],
        counter_days=4,
        fridge_days=7,
        freezer_days=120,
        recommended_storage="counter",
        tips="Ripen on the counter, then refrigerate once ripe to hold for another 3–5 days.",
    ),
    ShelfLifeEntry(
        id="tomato",
        name="Tomatoes",
        category="Produce - Fruits",
        keywords=["tomato", "tomatoes", "cherry tomatoes", "roma tomato"],
        counter_days=5,
        fridge_days=7,
        freezer_days=90,
        recommended_storage="counter",
        tips="Store stem-side down on the counter for best flavor; refrigerate only once fully ripe.",
    ),
    ShelfLifeEntry(
        id="pineapple_tropical",
        name="Pineapple / Mango",
        category="Produce - Fruits",
        keywords=["pineapple", "mango", "papaya", "pomegranate", "fig", "peach", "pear", "plum"],
        counter_days=4,
        fridge_days=7,
        freezer_days=240,
        recommended_storage="fridge",
        tips="Whole ripe tropical fruit keeps 5–7 days in the fridge; cut fruit lasts 3–4 days.",
    ),
    # Produce - Vegetables
    ShelfLifeEntry(
        id="leafy_greens",
        name="Lettuce & Leafy Greens",
        category="Produce - Vegetables",
        keywords=["lettuce", "spinach", "kale", "arugula", "salad greens", "romaine", "greens"],
        fridge_days=6,
        freezer_days=180,
        recommended_storage="fridge",
        tips="Place a dry paper towel inside the container or bag to absorb moisture and double freshness.",
    ),
    ShelfLifeEntry(
        id="broccoli_cauliflower",
        name="Broccoli & Cauliflower",
        category="Produce - Vegetables",
        keywords=["broccoli", "cauliflower", "florets"],
        fridge_days=6,
        freezer_days=270,
        recommended_storage="fridge",
        tips="Store unwashed in an open or perforated bag in the crisper for 5–7 days.",
    ),
    ShelfLifeEntry(
        id="carrots",
        name="Carrots",
        category="Produce - Vegetables",
        keywords=["carrot", "carrots", "baby carrots"],
        fridge_days=21,
        freezer_days=270,
        recommended_storage="fridge",
        tips="Remove leafy tops before storing in a sealed bag in the crisper drawer.",
    ),
    ShelfLifeEntry(
        id="bell_pepper",
        name="Bell Peppers / Chili Peppers",
        category="Produce - Vegetables",
        keywords=["bell pepper", "pepper", "capsicum", "green pepper", "red pepper", "jalapeno", "chili"],
        fridge_days=10,
        freezer_days=240,
        recommended_storage="fridge",
        tips="Whole peppers keep crisp for 1–2 weeks in the vegetable crisper.",
    ),
    ShelfLifeEntry(
        id="cucumber_zucchini",
        name="Cucumbers & Zucchini",
        category="Produce - Vegetables",
        keywords=["cucumber", "zucchini", "courgette", "squash"],
        fridge_days=7,
        freezer_days=180,
        recommended_storage="fridge",
        tips="Wrap dry cucumbers in a paper towel inside a loose bag in the warmer front section of the fridge.",
    ),
    ShelfLifeEntry(
        id="mushrooms",
        name="Mushrooms",
        category="Produce - Vegetables",
        keywords=["mushroom", "mushrooms", "portobello", "shiitake", "button mushrooms", "cremini"],
        fridge_days=6,
        freezer_days=180,
        recommended_storage="fridge",
        tips="Store in a breathable brown paper bag rather than sealed plastic so they don't get slimy.",
    ),
    ShelfLifeEntry(
        id="potatoes",
        name="Potatoes",
        category="Produce - Vegetables",
        keywords=["potato", "potatoes", "sweet potato", "russet", "yukon gold"],
        pantry_days=28,
        counter_days=14,
        fridge_days=21,
        freezer_days=240,
        recommended_storage="pantry",
        tips="Store in a cool, dark, ventilated pantry away from onions (which make potatoes sprout faster).",
    ),
    ShelfLifeEntry(
        id="onions_garlic",
        name="Onions & Garlic",
        category="Produce - Vegetables",
        keywords=["onion", "onions", "garlic", "shallot", "red onion", "yellow onion"],
        pantry_days=45,
        counter_days=21,
        fridge_days=14,
        freezer_days=180,
        recommended_storage="pantry",
        tips="Whole onions and garlic bulbs last 1–2 months in a cool, dry, ventilated pantry.",
    ),
    ShelfLifeEntry(
        id="cabbage_celery",
        name="Cabbage & Celery",
        category="Produce - Vegetables",
        keywords=["cabbage", "head cabbage", "celery", "bok choy", "brussels sprouts"],
        fridge_days=14,
        freezer_days=240,
        recommended_storage="fridge",
        tips="Whole cabbage and foil-wrapped celery keep crisp for 2+ weeks in the refrigerator.",
    ),
    ShelfLifeEntry(
        id="corn",
        name="Fresh Corn on the Cob",
        category="Produce - Vegetables",
        keywords=["corn", "ear of corn", "sweet corn", "maize"],
        fridge_days=4,
        freezer_days=240,
        recommended_storage="fridge",
        tips="Keep husks on in the fridge and eat within 3–5 days before natural sugars turn to starch.",
    ),
    ShelfLifeEntry(
        id="fresh_herbs",
        name="Fresh Herbs",
        category="Produce - Vegetables",
        keywords=["cilantro", "parsley", "basil", "mint", "rosemary", "thyme", "dill", "scallions", "green onion", "herbs"],
        counter_days=5,
        fridge_days=8,
        freezer_days=180,
        recommended_storage="fridge",
        tips="Keep cilantro/parsley stems in a jar of water in the fridge; keep basil at room temperature.",
    ),
    # Pantry & Non-Expiring Staples
    ShelfLifeEntry(
        id="honey",
        name="Pure Honey",
        category="Pantry & Dry Goods",
        keywords=["honey", "raw honey"],
        does_not_expire_option=True,
        pantry_days=None,
        recommended_storage="pantry",
        tips="Pure honey does not spoil indefinitely when sealed away from moisture (crystallized honey can be gently warmed).",
    ),
    ShelfLifeEntry(
        id="salt_sugar_vinegar",
        name="Salt, Sugar, or White Vinegar",
        category="Pantry & Dry Goods",
        keywords=["salt", "sea salt", "sugar", "white sugar", "brown sugar", "white vinegar", "vinegar", "baking soda"],
        does_not_expire_option=True,
        pantry_days=None,
        recommended_storage="pantry",
        tips="Stored dry and sealed in the pantry, salt, sugar, and distilled white vinegar last indefinitely.",
    ),
    ShelfLifeEntry(
        id="dry_rice_pasta",
        name="Dry White Rice / Dried Pasta",
        category="Pantry & Dry Goods",
        keywords=["white rice", "rice", "jasmine rice", "basmati rice", "pasta", "spaghetti", "macaroni", "noodles", "oats"],
        does_not_expire_option=True,
        pantry_days=730,
        recommended_storage="pantry",
        tips="Dry white rice and dried pasta keep for 2+ years (or indefinitely if sealed airtight).",
    ),
    ShelfLifeEntry(
        id="canned_goods",
        name="Canned Goods",
        category="Pantry & Dry Goods",
        keywords=["canned beans", "canned soup", "canned tuna", "canned tomatoes", "can", "tin"],
        pantry_days=730,
        fridge_days=4,
        recommended_storage="pantry",
        tips="Unopened cans last 1–3+ years in the pantry; once opened, transfer to a container in the fridge for 3–4 days.",
    ),
    ShelfLifeEntry(
        id="peanut_butter",
        name="Peanut Butter / Nut Butter",
        category="Pantry & Dry Goods",
        keywords=["peanut butter", "almond butter", "cashew butter", "nut butter"],
        pantry_days=180,
        fridge_days=270,
        recommended_storage="pantry",
        tips="Keep conventional nut butter sealed in a cool, dry pantry; refrigerate natural (oil-separating) nut butters after stirring to prevent separation.",
    ),
    ShelfLifeEntry(
        id="ketchup_condiments",
        name="Ketchup / Mustard / BBQ Sauce",
        category="Condiments",
        keywords=["ketchup", "mustard", "bbq sauce", "barbecue sauce", "hot sauce", "sriracha"],
        pantry_days=365,
        fridge_days=180,
        recommended_storage="pantry",
        tips="Store unopened bottles in a cool, dry pantry; refrigerate at ≤4°C (40°F) after opening for best flavor and color.",
    ),
    ShelfLifeEntry(
        id="mayonnaise",
        name="Mayonnaise",
        category="Condiments",
        keywords=["mayonnaise", "mayo", "aioli"],
        pantry_days=180,
        fridge_days=60,
        recommended_storage="pantry",
        tips="Store unopened in a cool, dry pantry (never freeze, as emulsion separates); refrigerate promptly at 2–4°C (36–40°F) after opening.",
    ),
    ShelfLifeEntry(
        id="soy_sauce",
        name="Soy Sauce / Asian Sauces",
        category="Condiments",
        keywords=["soy sauce", "tamari", "teriyaki sauce", "oyster sauce", "hoisin sauce", "fish sauce"],
        pantry_days=730,
        fridge_days=365,
        recommended_storage="pantry",
        tips="Store unopened in a cool, dark pantry; refrigerate after opening to preserve aroma, bright color, and flavor.",
    ),
    ShelfLifeEntry(
        id="cooking_oils",
        name="Olive Oil / Cooking Oil",
        category="Pantry & Dry Goods",
        keywords=["olive oil", "extra virgin olive oil", "vegetable oil", "canola oil", "avocado oil", "sesame oil", "cooking oil"],
        pantry_days=365,
        recommended_storage="pantry",
        tips="Store tightly capped in a cool, dark cupboard away from stove heat and direct sunlight to prevent rancidity; do not refrigerate olive oil.",
    ),
    ShelfLifeEntry(
        id="coffee_tea",
        name="Coffee / Tea",
        category="Beverages",
        keywords=["coffee", "coffee beans", "ground coffee", "instant coffee", "tea", "green tea", "black tea"],
        pantry_days=180,
        recommended_storage="pantry",
        tips="Store in an opaque, airtight container in a cool, dry, dark cupboard away from moisture and steam; avoid the fridge where condensation degrades aroma.",
    ),
    ShelfLifeEntry(
        id="jam_preserves",
        name="Jam / Jelly / Preserves",
        category="Pantry & Dry Goods",
        keywords=["jam", "jelly", "preserves", "marmalade"],
        pantry_days=365,
        fridge_days=90,
        recommended_storage="pantry",
        tips="Store unopened jars in a cool, dry pantry; refrigerate at ≤4°C (40°F) after opening and always use a clean spoon.",
    ),
    ShelfLifeEntry(
        id="cereal_granola",
        name="Breakfast Cereal / Granola",
        category="Pantry & Dry Goods",
        keywords=["cereal", "granola", "corn flakes", "muesli"],
        pantry_days=180,
        recommended_storage="pantry",
        tips="Store in a cool, dry pantry; roll down the inner liner tightly or transfer to an airtight container after opening to preserve crunch.",
    ),
    ShelfLifeEntry(
        id="ice_cream",
        name="Ice Cream / Frozen Desserts",
        category="Frozen",
        keywords=["ice cream", "gelato", "sorbet", "frozen yogurt", "popsicle"],
        freezer_days=90,
        recommended_storage="freezer",
        tips="Keep frozen solid at or below -18°C (0°F) in the back of the freezer (not the door) to prevent ice crystals; do not refreeze once melted.",
    ),
]

# Maps common ImageNet / COCO-SSD labels from browser TensorFlow.js models to clean grocery queries
ML_LABEL_MAP: dict[str, str] = {
    "banana": "Bananas",
    "granny smith": "Apples",
    "apple": "Apples",
    "orange": "Oranges & Mandarins",
    "lemon": "Lemons & Limes",
    "strawberry": "Strawberries & Berries",
    "pineapple": "Pineapple / Mango",
    "pomegranate": "Pineapple / Mango",
    "fig": "Pineapple / Mango",
    "jackfruit": "Pineapple / Mango",
    "custard apple": "Pineapple / Mango",
    "broccoli": "Broccoli & Cauliflower",
    "cauliflower": "Broccoli & Cauliflower",
    "head cabbage": "Cabbage & Celery",
    "zucchini": "Cucumbers & Zucchini",
    "cucumber": "Cucumbers & Zucchini",
    "bell pepper": "Bell Peppers / Chili Peppers",
    "mushroom": "Mushrooms",
    "agaric": "Mushrooms",
    "bolete": "Mushrooms",
    "hen-of-the-woods": "Mushrooms",
    "corn": "Fresh Corn on the Cob",
    "ear": "Fresh Corn on the Cob",
    "carrot": "Carrots",
    "french loaf": "Artisan / Sourdough Bread",
    "bagel": "Bagels",
    "pretzel": "Croissants & Pastries",
    "bakery": "Artisan / Sourdough Bread",
    "dough": "Sliced Sandwich Bread",
    "meat loaf": "Ground Beef / Minced Meat",
    "butcher shop": "Beef Steak / Roast",
    "hotdog": "Deli / Sliced Lunch Meat",
    "hot dog": "Deli / Sliced Lunch Meat",
    "cheeseburger": "Cooked Meat / Poultry Leftovers",
    "pizza": "Cooked Meat / Poultry Leftovers",
    "sandwich": "Sliced Sandwich Bread",
    "burrito": "Tortillas / Flatbread",
    "guacamole": "Avocado",
    "mashed potato": "Potatoes",
    "milk can": "Fresh Milk",
    "carton": "Fresh Milk",
    "egg": "Fresh Eggs",
    "eggnog": "Fresh Milk",
    "ice cream": "Yogurt",
    "salmon": "Fresh Fish Fillet",
    "coho": "Fresh Fish Fillet",
    "rock beauty": "Fresh Fish Fillet",
    "king crab": "Shrimp & Shellfish",
    "american lobster": "Shrimp & Shellfish",
    "spiny lobster": "Shrimp & Shellfish",
    "crayfish": "Shrimp & Shellfish",
}


def _normalize(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def get_days_for_storage(entry: ShelfLifeEntry, storage: Optional[StorageLocation] = None) -> tuple[StorageLocation, Optional[int]]:
    chosen = storage or entry.recommended_storage
    mapping: dict[StorageLocation, Optional[int]] = {
        "fridge": entry.fridge_days,
        "freezer": entry.freezer_days,
        "pantry": entry.pantry_days,
        "counter": entry.counter_days,
    }
    if mapping.get(chosen) is not None or entry.does_not_expire_option:
        return chosen, mapping.get(chosen)
    # Fallback to recommended storage if requested storage isn't applicable
    rec = entry.recommended_storage
    return rec, mapping.get(rec)


def score_entry(query_norm: str, query_tokens: set[str], entry: ShelfLifeEntry) -> float:
    if not query_norm:
        return 0.0
    name_norm = _normalize(entry.name)
    if query_norm == name_norm:
        return 100.0

    best = 0.0
    if query_norm in name_norm or name_norm in query_norm:
        best = max(best, 80.0)

    for kw in entry.keywords:
        kw_norm = _normalize(kw)
        if query_norm == kw_norm:
            return 98.0
        if query_norm in kw_norm or kw_norm in query_norm:
            best = max(best, 78.0)
        kw_tokens = set(kw_norm.split())
        overlap = len(query_tokens & kw_tokens)
        if overlap > 0:
            best = max(best, 45.0 + (overlap / max(len(query_tokens), len(kw_tokens))) * 40.0)

    name_tokens = set(name_norm.split())
    overlap_name = len(query_tokens & name_tokens)
    if overlap_name > 0:
        best = max(best, 40.0 + (overlap_name / max(len(query_tokens), len(name_tokens))) * 35.0)

    # Handle simple singular/plural (e.g. "meats" -> "meat", "loaves" -> "loaf")
    singular_tokens = {
        t[:-2] if t.endswith("es") and len(t) > 4 else (t[:-1] if t.endswith("s") and len(t) > 3 else t)
        for t in query_tokens
    }
    if singular_tokens != query_tokens:
        for kw in entry.keywords:
            kw_norm = _normalize(kw)
            if kw_norm in singular_tokens:
                best = max(best, 85.0)

    return best


def search_shelf_life(
    query: str, storage: Optional[StorageLocation] = None, limit: int = 6
) -> ShelfLifeSearchResponse:
    query_norm = _normalize(query)
    if not query_norm:
        default_items = SHELF_LIFE_DB[:limit]
        return ShelfLifeSearchResponse(query=query, results=default_items)

    query_tokens = set(query_norm.split())
    scored: list[tuple[float, ShelfLifeEntry]] = []
    for entry in SHELF_LIFE_DB:
        sc = score_entry(query_norm, query_tokens, entry)
        if sc >= 35.0:
            scored.append((sc, entry))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    matches = [item for _, item in scored[:limit]]

    if not matches:
        return ShelfLifeSearchResponse(query=query, results=[])

    best = matches[0]
    suggested_storage, suggested_days = get_days_for_storage(best, storage)
    suggested_expiry = (
        date.today() + timedelta(days=suggested_days)
        if suggested_days is not None
        else None
    )

    return ShelfLifeSearchResponse(
        query=query,
        best_match=best,
        results=matches,
        suggested_storage=suggested_storage,
        suggested_days=suggested_days,
        suggested_expiry_date=suggested_expiry,
        suggested_storage_instructions=best.tips,
    )


CATEGORY_STORAGE_DEFAULTS: dict[str, tuple[StorageLocation, str]] = {
    "Dairy & Eggs": (
        "fridge",
        "Keep refrigerated at or below 4°C (40°F) on an interior shelf; reseal tightly after opening.",
    ),
    "Meat & Poultry": (
        "fridge",
        "Store on the coldest bottom shelf of the refrigerator (≤4°C / 40°F) to prevent cross-contamination, or freeze tightly wrapped.",
    ),
    "Seafood": (
        "fridge",
        "Keep in the coldest part of the refrigerator at 0–4°C (32–40°F) and consume promptly, or store airtight in the freezer.",
    ),
    "Bakery & Bread": (
        "counter",
        "Keep sealed in a cool, dry place at room temperature away from moisture, or slice and freeze for longer storage.",
    ),
    "Produce - Fruits": (
        "fridge",
        "Ripen at room temperature if needed, then store unwashed in the crisper drawer; wash right before eating.",
    ),
    "Produce - Vegetables": (
        "fridge",
        "Store unwashed in a breathable or perforated bag in the vegetable crisper drawer away from ethylene-producing fruit.",
    ),
    "Beverages": (
        "pantry",
        "Store unopened in a cool, dark place; refrigerate after opening and keep tightly capped.",
    ),
    "Frozen": (
        "freezer",
        "Keep frozen solid at or below -18°C (0°F); seal bag or box tightly to prevent freezer burn and do not refreeze once thawed.",
    ),
    "Condiments": (
        "pantry",
        "Keep in a cool, dry cupboard before opening; refrigerate after opening unless label states shelf-stable.",
    ),
    "Pantry & Dry Goods": (
        "pantry",
        "Store tightly sealed in a cool, dry, dark pantry away from heat, humidity, and direct sunlight.",
    ),
    "Other": (
        "pantry",
        "Store in a cool, dry place and follow package storage instructions once opened.",
    ),
}


def recommend_storage_instructions(
    name: str,
    category: Optional[str] = None,
    preferred_storage: Optional[StorageLocation] = None,
    brand: Optional[str] = None,
) -> tuple[StorageLocation, str]:
    """Return recommended (storage_location, storage_instructions) for any branded or unbranded item."""
    brand_match = match_brand_storage_standard(name=name, brand=brand, category=category)
    if brand_match:
        return brand_match.recommended_storage, brand_match.instructions

    if name.strip():
        res = search_shelf_life(name.strip(), storage=preferred_storage, limit=1)
        if res.best_match:
            loc = preferred_storage or res.best_match.recommended_storage
            return loc, res.best_match.tips

    cat_key = (category or "Other").strip()
    default_loc, default_tips = CATEGORY_STORAGE_DEFAULTS.get(
        cat_key, CATEGORY_STORAGE_DEFAULTS["Other"]
    )
    return (preferred_storage or default_loc), default_tips



def map_ml_label_to_grocery(raw_label: str) -> Optional[ShelfLifeEntry]:
    # ImageNet labels often have comma-separated synonyms like "Granny Smith, green apple"
    parts = [p.strip().lower() for p in raw_label.split(",")]
    for part in parts:
        if part in ML_LABEL_MAP:
            mapped_name = ML_LABEL_MAP[part]
            res = search_shelf_life(mapped_name, limit=1)
            if res.best_match:
                return res.best_match
        res = search_shelf_life(part, limit=1)
        if res.best_match:
            return res.best_match
    return None
