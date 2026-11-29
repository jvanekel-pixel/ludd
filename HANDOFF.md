# Session Handoff (Overwrite Every Session — <=25 Lines)

- **Updated:** 2026-11-28 (phase audit, second check, Opus 5.5)
- **Current Phase:** Phase 8 (specialty and in-the-hoop) **audited: PASS** at `6ca4164` (first check at `881eb85`, base `fad4f26`). Built on `claude/phase-08-specialty-8ca14a`, not pushed. `phase` is now 9. The audit details and repro scripts are in the planner's session notes (outside git).
- **Active Routing:** balanced (Opus auditor; the build was a Sonnet lead with Sonnet workers on Tracks A, B and C)
- **Checks Run:** first check `check.py --all` PASS at `881eb85` (engine 3880 passed, 2 skipped; UI 804; types, kb, build; Rust 2 passed; with the owner's designs 3925 passed, 1 skipped). Second check plain `check.py` PASS at `6ca4164`: engine 3884 passed, 2 skipped; UI 804; types; kb. No snapshot changed.
- **Done-when:** all six hold, checked by reading the tests and trying to break them. Lace limits: the slowest render found was 17.9 s and the slowest refusal 8.8 s, inside the 60 s wait. Lace thread stayed within 0.24 mm of a line or edge on 120 random shapes. Position files: small designs aren't split, and every format is read back.
- **Stop fix and golden test:** the PES bug is real and the fix holds in PES, PEC, JEF, DST, EXP and U01. No sample or owner design sews differently. The golden test's relaxed branch applies only to the new Patch.jef.
- **Audit findings, fixed in `6ca4164` and confirmed:**
  - Puff "too much thread": stacked and crossing puff satins warn again (320 / 64 mm²). L and T joints stay quiet up to 2 mm of overlap; an A's apex, a V and an X warn where the legs really overlap.
  - "Very short stitches" skips only a puff's or patch edge's short step between two long stitches; runs of tiny stitches count again.
  - The knowledge base now cites F-1803, not F-1810.
  - The stitch-out log has an open-edge row.
  - The PR wording was fixed by the hub.
- **Known limit (planner):** one puff satin that crosses itself gets no "too much thread" card. It is in BACKLOG; not yet in the knowledge base. VP3 losing stops (older) is in BACKLOG too.
- **Older bug, not blocking:** the True satin lettering crash (`ObjectPanel.tsx:425`, since Phase 3). Its fix, 860b309 on `claude/interesting-euclid-8be998`, is unmerged.
- **Unproven until Phase 15:** lace, puff, the patch edge, applique sets and open edges, position offsets and the corner moves, stickers, center-out, and the one stitch between a stop and a color change.
- **Blocked On Human:** publishing Phase 8 (owner's yes). Older: P6-A1 and P4-A1 patent checks; tag v1.0.1; AI tracing download check; photo stitch (Phase 9).
- **Next Action:** publish Phase 8 on the owner's yes, then Phase 9.
