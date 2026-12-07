---
name: project-cavity-fit-last-inside
description: Since 2026-10-29 the cavity keeps the Meshy mesh exactly as generated (repaired once) and shrinks the last to fit; never stretch or bend the shoe
metadata:
  node_type: memory
  type: project
  originSessionId: d281590a-04d8-4f76-a7a5-2679b6c99483
  modified: 2026-11-04T18:35:56.394Z
---

On 2026-10-29 the admin replaced the FFD "bend the shoe to the last" cavity with:
1. Repair the generated mesh ONCE on arrival (merge, fill, fins, unite pieces); never patch, voxel-rebuild, bend OR STRETCH it afterwards. Meshes needing heavy repair (>2% fin faces) are turned back: "generate again".
2. Fit the largest last that holds a 5 mm wall inside it (voxel envelope), scaling the last per axis; ~70-80% of a US M 9 last is acceptable ("75% 就 75% 吧，無所謂"). Warn only.
3. Eyelets still punched through; under a tongue the last gives in height.
4. 2026-10-30: "largest" = LENGTH FIRST (admin chose it over max volume / uniform): length as long as it fits, then width, then height. Retro chic went 70/73/70% -> 95/87/51%; the last is only the basis for the cut, so a flat cavity is accepted.
5. 2026-11-02, two changes:
   - **Heel placement:** the last's heel now sits at the design's heel cup, not at the back of the sole (`heel_offset`, option "a"; the admin said "暫時", meaning for now). This fixed a chunky shoe whose fit failed at 50/50/50; it now fits at 83/72/50.
   - **Roof:** the cutter's top is raised to 5 mm under the outer skin, so there is no fill between the last and the vamp. The admin said "我不要這個填補區域". Only the cutter is raised; the shoe is not deformed.
   - **Hollow (later 2026-11-02):** the admin said "其餘的填充也要移除" and approved writing it into cavity.py. The `hollow()` step:
     - removes all room fill above the last's bottom (`HOLLOW_MARGIN_MM` 3, smoothing `HOLLOW_SMOOTH` 12);
     - under the tongue, cuts up to the slit (`TONGUE_MIN_MM` 10 tells a tongue from a lace).
     The pink wedge under the low-top's tongue is gone. High-tops still fail: Meshy's own side hollows lie close to the skin.
   - **Tongue edges:** the admin said "鞋舌兩側邊緣還有一小條粉色需要清掉". The slit under the tongue now counts as the shoe's inside:
     - covered air over the last's top, under ≥ `TONGUE_MIN_MM` 6 of material;
     - at 10, the tongue's 8 mm tail left a plate.
   - **Delivery checks:** the admin said "低筒、高筒的要求皆要做為mesh agent 交付成果前的檢核機制". `delivery_checks` → `deliverable`, and `tools.deliver` refuses a fit that fails. The checks:
     - one closed piece;
     - breach 0;
     - thin ≤ 5;
     - no fill: material above the last's bottom more than 12 mm from the outside, ≤ 0.2 cm³;
     - the foot goes in: ≥ 95% of the last's room reached from outside through an 8 mm passage.
   - **Validated on old results:** the v2 pink wedge (9.8 cm³), the sealed no-roof high-top (0% reached) and the v3 tongue strip (0.55 cm³) all fail.
   - **RELAXED 2026-11-05.** The admin said "薄壁點已經不是重點了，只要是閉合的就可以…也不用考慮高度卡50%以及腳放不放的進去的問題，只有可以切出對應尺寸的空腔即可". In AskUserQuestion the admin chose: keep the scaling, and keep both no_breach and no_fill. The checks are now only one closed piece + no breach + no fill. Thin points and foot_goes_in are reported, not judged. FIT_WARN / warnings were removed; the last's fit % is never a reason for a new design. Session fe324fac's saved fits were re-judged and 010429 sole (96/90/57) was delivered. Do not reinstate them without asking.
6. Exception, 2026-11-03: the admin approved carving the outsole tread 1.2 mm into the ground face (`carve_tread`, before the cavity). Nothing is stretched and the size is unchanged. See [[project-outsole-drawing]].
7. 2026-11-01: the admin rejected cutting the lacing throat open (see [[project-design-realism-first]]).

**Why:** the admin wants the design untouched in detail and size; I once stretched the shoe per axis to fit the whole last and the admin rejected it firmly ("我就是不用拉伸到鞋子你又拉伸到鞋子").

**How to apply:** never resize/stretch/deform the generated shoe to make room — not even uniform per-axis scaling — unless the admin asks. The admin had replied by quoting the stretch option under "需讓我決定的" and I read it as the choice; when a reply only quotes an option without plainly choosing it, confirm before building. The 2D prompt sends up to 3 exemplar images with images.edit; the prompt is admin-only (`<stem>.prompt.txt`), never shown in the UI. See [[project_ke_engine]], [[feedback_measure_over_llm]].
