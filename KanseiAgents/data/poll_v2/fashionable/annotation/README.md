# Annotation: "fashionable" reference set

Copy `items_template.csv` to `items_<your name>.csv` and fill in, for each image in `images/`:

- **is_root**: is this shoe "fashionable" to you? `yes`, `no` or `unsure`.
- **material**: the material covering most of the upper: smooth leather, suede, canvas, mesh, synthetic, uncertain.
- **main_colour**: the upper's main colour, one of black, blue, brown, grey, green, orange, pink, purple, red, white, yellow.

Then copy `triplets_template.csv` to `triplets_<your name>.csv`: each row shows three
shoes from `triplets/`; write the one that differs most from the other two in
**details and proportions** (ignore colour): `a`, `b` or `c`.

Work alone, about 30-40 minutes. Do not look at `key.json`.
When everyone is done: `python agreement.py items_*.csv`.
