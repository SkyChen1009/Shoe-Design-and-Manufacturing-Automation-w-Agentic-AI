---
name: project-kansei-relevance-plan
description: "Planned (not built, 2026-10-30) check that a generated 2D sketch / 3D mesh actually carries its kansei word; admin wants the full plan before building"
metadata:
  node_type: memory
  type: project
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-10T17:32:29.361Z
---

Admin (2026-10-30): "we must ensure the 3D mesh relates to its kansei word" — wanted a full plan, NOT built yet; ask before building.

Plan agreed in outline (measured first, LLM second, people calibrate):
1. Measured gate: render mesh lateral (render_views/Blender) -> prune -> extract_2d landmarks -> parameter vector. Compare (a) to the 2D sketch's vector (did Meshy keep it), (b) normalised distance (diversity.py style: |a-b| / corpus range, averaged) to own path's exemplars vs sibling paths' exemplars -> nearest-path rank / margin.
2. Comparative SD gate (sd_score): mesh render ranked among the branch's committed images on "not <word> <-> <word>"; percentile vs own exemplars' median.
3. People: mesh renders put into the Lead poll; picks + means/not_means are ground truth; calibrate gate thresholds by agreement.
Runs on the 2D sketch before Meshy (saves 30 credits) and again on the mesh; failure feeds missing features back into the prompt (closed loop, max N rounds).

**How to apply:** when the admin says to build it, start with gate 1 at both stages; see [[feedback_measure_over_llm]], [[project-cavity-fit-last-inside]].

**2026-11-03 revision:** the admin asked to simplify ("我不要這個評估機制過於複雜"). Requirements:
- Keep expert annotations as few-shot examples.
- Every regeneration must give constructive suggestions for the 2D image.

The simplified draft, proposed and not yet approved:
1. One vision-LLM rating per kansei word, on a 1–5 scale, with the expert few-shot and 2–3 of the path's reference images beside it.
2. One measured check at the mesh stage: silhouette overlap with the 2D image (retention).
3. A failed word returns a concrete edit (which part, which direction, which reference) into `generate_design` `extra`.

Earlier multi-distance plans were dropped as too complex.

**2026-11-03, the admin's second revision:** silhouette overlap is rejected, because colour and material change too, not only shape.
- It is replaced by **feature hits**. The feature checklist for each kansei word comes from the expert's comments, collected in the same annotation as the few-shot scores.
- The checklist is checked on the 2D image, then on the 3D renders. Retention means the features hit in 2D are still present in 3D.
- Missed or lost features go back to the 2D generation as constructive edits.

**2026-11-11, written into the 1109 deck (slides 28-31), still proposed and not built:** the admin supplied a draft and asked me to simplify it and fix its holes without listing them.
- Experts label 10 shoes, 2 per style (one strong, one weak), each rated on its style and all 5 features, so all 30 words get 2 examples. The same 10 are tested leave-one-out; no extra labelling.
- LLM-surveyed features count only once an expert approves them. Each shoe gets a target list of up to 5 features per word, fitted to the user's reading and comments, with avoid features.
- Hit rate = (yes + half partial) / target list; retention = 3D score / 2D score. Gates apply per word, 70% before Meshy and 80% before the cavity cut, both provisional.
- Judge LLM A never sees the design prompt; LLM B from another vendor rechecks only partial answers and words within 10 points of the mark.
- Rounds stay inside the existing limit of 3 designs per selection. A user comment beats a checklist feature for that shoe.
