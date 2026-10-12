# Comparison & Reporting Engine — Research Findings + Implementation Plan

Branch: `feat/visual-compare-engine-refactor-v2` · Engine target: `align-v1`

## Context

Pixel Perfect UI compares a Figma design against a live website/app and reports differences with cropped screenshots pinpointing each issue. The reports are currently unreliable at *localization*: markers and crops frequently land in the wrong place, and the visual layer contributes findings with no location at all.

Research covered [awesome-regression-testing](https://github.com/mojoaxel/awesome-regression-testing), [prash5t/design-compare-tool](https://github.com/prash5t/design-compare-tool), and the wider OSS field, cross-referenced against our own code. The research and the code trace converge on one root cause, and it is not the matcher.

**Root cause.** Figma canvas coordinates and DOM CSS coordinates are mapped into screenshot-pixel space by *re-deriving* independent per-axis scales — `scale_x = img_width/extent_w`, `scale_y = img_height/extent_h` (`comparator.py:3629`, `:3660`). Both mappings are in fact analytically known and isotropic: Figma exports at a fixed `export_scale = 2` (`figma_extractor.py:1439`, reported at `:1483`) and Playwright captures at `capture_dpr = 2` (`web_analyzer.py:851`). The re-derivation disagrees with the true scale — differently on each axis — whenever Figma bleeds stroke/effect padding into the export or Chromium's full-page stitching height differs from `page_height × dpr`. Worse, when the resulting box fails the sanity gate, `_attach_issue_previews` retries with the **untransformed raw coordinates** (`comparator.py:3570-3573`), so a wrong crop is drawn instead of no crop.

Two further consequences of the same root cause:

- **The icon glyph gate is comparing near-arbitrary patches.** `_icon_hash_signature` (`comparator.py:2704`) is called with raw Figma canvas bounds against the Figma PNG and raw CSS bounds against the website PNG (`:2689-2690`). Both crops are misplaced, so the gate at `:2950-2966` is not doing what it claims. Registration must therefore be available *during* stage 1, not only at evidence time.
- **DOM bounds and the screenshot come from two different page loads.** `analyze_website` calls `capture_screenshot` (`web_analyzer.py:2318`) and then `extract_dom_structure` (`:2339`), each opening its own page — and the DOM page omits `device_scale_factor` entirely (`:1831`). Lazy content and animation state can genuinely differ. This is why an *estimated* registration with a residual test is still needed even though the analytic mapping exists: the analytic mapping is the prior, the estimate is the verification.

## Research findings

### Our architecture is the right one, and we are ahead of the field

Nobody has built this well in the open. The four projects doing Figma-node-tree ↔ DOM-computed-styles diffing are all under 600 commits with under 15 stars *combined*. There is no commercial open-source incumbent — Builder.io, Anima and Locofy are all one-way generators, not QA tools. `prash5t/design-compare-tool` is a 3-day, 10-commit Flask demo of "SSIM + `findContours`" with **no LICENSE file** (all rights reserved — we cannot copy from it) and a naive `cv2.resize` stretch. Nothing to take technically.

All serious prior art converges on: **deterministic measurement, LLM only for explanation.** That validates keeping AI out of this phase.

### What we are borrowing (all MIT)

| Source | Idea | Where it lands |
|---|---|---|
| [ehdrms785/design-drift](https://github.com/ehdrms785/design-drift) | Node↔DOM correspondence via text anchors + global affine estimated with **Theil–Sen**, hierarchy-constrained | `registration.py` — the core of this plan |
| [kosaki08/uimatch](https://github.com/kosaki08/uimatch) | **ΔE2000**, not ΔE76; `report.json` as a stable contract | `color_metrics.py`; `DiffReport.registration` |
| [gemini-testing/looks-same](https://github.com/gemini-testing/looks-same) | The only OSS engine with native `diffClusters`; CIEDE2000 ΔE 2.3 default; antialiasing tolerance | Threshold defaults + a clustering oracle to validate against |
| [Jumposc/verity](https://github.com/Jumposc/verity) | Spacing as geometric **boundary distance**, not nested padding sums | Harness reflow-set ground truth (Phase 7.4) |
| [saiffmirza/kiyas](https://github.com/saiffmirza/kiyas) | **CSS-mutation-injection eval harness** — ground truth without hand-labelling | Phase 7 |
| [dmtrKovalenko/odiff](https://github.com/dmtrKovalenko/odiff) | `ignoreRegions`; stdio JSON server mode | Optional later mask accelerator; API shape only for now |

### What we are deliberately not adopting

`dssim` is **AGPL-3.0** — a hosted-service blocker; `skimage.metrics.structural_similarity(full=True)` is BSD and gives us the per-pixel map anyway. `perceptualdiff` is GPL-2.0 and dead since 2016. `blink-diff` was archived by Yahoo in 2020. `Resemble.js` is in self-declared low-maintenance mode and needs `node-canvas`. `UIED` is Apache-2.0 but Python-3.5-era. `OmniParser`'s earlier Ultralytics checkpoints retain AGPL — a licensing trap if we ever go the detection route.

**Nothing needs to be added to `requirements.txt`.** OpenCV 4.10, scikit-image 0.24 (which ships `deltaE_ciede2000`), NumPy 2.0.2 and Pillow 10.4 cover the entire plan. Theil–Sen and RANSAC are hand-rolled (≤500 anchors, O(n²) pairwise slopes is microseconds) so we avoid an implicit `scipy` dependency.

## Approach

Three additions, keeping the 4135-line `UIComparator` as the semantic layer:

1. **Registration** — one coordinate vocabulary with enforced space-typing, analytic mappings from the known scales, verified by a robust affine fit over text anchors. Isotropy enforced. Confidence-scored, and at low confidence it reports "location unavailable" rather than guessing.
2. **Region engine** — warp → ΔE2000 ∧ SSIM mask → morphological close → `connectedComponentsWithStats` → merged, ranked bounding boxes. Regions are pixel-derived, so they are immune to registration error and become the preferred crop source.
3. **Mutation harness** — fixture pages, injected CSS deltas, machine-generated ground-truth boxes, recall/precision/localization scoring.

---

## Phase 0 — Pin the ground truth (no product code)

- `backend/scripts/replay_job.py` — promote `/tmp/replay2.py` into the repo. Emits a stable, diffable **digest**: sorted `(type, severity, element_name, element_selector, description, figma_coords, website_coords)` + counts. Include the cache-TTL workaround as a `--refresh-cache-mtime` flag rather than tribal knowledge.
- Record the v1 digest for job `6ac7e859` → `backend/tests/baselines/6ac7e859.v1.json`. Every later phase diffs against this.
- `backend/pytest.ini` — `testpaths = tests`, markers `slow`/`playwright`/`harness`, `addopts = -m "not harness"`.
- Restore `backend/tests/conftest.py` verbatim from `f906fc5` (the only file in that commit's test set that still applies unchanged).

## Phase 1 — `backend/app/services/geometry.py`

Pure, no I/O. `Space` enum (`FIGMA_CANVAS`, `FIGMA_IMAGE`, `WEB_CSS`, `WEB_IMAGE`), frozen `Box` (with `iou`, `clipped_to` returning retained-area ratio, `from_bounds`, `to_int_dict`), frozen `Similarity` (`sx, sy, tx, ty, src, dst`; `anisotropy`, `apply_box`, `inverse`, `then`, `isotropic`, `identity`).

`then()` **raises on space mismatch.** That single assertion is what structurally prevents the bug we are fixing — today nothing stops CSS px being fed to a Figma-space transform.

## Phase 2 — `backend/app/services/registration.py`

**Data:** `RegistrationMethod` (`ANALYTIC` / `ANCHOR_REFINED` / `ANCHOR_ONLY` / `DEGRADED`), `SideMapping` (transform, confidence, source, warnings, image_size), `Registration` (figma + website mappings, `cross: Similarity | None` for FIGMA_IMAGE→WEB_IMAGE, `cross_confidence`, method, anchor/inlier counts, `residual_px_p50/p95`, anisotropy, `degraded_reason`, `to_dict()`).

**Analytic mappings — sanity-check, never re-derive.**

- `build_figma_mapping`: prefer `image_export_settings.scale`; origin from `selected_node_bounds`. Compute `implied = img_w/(extent_w*scale)`; within 2% → confidence 1.0; 2–12% → keep scale, apply the centering correction for bled export padding, confidence 0.85, warn `figma_export_padding`. No `selected_node_bounds` → derive frame from `design_tokens` but force **isotropic** `min(...)`, confidence 0.6. Figma-upload mode → identity, confidence 1.0.
- `build_website_mapping`: `dpr` from `screenshot_metadata.capture_dpr`; component mode takes origin from `component_box_css`. Cross-check `page_width*dpr` vs `img_w` (1% → 1.0); tolerate 3% height drift from Chromium stitching before warning. **Honor `page_metrics.scroll_y`** — silently ignored today. Missing `capture_dpr` → identity, confidence 0.7.

**Cross registration.** Per-axis independently (x and y decouple under a similarity map — no matrix algebra). Anchor centers *plus corners* (corners pin scale where a single-row layout is degenerate on centers alone). Theil–Sen median-of-pairwise-slopes (29% breakdown, no iteration) → RANSAC refine (200 iters, 2-point sample, 12px inlier, LSQ refit on the consensus set) → take whichever has more inliers, tie-break on p95 residual.

**Isotropy enforcement:** if `anisotropy > 0.08`, collapse to a single weighted-median scale and refit translations. A genuine per-axis stretch is *always* either a responsive-layout difference (a finding to report, not absorb) or a capture artifact (to correct uniformly).

**Prior agreement gate:** if the estimate's scale differs from the analytic prior by >8%, or translation by >`max(24px, 2%)`, the prior wins — keep the estimate's residuals as evidence, drop `cross_confidence` to 0.7. Never let 6 noisy text anchors override a known DPR.

Confidence is a documented formula over inlier count, inlier ratio, `exp(-p95/24)` and anisotropy headroom. Tiers: `≥0.75` trustworthy · `0.45–0.75` degraded-but-usable (crops widened, evidence flagged) · `<0.45` → `DEGRADED`, `cross = None`.

**Anchors** come from `anchors_from_text_matches`, which consumes the *existing* `_match_text_blocks` output (`comparator.py:1139`) filtered to high-confidence non-ambiguous non-relaxed matches, weighted by `len(text) × confidence`. No new matching logic, no second DOM pass.

## Phase 3 — Wire registration into `compare()` (synchronous)

Insert after stage-0's early-exit return (`comparator.py:157`), before `_compare_text_content_and_styles` (`:231`). Have `_evaluate_basic_match` (`:403`) *return* the `_match_text_blocks` result it already computes, rather than matching a third time — registration then costs microseconds with no image decode.

Add a single post-pass after `_deduplicate_differences` (`:280`) — `_attach_registered_coordinates(differences)` — filling the new image-space coordinate and provenance fields. One function instead of 57 edit sites; `_coords_from_bounds` (`:3220`) stays untouched and raw bounds remain the semantic layer's currency.

**Fix the icon glyph gate:** `_icon_hash_signature` takes an image-space box; call sites `:2689-2690` map through the registration first. This is a **behavior change** — icon findings will move on replay, and the digest diff must be reviewed, not rubber-stamped.

| `comparator.py` | Fate |
|---|---|
| `_build_figma_evidence_context` :3629 | **Delete** → `build_figma_mapping` |
| `_build_website_evidence_context` :3660 | **Delete** → `build_website_mapping` |
| `_derive_website_canvas_size_from_dom` :3701 | **Move** to `registration.py` (still a page-height fallback) |
| `_transform_coordinates_for_evidence` :3718 | **Delete** — its `<0.5 → None` gate plus the caller's `strict=False` retry *is* the silent-wrong-coords path |
| `_bbox_from_difference` :3743 | **Adapt** — keep clipping and `w<4/h<4`; drop the `retained_area<0.35` / `canvas_area>0.75` heuristics (they compensated for bad transforms) and the `strict` param |
| `_attach_issue_previews` :3514 | **Rewrite** as a driver over `evidence.py`; **delete :3570-3573** (the untransformed fallback) |
| `_save_marked_and_crop_image` :3790, `_resolve_*_image_path` :3614/:3623 | **Move** to `evidence.py` |
| `_run_visual_comparison` :63 | **Adapt** — delegate to `diff_pipeline`; keep `create_visual_diff` for the side-by-side artifact |
| `_match_text_blocks`, `_compare_*`, `_deduplicate_differences`, `_calculate_stage1_detail_score` | **Untouched** — semantic layer |

## Phase 4 — Mask, regions, evidence

**`backend/app/utils/color_metrics.py`** — `delta_e2000_map` / `delta_e2000_pair` via `skimage.color.rgb2lab` + `deltaE_ciede2000`. Point `ColorAnalyzer.compare_colors` (`color_utils.py:124`, currently weighted-RGB "perceptual") at it behind the same return shape.

**`backend/app/services/diff_mask.py`** — `build_mask(figma_png, website_png, reg, *, delta_e_threshold=2.3, ssim_floor=0.90, antialias_dilate_px=2) -> MaskResult`. Warp the website into Figma image space with `cv2.warpAffine(..., INTER_AREA | WARP_INVERSE_MAP, borderValue=sentinel)`; aspect is preserved *by construction* because `reg.cross` is isotropic. This replaces `ImageComparator.calculate_ssim`'s resize-to-min-of-both-dims (`image_utils.py:41-46`), which distorts both images independently.

`mask = (ΔE > threshold) & (SSIM < floor)`. **The conjunction is the point** — it suppresses the two dominant false-positive classes: font hinting (ΔE high, SSIM high) and flat-region gradient banding (SSIM low, ΔE tiny). Antialiasing band: Canny on the Figma side, dilate, require `ΔE > 3×threshold` inside it. Sentinel pixels are excluded and reduce `coverage`. `ignore_regions` parameter wired but unused initially.

**Banding is mandatory in the initial implementation, not deferred.** A 2880×12000 canvas is ~1.4 GB in float32 and the Novara fullpage capture is already in that range. Compute in horizontal bands (`VISUAL_MASK_BAND_PX`, default 4096) with overlap ≥ merge proximity; union components across seams.

**`backend/app/services/region_analyzer.py`** — recover the `f906fc5` version as a starting point (its components + close + merge + classify structure is sound), then fix two real bugs in it: `_merge_nearby_regions` keeps the first component's `area_ratio`/`density`/`severity` after expanding bounds (recompute from the union mask), and merging is a single pass with a `used` set so A-grown-by-B is never re-tested against C (make it union-find/transitive). Return a typed `DiffRegion` (stable `id`, figma/website boxes, `area_ratio`, `diff_density`, `mean/max_delta_e`, `kind` ∈ text|color|geometry|content, severity, rank, `overlaps_text`, `matched_difference_ids`). Cap at `VISUAL_REGION_MAX_REGIONS = 40`, ranked by `(severity, area_ratio × mean_delta_e)`.

**`backend/app/services/region_matcher.py`** — greedy IoU + center-distance linking. A linked `Difference` gets its crop from the **region's** box (pixel-derived, immune to registration error), provenance `diff_region`. Unlinked-but-well-registered keeps `registered_dom`. **Unlinked high-severity regions become new `VISUAL` differences**, replacing `_create_visual_differences` (`:4078`), which today invents one synthetic diff per similarity metric with no location at all. Cap 1 region per difference, 3 differences per region.

**`backend/app/services/evidence.py`** — owns all image writing. Crop margin scales with uncertainty: `max(36, 1.2*max(w,h), 3*residual_p95)`. In the degraded confidence band the box is drawn **dashed** with a widened margin — the user sees "approximately here", which is honest, instead of a confident box in the wrong place.

## Phase 5 — Pipeline placement: split the pass

**Registration goes synchronous; mask/region/crop generation stays in the background thread.**

Registration *must* be synchronous — three synchronous consumers need it (the icon gate, the coordinate post-pass, `decision_trace`) and it costs microseconds. Leaving it in the background thread is what created this bug: the transform was derived twice, in two places, from screenshot dimensions the semantic layer never saw.

Regions *must* stay asynchronous — `build_mask` decodes two multi-megapixel PNGs, runs SSIM and a CIEDE2000 map over the full canvas, and writes up to 80 crop+marker pairs. Moving that in front of the 100% progress event would add seconds to tens of seconds of perceived completion, and the frontend already handles progressive arrival (`ReportDisplay.tsx:665-710` polls `visual_status` / `issue_preview_status`).

**The fix to the async hazard is pinning, not relocation.** Serialize `Registration` onto `DiffReport.registration` synchronously. `_run_visual_enrichment_background` (`comparison_tasks.py:385`) and `_run_issue_preview_enrichment_background` (`:532`) each construct a *fresh* `UIComparator` (`:401`, `:547`) and re-derive contexts from scratch — two independent chances to disagree. After this they call `Registration.from_dict(report.registration)`: same numbers, one derivation.

Also collapse those two background functions into one `_run_enrichment_background(..., stages: set[str])` — the second exists only for the skip-visual case and duplicates ~60 lines of persistence. One thread start instead of `:1061` + `:1067`.

New `backend/app/services/diff_pipeline.py` is the single async entry point (`run_visual_stage`); `enrich_report_with_visual` (`:330`) and `enrich_report_with_issue_previews` (`:364`) become thin wrappers so `comparison_tasks.py` keeps its call shape.

## Phase 6 — Schema and frontend

**`backend/app/models/schemas.py`** — all additive and optional; report JSON lives in a JSON column, so no migration.

- `Difference`: `region_id`, `figma_image_coordinates`, `website_image_coordinates`, `evidence_provenance` (`diff_region` | `registered_dom` | `registered_affine` | `approximate` | `unavailable`), `evidence_confidence`, `evidence_skip_reason`.
- `DiffReport`: `registration`, `diff_regions`, `engine_version = "align-v1"`.

**`config.py`** — `COMPARISON_ENGINE_V2`, `COMPARISON_ENGINE_SHADOW`, `REGISTRATION_MIN_ANCHORS/INLIER_PX/MAX_ANISOTROPY/MIN_CONFIDENCE`, `VISUAL_DELTA_E_THRESHOLD/SSIM_FLOOR/ANTIALIAS_DILATE_PX/MASK_BAND_PX`, `VISUAL_REGION_MIN_AREA_RATIO/WARNING_/CRITICAL_/MERGE_PROXIMITY_PX/MAX_REGIONS`. Register `comparison_engine_v2` in `system_config_service.SYSTEM_CONFIG_DEFAULTS` (`:47`) for runtime admin toggling, as `max_issue_previews` already is.

Leave `PIXEL_DIFF_THRESHOLD` (`config.py:60`) alone — it has no reader, and `f906fc5` silently changed its meaning from 0.95-SSIM to 0.10-fractional, which would break anyone's `.env`.

**Frontend** — mirror the optional fields in `types/report.ts` and fix the latent type lie there (`coordinates` is typed `{x, y}` at `:14` but the backend has always sent `{x, y, width, height}`). In `DiffViewer.tsx:492`: `approximate` → amber "Approximate location" chip with `degraded_reason` in the tooltip; `unavailable` → the existing placeholder plus `evidence_skip_reason`. One banner in `ReportDisplay.tsx` (reuse the `visual_processing` slot at `:1451`) when `cross_confidence < 0.45`. No `report_generator.py` changes — it does not read coordinates.

## Phase 7 — CSS-mutation ground-truth harness

Location: `backend/tests/harness/`.

**Fixtures** — 5–6 self-contained pages, zero network deps: `landing`, `auth` (the Novara shape), `dashboard`, `pricing` (repeated cards — the duplicate-text ambiguity case), `article` (long, tests fullpage stitching), `nested` (deep padding — the boundary-distance case). Every mutable element carries `data-gt="<id>"`.

**Figma surrogate** — `synthesize_figma_data(dom_structure, screenshot, dpr)` makes **the unmutated page the design**, emitting a dict shaped exactly like `extract_from_url` output with baseline `getBoundingClientRect` values as bounds. Stated trade-off: this exercises the whole pipeline with exact ground truth but does *not* test the Figma-specific coordinate math. Cover that separately with a `test_registration.py` case asserting against the real cached `backend/cache/figma/*.json`.

**Mutation catalog** — declarative `(id, category, css_patch, expected_types, expected_min_severity)`:

| Category | Mutations | Expected type |
|---|---|---|
| color | ΔE≈3 / ≈8 / ≈25, `background-color`, `border-color` | `COLOR` |
| typography | `font-size` ±1/±4, `font-weight` 400→700, `letter-spacing`, `line-height` | `TYPOGRAPHY` |
| spacing | `padding` +8, `margin-top` +12, `gap` +16 | `SPACING` |
| dimension | `width` +10%, `height` +24, `border-radius` 4→16 | `DIMENSION` |
| content | text replace, `display:none`, DOM insert | `MISSING_ELEMENT` / `EXTRA_ELEMENT` |
| layout | `flex-direction` flip, `justify-content`, `order` swap | `LAYOUT` |
| **null** | no-op, `opacity:0.999`, whitespace reflow | **none** — false-positive probes |

Sub-threshold mutations (`font-size ±1`, ΔE≈3) are *soft* — they count toward neither recall nor precision, but reporting them CRITICAL is flagged. The null category is the most important one: recall is easy to buy with a lower threshold; the FP rate is what the product lives on.

**Ground truth** — the in-page injector records the target rect before, applies the patch, forces reflow, records the rect after *and the rects of all following siblings that moved >2px*. GT box set = `before ∪ after ∪ moved-siblings`, scaled by dpr. That third step matters: `padding +8px` on a flex child reflows everything below it, and reporting the reflowed neighbours is **correct**, not a false positive. Without the shifted set the harness would punish correct behavior.

**Scoring** — recall (GT boxes hit at IoU≥0.30), precision, `fp_per_page` (from null runs only), type accuracy, `localization_p50/p95` (center distance normalized by GT diagonal), `severity_inversions`, `registration_confidence`, `wall_ms`. IoU 0.30 not 0.5 because a color change on a text run legitimately produces a tighter box than the element rect; localization error is reported separately and is the more sensitive metric. Initial targets in `baselines/targets.json`: recall ≥0.80, precision ≥0.70, fp/page ≤1.0, `localization_p95` ≤0.75, `severity_inversions` = 0. Record v1's scores first (expect poor localization), then ratchet.

**Running** — CLI `python -m tests.harness.run --pages all --engine v2`, fixtures served over `http.server` on 127.0.0.1 (not `file://`, which changes `window.location` and some CSS resolution). pytest wrapper marked `harness`+`playwright`, deselected by default. In-container:

```
docker exec pixel-perfect-backend sh -c "cd /app && PYTHONPATH=/app python -m pytest tests/ -q -m harness"
```

Chromium is already in the image. Capture each page's baseline once and reuse; target under 6 minutes.

**Recovering `f906fc5`'s tests** — all six fail on this branch and four reference symbols that do not exist here.

| Test | Action |
|---|---|
| `conftest.py` | Restore as-is |
| `test_region_analyzer.py` | Restore, adapt to `DiffRegion` — highest-value recovery |
| `test_alignment.py` | Rewrite as `test_registration.py` (intent carries, API does not) |
| `test_image_diff_engine.py` | Rewrite against `build_mask` — it asserts a `calculate_similarity` signature and return keys that do not exist |
| `test_structural_matching.py` | **Split** — keep the `_match_text_blocks` case verbatim; park the other 3 (they encode a scoring/preflight design never merged) |
| `test_element_matcher.py`, `test_semantic_components.py` | **Park** in `tests/parked/` with a README — Hungarian assignment and the semantic-component builder are out of scope |

Do not "fix" the parked tests by adding the symbols they want; that smuggles the abandoned refactor back in.

## Phase 8 — Rollout

1. **Flag** `COMPARISON_ENGINE_V2` (config + `system_config_service`) plus per-request `options.engine`. Default `v1`.
2. **Shadow mode** — `COMPARISON_ENGINE_SHADOW=true` runs both engines in the background thread, writing `outputs/<job>/report.v2.json` and `registration.json` without touching the user-visible report or `history_db`. Zero user risk, real traffic.
3. **A/B on `6ac7e859`** via `scripts/replay_job.py --engine v1|v2` then `--diff`. Acceptance for the marker bug specifically: assert **programmatically** that each drawn box's interior has non-background pixel variance above a floor and its center lies within the projected DOM box. A box in empty whitespace is detectable without a human.
4. **Ratchet to v2** only when harness targets pass, the Novara digest diff is explained diff-by-diff, and the icon-gate change is reviewed.
5. Keep v1 paths for two releases, then delete. Do not leave the flag in permanently.

## Verification

- Units in-container: `docker exec pixel-perfect-backend sh -c "cd /app && PYTHONPATH=/app python -m pytest tests/ -q"` — geometry round-trips and space-mismatch raises; registration against synthetic anchor sets (exact similarity; 30% gross outliers → scale within 0.5%; anisotropic input → collapse fires; 3 anchors → `DEGRADED`; prior-vs-estimate conflict → prior wins) and against the real cached Novara Figma JSON (`source == "export_scale"`, `scale == 2.0`).
- Harness: `-m harness` — recall/precision/localization vs `targets.json`.
- Novara replay digest diff v1 vs v2, plus the programmatic marker-placement assertion over `outputs/6ac7e859/issues/*_website_marked.png`.
- End-to-end through the app: run a real comparison with `engine=v2` and confirm crops land on the reported element, the provenance chips render, and the low-confidence banner appears when forced (temporarily raise `REGISTRATION_MIN_CONFIDENCE`).

## Risks

| Risk | Mitigation |
|---|---|
| **Diff counts move on real jobs.** The icon gate has been comparing wrong pixels, so its current output is arbitrary; "fixing" it is not neutral. The ΔE∧SSIM conjunction also changes which regions fire. | Shadow mode first; digest diff reviewed line by line, not counted. |
| **Fewer crops, not more.** Removing the `strict=False` fallback means untrustworthy diffs now show "Not available" where they previously showed a wrong image. Intended, but it will read as a regression. | Ship the provenance chips in the same release. Track the `unavailable` rate — above ~15% means registration is too strict, not that the UI is wrong. |
| **Two-page-load divergence** (`web_analyzer.py:2318` vs `:2339`) will make registration correctly report low confidence, and we will blame registration. | The residual stats distinguish the cases: *uniform* residual = bad transform; *scattered* residuals with good scale = the pages genuinely differ. Log a follow-up to extract DOM from the screenshot's page instance — out of scope here. |
| **Anchor starvation** on icon-only or image-heavy frames (<6 text anchors → `DEGRADED`, no evidence at all). | The analytic prior stands alone at confidence 0.7 when both mappings are `export_scale`/`capture_dpr`. Anchors are verification, not the sole basis. |
| **Full-page height clamping** — isotropic scale + translation cannot absorb a vertical clamp. | Detect `img_h/(page_height*dpr) < 0.98` → warn `fullpage_truncated`, clamp evidence to the covered region. |
| **Memory on tall pages** — ~1.4 GB float32 at 2880×12000. | Banded mask computation in the initial implementation, not deferred. |
| **Harness overfits** to clean synthetic fixtures. | The harness gates *regressions*; the Novara replay gates *quality*. Both required, neither substitutes. |
| **Greedy region↔difference linking** can let one large region absorb several diffs. | Caps (1 region/diff, 3 diffs/region); unlinked high-severity regions become their own `VISUAL` diffs rather than being dropped. |

## Shipping order

Phases 1–3 are independently shippable and deliver the visible fix — correct marker placement — before any of the region engine exists. Everything from Phase 4 on is additive.

`0` baseline → `1` geometry → `2` registration → `3` wire in + delete the bad transforms (**replay digest review here**) → `6.1` schema/config → `4` mask/regions/evidence → `5` pipeline + pinning → `7` harness → `6.2` frontend → `8` shadow, A/B, flip.
