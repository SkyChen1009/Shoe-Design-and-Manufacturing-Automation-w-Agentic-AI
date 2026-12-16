"""Part ablation, one command (doc/eval/part_ablation_spec.md).

    python run.py --stage render|masks|measure|report|all [--design <name> ...]

render   S1  align.py    side alignment + side / 3/4 renders
masks    S2  masks.py    point-prompt masks (round 1); annotate.py builds the
                         seam polygons; bench.py persam / wb the benchmark inputs
measure  S3  bench.py    every variant through score.py (fills + CLIP style score)
report   S4  bench.py    analyse -> bench/*.csv, bench_report.py -> REPORT.md

Round 3 (2026-12-08): style score = root sentence minus its plain twin, no
thresholds, no random controls. Rounds 1 and 2 (code and results) are kept in
results/part_ablation/round1_point and round2_rtilde.
"""
import argparse
import time

import config as C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all", choices=["render", "masks", "measure", "report", "all"])
    ap.add_argument("--design", nargs="*", default=None)
    a = ap.parse_args()
    designs = a.design or list(C.DESIGNS)
    stages = ["render", "masks", "measure", "report"] if a.stage == "all" else [a.stage]
    for st in stages:
        t = time.time()
        if st == "render":
            import align
            for d in designs:
                print("render", d, align.run(d)["iou_full"], flush=True)
        elif st == "masks":
            import annotate
            import bench
            import masks
            for d in designs:
                masks.run(d)
                annotate.build(d)
                bench.persam(d)
                bench.wb(d)
        elif st == "measure":
            import bench
            for v in bench.VARIANTS:
                bench.measure(v, designs)
        elif st == "report":
            import bench
            import bench_report
            bench.analyse()
            bench_report.run()
        print(f"stage {st}: {time.time() - t:.0f}s", flush=True)


if __name__ == "__main__":
    main()
