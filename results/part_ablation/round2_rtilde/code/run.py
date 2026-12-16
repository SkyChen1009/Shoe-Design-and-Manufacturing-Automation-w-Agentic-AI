"""Part ablation, one command (doc/eval/part_ablation_spec.md).

    python run.py --stage render|masks|score|report|bench|all [--design <name> ...]

render  S1  align.py   side alignment + side / 3/4 renders (pilot: + Workbench)
masks   S2  masks.py   six part masks per evaluation image
score   S3  score.py   LaMa leave-one-out, random controls, Shapley, bootstrap
report  S4  report.py  Table A / Table B, REPORT.md, CSVs (round 1, point masks)
bench       bench.py   round 2: polygon masks (annotate.py build) + the four
                       benchmarks + the full REPORT.md (bench_report.py);
                       bench_all.ps1 runs the same measurements unattended

The pilot runs first in `score` (it fixes delta, spec §5); the other designs
reuse that delta.
"""
import argparse
import time

import config as C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all",
                    choices=["render", "masks", "score", "report", "bench", "all"])
    ap.add_argument("--design", nargs="*", default=None)
    a = ap.parse_args()
    designs = a.design or list(C.DESIGNS)          # pilot first
    stages = ["render", "masks", "score", "report"] if a.stage == "all" else [a.stage]
    for st in stages:
        t = time.time()
        if st == "render":
            import align
            for d in designs:
                print("render", d, align.run(d)["iou_full"], flush=True)
        elif st == "masks":
            import masks
            for d in designs:
                masks.run(d)
        elif st == "score":
            import score
            score.run_all(designs)
            score.analyse()                         # R~, CIs, Δ, heads, CP4, CP5 -> CSVs
        elif st == "report":
            import report
            report.run()
        elif st == "bench":
            import annotate
            import bench
            import bench_report
            for d in designs:
                annotate.build(d)
                bench.persam(d)
                bench.wb(d)
            for v in bench.VARIANTS:
                bench.measure(v, designs)
            bench.analyse()
            bench_report.run()
        print(f"stage {st}: {time.time() - t:.0f}s", flush=True)


if __name__ == "__main__":
    main()
