"""Download the model weights for the part-ablation experiment.

Usage:  python fetch_weights.py <dest_dir>

Every file is checked against the byte size recorded on 2026-12-07; a file
that already exists with the right size is skipped, so re-running is safe.
"""
import sys
import urllib.request
from pathlib import Path

# (local path under dest, url, expected bytes)
DIRECT = [
    ("weights/open_clip_ViT-L-14_laion2b_s32b_b82k.bin",
     "https://huggingface.co/laion/CLIP-ViT-L-14-laion2B-s32B-b82K/resolve/main/open_clip_pytorch_model.bin",
     1710631365),
    ("weights/big-lama.pt",
     "https://github.com/Sanster/models/releases/download/add_big_lama/big-lama.pt",
     205669692),
    ("weights/sam_vit_h_4b8939.pth",
     "https://dl.fbaipublicfiles.com/segment_anything/sam_vit_h_4b8939.pth",
     2564550879),
]

# (local dir under dest, HF repo id, expected size of model.safetensors)
HF_SNAPSHOTS = [
    ("hf/grounding-dino-base", "IDEA-Research/grounding-dino-base", 933400872),
    ("hf/dinov2-base", "facebook/dinov2-base", 346345912),
]


def download(url: str, out: Path, size: int) -> None:
    if out.exists() and out.stat().st_size == size:
        print(f"[skip] {out.name} already complete")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    print(f"[get ] {out.name}  ({size / 1e6:.0f} MB)")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        done, last = 0, -1
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            pct = done * 100 // size
            if pct != last and pct % 5 == 0:
                print(f"       {pct}%", flush=True)
                last = pct
    if tmp.stat().st_size != size:
        raise SystemExit(f"size mismatch for {out.name}: got {tmp.stat().st_size}, want {size}")
    tmp.replace(out)


def main() -> None:
    dest = Path(sys.argv[1]).resolve()
    for rel, url, size in DIRECT:
        download(url, dest / rel, size)

    from huggingface_hub import snapshot_download
    for rel, repo, size in HF_SNAPSHOTS:
        local = dest / rel
        print(f"[hf  ] {repo}")
        snapshot_download(repo_id=repo, local_dir=local,
                          allow_patterns=["*.json", "*.txt", "model.safetensors"])
        got = (local / "model.safetensors").stat().st_size
        if got != size:
            raise SystemExit(f"size mismatch for {repo}: got {got}, want {size}")
    print("all weights OK")


if __name__ == "__main__":
    main()
