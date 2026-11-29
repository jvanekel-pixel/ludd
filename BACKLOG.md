# BACKLOG

Parked ideas, tech debt and nice-to-haves. Do not build these without the owner pulling them into `PLAN.md`. The full feature backlog with value/effort is in docs/PLAN.md ("Prioritized backlog").

## Tech debt and cleanup
- [x] AGENTS.md (old CLAUDE.md) layout line still lists networkx, which is unused, and says onnxruntime is optional without noting it is bundled except on Intel Macs (QA-RESPONSE item 12) (done 2026-11-14)
- [x] `schemas/` only has `machine.schema.json`: AGENTS.md now says so (item 11, 2026-11-14)
- [ ] Write the project, fabric and thread-chart JSON Schemas (and generate types from them) if they are wanted
- [ ] Offset limit message is in mm when units are inches
- [x] UI mixes UK labels (Centre, Millimetres) with US text; pick one (item 15) (done: US spelling)
- [x] Add a jsdom-style test environment so panels and the canvas can be tested (item 19) (done: `*.dom.test.tsx` files run in jsdom)
- [x] Pin GitHub Actions by commit SHA and add Dependabot (item 13) (done)
- [ ] Vite build warns about chunks over 500 kB; consider code-splitting
- [x] Delete the old git-ignored root `LUDD-User-Manual.pdf` (version 1.0); `docs/LUDD-User-Manual.pdf` is current (item 20) (done)
- [ ] Clean the root of brand source PDFs/PNGs, research notes and the CSV (all git-ignored) into one folder
- [ ] `check.py --all` prints RESULT: PASS when Rust is SKIP (no frozen engine): make a skip under `--all` say so in the RESULT line, or fail (Phase 3 audit, finding 1)
- [ ] `check.py` doesn't say when `fixtures/` is missing (a worktree runs ~44 fewer engine tests and still passes): print it on the engine line (Phase 3 audit, finding 2)
- [ ] `fills/spiral.py` `_middle`: the shapely < 2.1 fallback can't run (pyproject needs >= 2.2); drop it (Phase 3 audit, finding 4)
- [ ] Working tree shows LF to CRLF warnings; decide on `.gitattributes` line-ending policy
- [x] AI key storage: create `ai-key.bin` atomically with `0o600` (done 2026-11-24)
- [ ] AI key storage: use the OS keychain on macOS/Linux instead of base64 (new dependency; owner decision)
- [x] Multi-select Zoom to Selection (`apps/desktop/src/actions.ts`): update `zoomSelected()` (`S`) to use `selectionGeometry(selectionIds()).box` when multiple items are selected
- [x] Dev Vite engine bridge (`apps/desktop/vite-engine-bridge.ts`): ignore/clean up JSON-RPC notifications (no `id`) instead of leaking `pending` entries and cap request body size

## From QA pass 2 (docs/QA-REPORT-2.md, 2026-11-24)
- [x] Owner decisions 1-10 in docs/QA-REPORT-2.md: decided 2026-11-24 (all as recommended, 9 = a); being implemented (PLAN.md Phase 2)
- [ ] Stipple at small loop sizes on hoop-sized shapes is slow (6.5 s); wave's stitch-count estimate is low (S8)
- [ ] test_helpdocs: check each documented key against the command it describes, bare keys too (D9)
- [ ] knowledgeBase.test.ts: compare the whole command table, so removed or renamed commands fail (D10)
- [ ] Guide snapping as a pure function with tests (D12)

## Nice-to-haves from the QA decision list
- [ ] Progress bar and Cancel for whole-picture auto-digitize (item 3)
- [x] Pin AI tracing model download to a fixed version with checksums (item 2) (done: revision + SHA-256)
- [ ] "Which side" option for motif lines (item 7)
- [ ] Basting box margin control (item 10)
- [ ] Multi-line lettering and a thin-stroke font warning (item 14)
- [x] Design browser Refresh button (item 17, done)
- [ ] Keep design-browser thumbnails on disk between sessions (item 17, decided: later)
- [x] Show LUDD's fixed instructions in the AI send preview (item 18) (done)
- [ ] Second Recover slot so autosave can stay on while the Recover banner is unanswered (item 1)
- [x] Should pinned shapes also block arrow-key, R and Alt+H/V moves? (item 16) (decided yes, done)

## Decided to keep as is (QA decisions, 2026-11-14)
- Autosave stays off while the Recover banner is unanswered (item 1); wide satins keep warning only, no new default (item 4); pen-tool curve overshoot left alone (item 5); the 400,000-stitch fill limit stays (item 6).
- [ ] Memory guard for crafted .vp3/.hus files: read files in a separate memory-limited process (item 8; documented as L-024)
- JEF hoop and stop codes wait for a Janome stitch-out (item 9, queued in stitchout-log.md).

## From Phase 3 (2026-11-24)
- [x] Spiral showed lines across hearts, ovals and ring shapes: its pieces are now joined along the edge that cut them apart (done 2026-11-24, owner approved)
- [x] Spiral piled its joining thread along the edge (up to 27 threads in one spot on the ready-made Heart): it now sews each time the piece nearest along the same edge, so at most 4 or 5 share a spot, with 10 to 51% fewer stitches on the ready-made shapes but the Circle (done 2026-11-24, owner approved; L-026)
- [ ] The green start dot can be dragged on Stipple, Cross-stitch and Spiral fills but changes nothing (only Contour uses it): honor it, or don't offer the drag
- [ ] Cross-stitch fills show the purple direction dots although the angle doesn't change them (as before Phase 3)
- [ ] The side panel's "Check before stitching" title runs into its "Density map" box (seen at 1280 × 800; older than Phase 3)
- [ ] Rare engine quirks found stress-testing Spiral (all older): a travel stitch can reach 2.75 mm and run 0.31 mm outside a shape; ties between the parts of a self-crossing outline can be under 0.3 mm; one too-tiny piece makes a whole open-pattern fill refuse; with an Edge underlay, moving a symmetric open-pattern fill can start its edge run on another side

## From docs/PLAN.md backlog (not yet started)
Planned on 2026-11-24: every item in this section, and the nice-to-haves above that name a phase there, now sits in a phase (3 to 14) with a spec in `docs/phases/`. `docs/phases/README.md` has the index. The list stays for history; tick an item when its phase ships it.
- [ ] Thread inventory and shopping list
- [ ] SVG, DXF and PDF import
- [ ] Guided first-design tutorial; contextual hints and F1 help per tool
- [ ] Push compensation along stitch direction (patent check first)
- [ ] Stitch time and thread usage estimate
- [ ] Monogram templates and ornaments
- [ ] Multi-color blending, embossing/carving, 3D foam, patch edge (v2)
- [ ] Python plugin/scripting API; translations (v2)
- [ ] Browser/PWA build via Pyodide (Later)

## From Phase 4 (2026-11-25)
- [ ] The browser preview's engine uses your real LUDD data folder (`vite-engine-bridge.ts` starts it without `THREADLINE_DATA_DIR`): a preview can autosave over the recovery copy and add private copies. Give the dev bridge its own data folder unless asked otherwise
- [ ] "Don't sew what's hidden": the kept margin is still over the density limit; leaving the lower fill's edge run out round a cut would help (needs the fill generator to know which holes are cuts; PHASE-04 Build notes)
- [ ] L-002 with "Don't sew what's hidden" on: the fill router prefers a straight move across sewn rows to a covered way round
- [ ] Rebuild adds jumps and a few very short stitches in shapes with holes or notches (Wreath at 150%: 35 jumps instead of 15)
- [ ] The Repair window and the panel's Repair list preview once per repair on every design change (about 1 s each at 50,000 stitches)
- [ ] If P4-A1 is built, give `remove_hidden` its own project feature flag
- [ ] Planner: reword Phase 4 done-when 2 to "no cell over the limit past the keep margin" (what is built and tested); add an L- entry for the margin band over the limit, which today is only in F-1207 (Phase 4 audit, finding 1)
- [ ] `test_lower_fill_stops_under_the_cover` allows keep + 0.4 mm; the fill reaches keep + 0.16 to 0.20 mm: tighten to + 0.25 so a regression shows (Phase 4 audit, finding 3)

## From Phase 5 (2026-11-25)
- [ ] `RepairDialog.dom.test.tsx` "shows before and after ... after a 300 ms pause" uses real time: on a busy computer two clicks and a 100 ms wait can pass 300 ms and fail it (seen once in Phase 5's merge). Use fake timers
- [ ] Stitch fonts from letter files: the file-name guesser could also read uppercase/lowercase/caps/capital words, trailing uc/lc, U/L prefixes, doubled letters ("aa"), "capa", words such as exclamation_point, question_mark, full_stop, amp, plus, equals, star, dollar, percent, parentheses, "num1", size suffixes that differ per file, order numbers in front and "(1)"/"copy"; letters sold in several formats show as used twice; and one stray design in the folder stops the shared prefix from being removed (these are expected patterns; no bought font was available)
- [ ] Stitch fonts from letter files: a dotted j sits too low (the g j p q y rule puts its dot at small-letter height); treat j by its stem, not its box
- [ ] Stitch fonts: the preview in the dialog repeats the engine's baseline rules in TypeScript; have the engine return each letter's drop instead
- [ ] Stitched letters resized with the corner handles only stretch (LUDD says so): fold a handle resize into the letter height so they're rebuilt
- [ ] True satin: many large letters fall back (Arial at 60 mm: 27 of 62), mostly columns whose sides cross near the 7 mm limit; split wide strokes or relax the fold test
- [ ] True satin on letters whose strokes are all over 7 mm (Arial at 150 mm) sews as Satin-look fills, as designed (edges within 0.05 mm of Satin look's), but with no note: say so
- [ ] Shadow plus outline adds 2 to 3 s to the first drawing of a two-word text (mostly choosing the shadow fills' angles)
- [ ] Order & colors has no "Back to ..." for a single letter's own color (the letter panel can undo it)
- [ ] Color sets don't include single letters' own colors (L-035)
- [ ] True satin shows a start and end dot on every column (74 on "Happy Birthday"): consider showing them only for the letter under the mouse, or only on fills

## From the Phase 5 audit (2026-11-25)
- [ ] A stitched font typed under 6 mm says "underlay is left out so they stay thin", but its stitches aren't changed (the knowledge base says so; the app's note doesn't). Give stitched fonts their own wording, such as "Letters 5 mm tall are hard to stitch clearly. 6 mm or more is safer."
- [ ] The thin-stroke warning measures strokes at the letter height typed in; the resize handles and a single letter's own size don't count (the under-6 mm rule now does)
- [ ] An envelope's squeeze or swell isn't counted in the under-6 mm rule (the knowledge base says so): a pinched 7 mm text's middle letters can sew under 6 mm with underlay. The manual's "goes by the height each letter sews at" could add "(an envelope isn't counted)"
- [ ] True satin's pass or fall-back checks (`lettering/satin.py`: a letter's 97% cover, a join's cover, a column outside the letter) compare GEOS areas with their limits exactly; a letter right at a limit could fall back on one computer and not another. Low risk; a small margin or rounding before the compare would settle it
- [ ] Older than Phase 5: the text layout cache and the overlap areas cache key on the font path saved in the project; when that font is missing and a stand-in is used, installing the real font elsewhere doesn't redraw until the text is edited or LUDD restarts. Key on the font actually used

## From the Phase 5 pull request checks (2026-11-26)
- [ ] The older snapshot suites (`digitize`, `layout`, `fills_spiral`, `repair_*`) still use the plain digests, which depend on the last digit of a sine wherever a stitch lies exactly on a rounding step (Phase 5's `bulge` case failed on both Macs that way). If one fails on one kind of computer only, move it to `snapshot_util.digest_pattern_steady` and re-record
- [ ] The same last digit can move an exported stitch by one 0.1 mm step from one computer to another: harmless in thread, but rounding stitch coordinates to a millionth of a mm before the export rounds them would make the files the same everywhere

## From Phase 6 (2026-11-26)
- [ ] Gradient offers a Cross-hatch underlay button but never sews one (older than Phase 6; Blend, which doesn't either, no longer offers it): hide it for Gradient too (`noCrossHatch` in `fillPatterns.ts`) and update the panel test that lists Gradient's buttons
- [ ] The green start dot can be dragged on Ripple fills but changes nothing, like Stipple, Cross-stitch and Spiral (above)
- [ ] The line's Style row clips its Motif button at the panel's width (it shows "Mot" and the panel scrolls sideways): let the row wrap
- [ ] A ripple's middle can't be set in the app (the engine takes `ripple_center`): add a draggable middle dot
- [ ] A new third blend color can start as the first color again (navy, white, navy): start it unlike both
- [ ] Turning fills show thin lines of thread across finished rows (L-002), from moves between row groups and from long straight steps inside a group (rows are joined by their distance along the guide, so on the outside of a bend a step reaches 25.6 mm; spec P6-C2 step 6 asks for `travel()` there). Thread over rows sewn before and not covered after, more than 0.5 mm from the edge: 129 of 160 random shapes show over 1 mm, 60 rectangles 1,555 mm in all (also in the build the first audit saw); the re-audit measured unbroken lines up to about 9 cm across a shape, about 21 mm per shape at the median. A fix was tried and stopped (PHASE-06 section 12): the checked routing cut that to 186 mm, but 25 of the 60 stayed over 1 mm, 3 of them got a loose stitch 10 to 26 mm long, it ran about 3 times slower and edge travel tripled. It needs an order over the whole shape (sweep across the rows, or sew crease-wedged groups before their neighbours) and moves along edges only where needed. Joining rows only when their ends are within a stitch (8 lines, no snapshot changes) removes the long steps but alone barely changes what shows; do it as part of the same fix

## From Phase 7 (2026-11-27)
- [ ] A plain fill that starts at a corner isn't the same on every computer: a lone 10 mm square differs under last-digit noise because its cross-hatch underlay has two mirror-image starts (`tatami` in `digitize/stitches.py` doesn't round that choice; older than Phase 7, found by the branching and line-style work). Rounding it may change how some saved fills sew on some computers, so it needs its own decision
- [ ] Branch: a "Lock every shape" switch for a whole branch, if the Phase 15 stitch-out shows a join without locks pulls loose (the spec's risk table asked to note it here)
- [ ] A curve point right before a straight stretch can't be turned round exactly (the point format holds one kind per point), so Optimize jumps and branches don't turn such lines, and dragging the end dot says why: a second note on a point could carry it
- [ ] Branch: lines that cross or meet in a T aren't joined without a cut. Sewing crossing lines as one path means going back over lines already sewn, a feature of its own (Ink/Stitch's auto-route may be adapted, with credit; the planning session schedules it)
- [ ] Branch: satins meeting at an L corner (a jump of about 2 mm), a satin lying across the edges of fills, and a line along a fill's edge that ends off it still jump or cut. Two tries in the Phase 7 audit pass broke their limits (leaving a member nearest the next line's ends: 285 hand snips against 281; short joins over the branch's own stitching: 271 snips but 19.8 mm of thread showing against 6.6). Not tried: letting a join run along the path of a later open line, which then sews over it
- [ ] Branch cover: a tatami at 0.7 mm spacing or a ripple at 0.6 mm counts as cover for a hidden join, though about a third of such a join shows between its rows (the older 0.7 mm rule in `joins._cover`)
- [ ] Blackwork: route joins along lattice lines and edges (a search over the lattice graph) so shapes with holes need fewer jumps (up to 3 on a donut, 14 on a square with four holes). Build it with Phase 8's lace, which walks the same graph in `double_run_paths`, so one router serves both. (Phase 8 built it for lace as `lattice.route_search`; Blackwork doesn't use it yet)
- [ ] `_finite` takes `True` and `"3"` as numbers. Older settings use it, so refusing them needs a check that no saved file relies on it
- [ ] Standard lock stitches come out 0.248 mm long on the short steps of redwork (older behavior)
- [ ] Artwork helper: the 2 GB limit is a check every 50 ms, not a hard cap (one 3.5 GB allocation got through before it stopped): a Windows job object with a memory limit and kill-on-close, `RLIMIT_AS` on Linux, the footprint figure on macOS
- [ ] Artwork: on a wide stroke, or fill outlines that cross, the crowded-outline rule is reached only after about 80 s (the crossing test runs on every pair up to `MAX_NEAR_PAIRS` 20M; the second audit suggests 2 to 5M, to be tried on real artwork first). It can be stopped, so the time limit ends it in plain words. (A fill's rings and a DXF's closed outlines are first counted without that test, about 2 s at the limit)
- [ ] Artwork: filling a shape with thousands of crossings and a lot of detail spends minutes in its per-face loop (35 ms a face at 20,000 crossings and 740,000 points), so the time limit ends it: count windings with an index instead of scanning every edge for each face (`geometry._noded`)
- [ ] Lock stitches: the panel doesn't say which ends of a fill got the Standard lock instead of the triangle (about one end in five): a hint under the Lock stitches row
- [ ] Artwork: read DXFs in the helper, where the read can be stopped, so the counts on a DXF's records and line pairs can be generous again (today a drawing of more than about 19,000 CAD lines is refused so that no read can run long)
- [ ] Planner item: run the whole artwork import in the helper (`artimport/child.py`), so every step can be stopped whatever a file holds
- [ ] Test: `test_qa_c3_nothing_to_join_costs_nothing` (older than Phase 7) compares two renders' wall-clock times with 0.2 s of room and failed once on a busy computer (each render takes about 8 ms): count the work done instead
- [ ] At the default panel width the motif picker and the Motif button make the side panel scroll sideways (older than Phase 7)
- [ ] Closing the import window doesn't stop its preview: the engine works on until it finishes or reaches a limit (a new import stops it). A cancel from the app would end it at once
- [ ] Optimize jumps chooses piece by piece, looking ahead only to the next shape; when that next piece keeps its start, a choice can lengthen the total (the app applies a result only when the whole design gets shorter)
- [ ] In the browser preview, Ctrl+N with unsaved work does nothing (the "save first?" question uses the desktop app's dialog; older than Phase 7)
- [ ] Artwork import makes an empty design through `addTraced` with no shapes when none is open: give `actions.ts` an `ensureDoc` and use it
- [ ] The Repeat window styles its backdrop inline; move it to `styles.css`
- [ ] Artwork, DXF: lines, arcs and open polylines that meet end to end come in one shape each, so a CAD outline drawn as LINEs and ARCs is never filled by Fill closed shapes, and a curve exported as many short LINEs comes in as tiny pieces (left out). Join same-layer, same-color pieces whose ends meet within 0.01 mm, and close them into an outline when they come round (Phase 7 third check; the knowledge base states the limit and what helps: L-046, T-037)

## From Phase 8 (2026-11-28)
- [ ] Hoop positions, if the Phase 15 stitch-out shows the PE550D ignores the needle-up moves that frame each position file (the parts sew about 15 mm toward the middle): look at Brother's own multi-section PES
- [ ] Test: "shows before and after from the preview after a 300 ms pause" (`RepairDialog.dom.test.tsx`, older than Phase 8) waits real time and failed once while the computer was busy: use fake timers
- [ ] Optimize jumps doesn't move a center-out text's first sewn letter (it moves letter part 0's start), so it does nothing there
- [ ] A position file whose first stitch sits exactly at its field's center reads back clipped in pyembroidery's JEF and DST readers, LUDD's included (the file itself is right)
- [ ] The positions list in Save for machine and the Basting box's Margin field have no styles of their own
- [ ] A machine profile file with a mistake is left out without a word (older than Phase 8; Phase 8's position checks have plain messages nobody sees): say which file and why
- [ ] A satin ribbon drawn exactly 1 mm wide says it was widened (a rounding hair under 1 mm; older than Phase 8, fixed for puff only)
- [ ] Blackwork gives the almost-touch check, hidden travel and Sort colors its stitches, not its outline as lace now does: about 1.5 s in each for a 95 mm square in 3 mm cells
- [ ] Tests that wait real time can fail while the computer is busy: the RepairDialog one above, and `leftovers.qa.test.ts` "tells the basting box and knockdown apart" (5 s timeout, once during Phase 8)
- [ ] **Crash:** selecting a satin from True satin lettering broken into shapes (Ctrl+Alt+X) blanks the whole app: those satins keep `underlay: "auto"`, and the panel calls `.join` on it (`ObjectPanel.tsx`, the Underlay fold; there since Phase 3, with lettering from Phase 5 or earlier). A preset saved from such a satin carries it too. Seen in the browser preview during Phase 8; LUDD offers to recover the work
- [ ] P8-B6 FCM cut file for ScanNCut: not built, the owner's decision 1 (2026-11-27) was to skip it; Brother's CanvasWorkspace imports LUDD's SVG cut file (L-051)
- [ ] Known limit (planner, 2026-11-28; Phase 8 audit, second check PASS at 6ca4164): ONE puff satin whose path crosses itself (a loop) gets no "too much thread" card where it crosses; the same path as two satins warns (about 48 mm² for a 6 mm loop). Telling a satin's own crossing from its own caps needs a rewrite of the density check. Until then, say it in the knowledge base (F-2202 / L-052): "draw a looped puff shape as two satins"
- [ ] Puff "too much thread" card: where puff columns overlap (an A's apex, a V, an X) the warning is right, but its advice ("remove overlapping layers, lower the density, turn off underlay on the top object") doesn't fit puff. Say "let one column end against the other's side, clear of it" instead (Phase 8 audit, second check)
- [ ] VP3 files lose every stop (pyembroidery's VP3 writer; older than Phase 8): an applique, applique set, patch base or Stop here saved as VP3 doesn't pause. Say so where VP3 is chosen, or write the stop as a color change to the same thread
