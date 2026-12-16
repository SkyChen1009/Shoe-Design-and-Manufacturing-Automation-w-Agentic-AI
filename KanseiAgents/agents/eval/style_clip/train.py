"""Shoe-style CLIP: LoRA fine-tune of open_clip ViT-L/14 on the side-view set (Shoe-CLIP method).

Runs in .venv-eval (torch + open_clip). Data: results/style_clip/train_data/dataset.jsonl.

Split per style (seeded): 10 test (never seen in training or model choice),
5 validation (early stopping only), the rest train (fashionable 30, others 45).

Text: the caption template is ~112 CLIP tokens and CLIP keeps 77, which would cut off
the heel and sole sentences. So every sample's text is "The overall style is X."
followed by part sentences, shuffled each step while training and in order otherwise,
added until 77 tokens are full. Over the epochs every part sentence gets used.

LoRA (rank 16) on the MLP layers of both towers; everything else frozen. The
attention out_proj is not wrapped: nn.MultiheadAttention reads its weight directly.

    python train.py split          write the split
    python train.py train          fine-tune, early stop on validation loss
    python train.py eval           test-set style accuracy: base vs fine-tuned
"""
import argparse, json, math, os, random, re, sys, time

import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "part_ablation"))
import config as C  # noqa: E402  (REPO, WEIGHTS)

DATA = os.path.join(C.REPO, "results", "style_clip", "train_data")
OUT = os.path.join(C.REPO, "results", "style_clip", "model")
POLL = os.path.join(C.REPO, "KanseiAgents", "data", "poll")
CLIP_W = os.path.join(C.WEIGHTS, "open_clip_ViT-L-14_laion2b_s32b_b82k.bin")
ROOTS = ("classic", "fashionable", "minimal", "retro", "sporty")
SEED = 20261209
N_TEST, N_VAL = 10, 5
RANK, ALPHA = 16, 32
LR, WD = 1e-4, 0.1           # LoRA learning rate; the paper's 5e-6 is for full fine-tuning
BATCH = 32
MAX_EPOCHS, PATIENCE = 40, 7  # patience 7 as in the paper
CTX = 77


# ── LoRA ─────────────────────────────────────────────────────────────────
class LoRA(nn.Module):
    def __init__(self, base: nn.Linear, r=RANK, alpha=ALPHA):
        super().__init__()
        self.base = base
        self.a = nn.Parameter(torch.randn(r, base.in_features) / math.sqrt(base.in_features))
        self.b = nn.Parameter(torch.zeros(base.out_features, r))
        self.s = alpha / r

    @property
    def weight(self):            # open_clip reads mlp.c_fc.weight.dtype
        return self.base.weight

    def forward(self, x):
        return self.base(x) + (x @ self.a.t() @ self.b.t()) * self.s


def add_lora(model):
    n = 0
    for tower in (model.visual.transformer, model.transformer):
        for blk in tower.resblocks:
            blk.mlp.c_fc = LoRA(blk.mlp.c_fc)
            blk.mlp.c_proj = LoRA(blk.mlp.c_proj)
            n += 2
    return n


def lora_state(model):
    return {k: v.detach().cpu() for k, v in model.state_dict().items() if k.endswith((".a", ".b"))}


def load_model(lora_path=None):
    import open_clip
    m, _, pre = open_clip.create_model_and_transforms("ViT-L-14", pretrained=CLIP_W)
    for p in m.parameters():
        p.requires_grad = False
    if lora_path:
        add_lora(m)
        missing = m.load_state_dict(torch.load(lora_path, map_location="cpu"), strict=False)
        assert not missing.unexpected_keys, missing.unexpected_keys
    return m, pre


# ── data ─────────────────────────────────────────────────────────────────
def records():
    return [json.loads(l) for l in open(os.path.join(DATA, "dataset.jsonl"), encoding="utf-8") if l.strip()]


def make_split():
    rng = random.Random(SEED)
    split = {}
    for r in ROOTS:
        ims = sorted(x["image"] for x in records() if x["root"] == r)
        rng.shuffle(ims)
        for i, im in enumerate(ims):
            split[im] = "test" if i < N_TEST else "val" if i < N_TEST + N_VAL else "train"
    os.makedirs(OUT, exist_ok=True)
    json.dump(split, open(os.path.join(OUT, "split.json"), "w", encoding="utf-8"), indent=0)
    for r in ROOTS:
        c = [split[x["image"]] for x in records() if x["root"] == r]
        print(f"{r:12s} train {c.count('train')}  val {c.count('val')}  test {c.count('test')}")


def text_for(rec, tok_len, shuffle):
    parts = [s for s in re.split(r"(?<=\.)\s+", rec["caption"].strip()) if s]
    if shuffle:
        random.shuffle(parts)
    out = f"The overall style is {rec['root']}."
    for s in parts:
        cand = out + " " + s
        if tok_len(cand) > CTX - 2:     # start / end tokens
            continue
        out = cand
    return out


def image(path, pre, aug=None):
    im = Image.open(os.path.join(DATA, path)).convert("RGB")
    if aug:
        im = aug(im)
    return pre(im)


# ── training ─────────────────────────────────────────────────────────────
def clip_loss(m, ims, toks):
    with torch.autocast("cuda", dtype=torch.bfloat16):
        fi = F.normalize(m.encode_image(ims).float(), dim=-1)
        ft = F.normalize(m.encode_text(toks).float(), dim=-1)
    logits = m.logit_scale.exp() * fi @ ft.t()
    y = torch.arange(len(ims), device=ims.device)
    return (F.cross_entropy(logits, y) + F.cross_entropy(logits.t(), y)) / 2


def train():
    import open_clip
    from open_clip.tokenizer import _tokenizer
    import torchvision.transforms as T
    torch.manual_seed(SEED)
    random.seed(SEED)
    dev = "cuda"
    split = json.load(open(os.path.join(OUT, "split.json"), encoding="utf-8"))
    recs = records()
    tr = [x for x in recs if split[x["image"]] == "train"]
    va = [x for x in recs if split[x["image"]] == "val"]
    m, pre = load_model()
    n = add_lora(m)
    m = m.to(dev)
    params = [p for k, p in m.named_parameters() if k.endswith((".a", ".b"))]
    for p in params:
        p.requires_grad = True
    print(f"LoRA layers {n}, trainable {sum(p.numel() for p in params) / 1e6:.2f}M params; train {len(tr)}, val {len(va)}")
    tok = open_clip.get_tokenizer("ViT-L-14")
    tok_len = lambda s: len(_tokenizer.encode(s))
    aug = T.Compose([T.RandomHorizontalFlip(), T.RandomResizedCrop(224, scale=(0.85, 1.0), ratio=(0.95, 1.05))])
    opt = torch.optim.AdamW(params, lr=LR, weight_decay=WD)
    steps = MAX_EPOCHS * math.ceil(len(tr) / BATCH)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=LR, total_steps=steps, pct_start=0.1)

    # fixed validation batch: no augmentation, part sentences in order
    va_ims = torch.stack([image(x["image"], pre) for x in va]).to(dev)
    va_tok = tok([text_for(x, tok_len, False) for x in va]).to(dev)

    def val_loss():
        m.eval()
        with torch.no_grad():
            return clip_loss(m, va_ims, va_tok).item()

    log, best, bad = [], val_loss(), 0
    print(f"epoch 0  val {best:.4f}  (before fine-tuning)")
    log.append({"epoch": 0, "val": best})
    torch.save(lora_state(m), os.path.join(OUT, "lora.pt"))
    t0 = time.time()
    for ep in range(1, MAX_EPOCHS + 1):
        m.train()
        random.shuffle(tr)
        tl = []
        for i in range(0, len(tr), BATCH):
            b = tr[i:i + BATCH]
            if len(b) < 2:
                continue
            ims = torch.stack([image(x["image"], pre, aug) for x in b]).to(dev)
            toks = tok([text_for(x, tok_len, True) for x in b]).to(dev)
            loss = clip_loss(m, ims, toks)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            tl.append(loss.item())
        v = val_loss()
        log.append({"epoch": ep, "train": sum(tl) / len(tl), "val": v})
        flag = ""
        if v < best:
            best, bad, flag = v, 0, "  *saved"
            torch.save(lora_state(m), os.path.join(OUT, "lora.pt"))
        else:
            bad += 1
        print(f"epoch {ep:2d}  train {log[-1]['train']:.4f}  val {v:.4f}  {time.time() - t0:.0f}s"
              f"  peak {torch.cuda.max_memory_allocated() / 1e9:.1f}GB{flag}", flush=True)
        if bad >= PATIENCE:
            print(f"early stop: no val improvement for {PATIENCE} epochs")
            break
    json.dump({"log": log, "best_val": best, "hparams": {
        "rank": RANK, "alpha": ALPHA, "lr": LR, "wd": WD, "batch": BATCH, "max_epochs": MAX_EPOCHS,
        "patience": PATIENCE, "seed": SEED}}, open(os.path.join(OUT, "train_log.json"), "w"), indent=1)


# ── evaluation ───────────────────────────────────────────────────────────
@torch.no_grad()
def embed_images(m, pre, paths, dev, bs=16):
    out = []
    for i in range(0, len(paths), bs):
        ims = torch.stack([pre(Image.open(p).convert("RGB")) for p in paths[i:i + bs]]).to(dev)
        with torch.autocast("cuda", dtype=torch.bfloat16):
            out.append(F.normalize(m.encode_image(ims).float(), dim=-1))
    return torch.cat(out)


def wilson(k, n, z=1.96):
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return round(c - h, 3), round(c + h, 3)


def evaluate():
    import glob
    import open_clip
    dev = "cuda"
    split = json.load(open(os.path.join(OUT, "split.json"), encoding="utf-8"))
    recs = records()
    te = [x for x in recs if split[x["image"]] == "test"]
    tr = [x for x in recs if split[x["image"]] == "train"]
    y = torch.tensor([ROOTS.index(x["root"]) for x in te])
    tok = open_clip.get_tokenizer("ViT-L-14")
    poll = {r: sorted(glob.glob(os.path.join(POLL, r, "set*", "*.png"))) for r in ROOTS}
    res = {}
    for name, lp in (("base", None), ("finetuned", os.path.join(OUT, "lora.pt"))):
        m, pre = load_model(lp)
        m = m.to(dev).eval()
        fe = embed_images(m, pre, [os.path.join(DATA, x["image"]) for x in te], dev)
        methods = {}
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
            t = F.normalize(m.encode_text(tok([f"a photo of a {r} style sneaker" for r in ROOTS]).to(dev)).float(), dim=-1)
        methods["text_prompt"] = t
        cents = []
        for r in ROOTS:
            e = embed_images(m, pre, poll[r], dev).mean(0)
            cents.append(e / e.norm())
        methods["poll_exemplar_centroid"] = torch.stack(cents)
        cents = []
        for r in ROOTS:
            e = embed_images(m, pre, [os.path.join(DATA, x["image"]) for x in tr if x["root"] == r], dev).mean(0)
            cents.append(e / e.norm())
        methods["train_image_centroid"] = torch.stack(cents)
        res[name] = {}
        for meth, P in methods.items():
            pred = (fe @ P.t()).argmax(1).cpu()
            k = int((pred == y).sum())
            conf = [[int(((y == i) & (pred == j)).sum()) for j in range(len(ROOTS))] for i in range(len(ROOTS))]
            res[name][meth] = {"correct": k, "n": len(y), "acc": round(k / len(y), 3), "wilson95": wilson(k, len(y)),
                               "per_style": {r: conf[i][i] for i, r in enumerate(ROOTS)}, "confusion": conf,
                               "pred": [ROOTS[j] for j in pred.tolist()]}
            print(f"{name:10s} {meth:24s} {k}/{len(y)} = {k / len(y):.0%}  CI {wilson(k, len(y))}  "
                  + " ".join(f"{r[:4]}:{conf[i][i]}" for i, r in enumerate(ROOTS)))
        del m
        torch.cuda.empty_cache()
    # paired comparison on the same test images: exact two-sided McNemar on the discordant pairs
    res["images"] = [x["image"] for x in te]
    res["mcnemar"] = {}
    for meth in res["base"]:
        bb = [p == x["root"] for p, x in zip(res["base"][meth]["pred"], te)]
        ff = [p == x["root"] for p, x in zip(res["finetuned"][meth]["pred"], te)]
        only_f = sum(f and not b for b, f in zip(bb, ff))
        only_b = sum(b and not f for b, f in zip(bb, ff))
        n, k = only_f + only_b, min(only_f, only_b)
        pv = min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0
        res["mcnemar"][meth] = {"only_finetuned_right": only_f, "only_base_right": only_b, "p": round(pv, 3)}
        print(f"McNemar {meth:24s} only fine-tuned right {only_f}, only base right {only_b}, p = {pv:.3f}")
    res["note"] = ("Test labels are the search word confirmed by GPT-4.1-mini's blind five-way pick, "
                   "so accuracy measures agreement with that labelling, not with human judgement. "
                   "Confusion rows = true style, columns = predicted, order " + ",".join(ROOTS))
    json.dump(res, open(os.path.join(OUT, "eval_test.json"), "w"), indent=1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=("split", "train", "eval"))
    {"split": make_split, "train": train, "eval": evaluate}[ap.parse_args().stage]()
