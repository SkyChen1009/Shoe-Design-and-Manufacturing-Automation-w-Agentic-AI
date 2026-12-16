"""Probe: SAM multimask outputs at hand-placed anatomical points on the pilot
side view. Exploratory only, not part of the pipeline."""
import os, sys
sys.path.insert(0, r"D:\Sky\KE engine\KanseiAgents\agents\eval\part_ablation")
import numpy as np, cv2
from PIL import Image
import config as C
sys.path.insert(0, C.PERSAM)
from per_segment_anything import SamPredictor, sam_model_registry

base = os.path.join(C.RESULTS, C.PILOT)
img = np.asarray(Image.open(os.path.join(base, "side/i2d.png")).convert("RGB"))
fg = np.asarray(Image.open(os.path.join(base, "side/i2d_fg.png")).convert("L")) > 127
sam = sam_model_registry["vit_h"](checkpoint=os.path.join(C.WEIGHTS, "sam_vit_h_4b8939.pth")).cuda().eval()
p = SamPredictor(sam)
p.set_image(img)
# (x, y) on the 1024 design image, read off the picture
PTS = {"toe_box": (90, 700), "vamp": (330, 620), "upper": (760, 420),
       "counter": (930, 560), "eyelet": (640, 270), "collar": (700, 200)}
rows = []
for name, (x, y) in PTS.items():
    neg = [v for k, v in PTS.items() if k != name]
    m, sc, _l, _h = p.predict(point_coords=np.array([(x, y)] + neg),
                         point_labels=np.array([1] + [0] * len(neg)), multimask_output=True)
    tiles = []
    for k in range(3):
        t = img.astype(np.float32) * 0.35 + 255 * 0.65
        mm = m[k] & fg
        t[mm] = img[mm] * 0.4 + np.array([230, 25, 75]) * 0.6
        t = t.astype(np.uint8)
        cv2.circle(t, (x, y), 12, (0, 200, 0), -1)
        t = cv2.resize(t, (300, 300))
        cv2.putText(t, f"{name} m{k} {sc[k]:.2f} {mm.sum()/fg.sum():.0%}", (5, 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
        tiles.append(t)
    rows.append(np.hstack(tiles))
Image.fromarray(np.vstack(rows)).save(sys.argv[1])
