"""
Kansei lexicon: the 20 bipolar pairs (40 L1 words) plus normalization helpers.
Frequencies are NEVER hardcoded here - they are produced by the crawler.
"""

# 20 bipolar pairs -> 40 L1 root words.
# Each entry: (positive, negative, cn_meaning)
PAIRS = [
    ("Comfortable", "Stiff",        "舒適／僵硬"),
    ("Lightweight", "Heavy",        "輕盈／笨重"),
    ("Cushioned",   "Firm",         "緩震柔軟／硬實"),
    ("Classic",     "Modern",       "經典／現代"),
    ("Versatile",   "Statement",    "百搭／搶眼"),
    ("Clean",       "Busy",         "簡潔／雜亂"),
    ("Supportive",  "Unstable",     "支撐／不穩"),
    ("Premium",     "Cheap",        "高級感／廉價感"),
    ("Breathable",  "Stuffy",       "透氣／悶熱"),
    ("Sleek",       "Bulky",        "流線／臃腫"),
    ("Retro",       "Futuristic",   "復古／未來感"),
    ("Chunky",      "Slim",         "厚重／輕薄"),
    ("Bold",        "Subtle",       "大膽／內斂"),
    ("Colorful",    "Muted",        "繽紛／低調"),
    ("Minimalist",  "Ornate",       "極簡／繁複"),
    ("Iconic",      "Trendy",       "經典指標／流行"),
    ("Elegant",     "Sporty",       "優雅／運動感"),
    ("Loud",        "Tonal",        "張揚／同色系"),
    ("Shiny",       "Matte",        "亮面／霧面"),
    ("Textured",    "Smooth",       "有紋理／光滑"),
]

# L1 root words as a flat list (both polarities), lowercased for matching.
L1_WORDS = []
for pos, neg, _ in PAIRS:
    L1_WORDS.append(pos.lower())
    L1_WORDS.append(neg.lower())

# Morphological variants so counts capture real usage, not just exact lemma.
# key = canonical L1 word (lower), value = set of surface forms to match as this word.
VARIANTS = {
    "comfortable": {"comfortable", "comfort", "comfy", "comfortably"},
    "stiff":       {"stiff", "stiffness", "stiffer"},
    "lightweight": {"lightweight", "light-weight", "light weight", "lightness"},
    "heavy":       {"heavy", "heavier", "heaviness", "heavyweight"},
    "cushioned":   {"cushioned", "cushion", "cushioning", "cushy", "plush", "plushness"},
    "firm":        {"firm", "firmness", "firmer"},
    "classic":     {"classic", "classical"},
    "modern":      {"modern", "modernized", "contemporary"},
    "versatile":   {"versatile", "versatility"},
    "statement":   {"statement", "eye-catching", "eyecatching"},
    "clean":       {"clean", "cleaner", "cleanly"},
    "busy":        {"busy", "cluttered", "clutter"},
    "supportive":  {"supportive", "support", "supported", "supports"},
    "unstable":    {"unstable", "instability", "wobbly", "tippy"},
    "premium":     {"premium", "high-end", "luxurious", "luxe"},
    "cheap":       {"cheap", "cheap-looking", "cheaply", "cheapness"},
    "breathable":  {"breathable", "breathability", "breathe", "airy", "ventilated"},
    "stuffy":      {"stuffy", "hot", "sweaty", "unventilated"},
    "sleek":       {"sleek", "streamlined", "sleeker"},
    "bulky":       {"bulky", "bulk", "bulkier", "bulkiness"},
    "retro":       {"retro", "vintage", "throwback", "old-school", "oldschool"},
    "futuristic":  {"futuristic", "future", "sci-fi", "space-age"},
    "chunky":      {"chunky", "chunk", "chunkier", "dad shoe", "dad-shoe"},
    "slim":        {"slim", "slimmer", "low-profile", "lowprofile", "trim"},
    "bold":        {"bold", "bolder", "boldly"},
    "subtle":      {"subtle", "subtly", "understated"},
    "colorful":    {"colorful", "colourful", "vibrant", "vivid"},
    "muted":       {"muted", "toned-down", "neutral", "understated"},
    "minimalist":  {"minimalist", "minimal", "minimalism"},
    "ornate":      {"ornate", "elaborate", "decorated", "busy-detailed"},
    "iconic":      {"iconic", "icon", "legendary"},
    "trendy":      {"trendy", "trend", "trending", "hyped"},
    "elegant":     {"elegant", "elegance", "refined"},
    "sporty":      {"sporty", "athletic", "sport"},
    "loud":        {"loud", "louder", "flashy"},
    "tonal":       {"tonal", "monochrome", "monochromatic", "same-color"},
    "shiny":       {"shiny", "shine", "glossy", "gloss", "shinier"},
    "matte":       {"matte", "matt", "flat-finish"},
    "textured":    {"textured", "texture", "texturing"},
    "smooth":      {"smooth", "smoother", "smoothness", "sleek-surface"},
}


def canonical(word: str):
    """Map a surface form to its canonical L1 word, or None if not a kansei L1 word."""
    w = word.lower().strip()
    for canon, forms in VARIANTS.items():
        if w in forms:
            return canon
    return None


def all_surface_forms():
    """Return {surface_form: canonical} for fast multi-word + single-word matching."""
    out = {}
    for canon, forms in VARIANTS.items():
        for f in forms:
            out[f] = canon
    return out


if __name__ == "__main__":
    print(f"{len(PAIRS)} pairs -> {len(L1_WORDS)} L1 words")
    print(f"{sum(len(v) for v in VARIANTS.values())} total surface forms")
    assert len(PAIRS) == 20
    assert len(L1_WORDS) == 40
    assert all(canonical(w) for w in L1_WORDS), "every L1 word must map to itself"
    print("lexicon OK")
