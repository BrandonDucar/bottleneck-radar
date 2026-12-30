# BOTTLENECK RADAR — FOUNDING PROBE + SIGNAL SET v0

**Date:** 2026-12-29 (probe executed 2026-12-30T01:41–01:52Z)
**Author:** Verity subagent (founding evidence run)
**Status:** PROPOSED spec on RUNTIME-VERIFIED evidence. Nothing built yet. Nothing public.
**Product in one line (Brandon, Dec 29, 2026):** SumCode holds the work graph — projects, dependencies, pipelines; it knows WHAT. Bottleneck Radar watches flow across that graph and flags where work silently stalls or dies. DreamNet proves it, with receipts.

Evidence labels used throughout: **DECLARED** (stated by a source) / **CODE-VERIFIED** (read in a file) / **RUNTIME-VERIFIED** (returned by a live system during this probe) / **PROPOSED** (this spec) / **UNKNOWN** (not determinable from available evidence — unknown is not absent).

---

## (a) THE FIRST FIRE

**Signal (S2, defined in §b):** in any trailing-24h window containing ≥10 bead expiries, if ≥50% of the expired beads died in the grader queue (last real state = `UNDER_AUDIT`), the Radar fires CRUCIAL.

### Answer

> **FIRST FIRE: 2026-12-24T21:03:51Z (Dec 24, 4:03 PM ET)** — trailing-24h window at that moment: exactly 10 expiries, 5 of them grader-queue deaths = 50.0%, threshold met.
> This is **provable, not bracketed**: it is computed event-by-event from per-bead `expires_at_utc` + last-real-state in the live bus record pulled during this probe (RUNTIME-VERIFIED).

### Evidence chain

| Fact | Value | Source |
|---|---|---|
| Bus record begins (first bead created) | 2026-12-23T20:36:37Z | Live `GET /beads`, brandon-1 bead-bus v1.7.1, pulled 2026-12-30T01:41Z (RUNTIME-VERIFIED) |
| First expiry of any kind | 2026-12-23T23:49:16Z, died in `OPEN` | Same pull |
| **First grader-queue death** | **2026-12-24T03:10:54Z** | Same pull |
| **S2 first fire** | **2026-12-24T21:03:51Z** (10 expiries in trailing 24h, 5 from `UNDER_AUDIT`) | Computed from same pull |
| Cumulative UA-death share crosses 50% | 2026-12-26 (~18:15Z event time; 58 of 116) | Computed from same pull |
| Founding-case snapshot (site ledger) | 264 expired, 184 (69.7%) died in grader queue; bus latency 13–24 ms | `~/workspace/dreamnet/thread-push-20261229/VERITY_THREADS_PUSH_CYCLE20_20261229.md` lines 31–32, Dec 29, 2026 (CODE-VERIFIED); cumulative counters in the live pull cross 264 expired during Dec 29, consistent with a Dec 29 snapshot |
| Live pull totals (probe moment) | 329 beads; 285 expired; **203 died in `UNDER_AUDIT` (71.2% of expiries)**; **all 203 carry `artifact_refs`** (work was done on every one); `PASS_CLOSED` beads in record: **0** | Live pull (RUNTIME-VERIFIED) |
| Human detection | Not until manual pulls on Dec 28–29 (bus parity measured by hand Dec 28; the 264/184 ledger pulled for the Dec 29 site/Cycle 20 work) — no watcher existed | `~/memory/topics/dec2026-status-detail-dec26-28.md` (bus parity Dec 28, CODE-VERIFIED via grep); Cycle 20 brief (DECLARED) |

**What the fire would have bought:** ~4 days. The Radar at v0 thresholds fires Christmas Eve afternoon; the humans found the disease on Dec 28–29, and only because someone kept pulling the numbers by hand. Between first fire and human detection, a further ~175 beads expired, the large majority in the grader queue.

**Companion data points from the same pull:**
- Expiries by day (total / from `UNDER_AUDIT`): Dec 23: 2/0 · Dec 24: 44/10 · Dec 25: 35/21 · Dec 26: 51/43 · Dec 27: 42/42 · Dec 28: 76/64 · Dec 29: 15/5 · Dec 30 (partial): 20/18.
- 185 of the 203 grader-queue deaths carried the standard 24h TTL (`ttl_sec` 86400); 18 carried 1h. The queue did not need to be slow in absolute terms — it only needed to be slower than one day, every day, forever.
- Deaths by owner lane: thread-c 52, thread-d 47, thread-b 41, thread-a 38, verity 21, mesh-hands 4. The disease was not one lane's failure; it was the shared queue's.

### What is missing (stated exactly)

1. **No per-bead transition timestamps exist in the bus API.** A bead record carries `created_at_utc`, `expires_at_utc`, `ttl_sec`, and its last real `state` — no history array, no state-entry times. So the *expiry timeline* above is exact, but **dwell time inside `UNDER_AUDIT` cannot be separated from total bead age** via the API. Dwell must be proxied (see S4) or sourced from carrier-side receipt files.
2. **No pre-Dec-23 history is exposed by this API.** The record starts 2026-12-23T20:36Z. The claim "PASS_CLOSED sat at 0 for weeks" is therefore: **RUNTIME-VERIFIED as 0 for the entire 6.3-day life of this bus record** (0 of 329 beads ever reached it, while 329 flowed in) and **UNKNOWN for earlier incarnations** — earlier stores are not reachable through this endpoint, and unknown is not absent. (For the record: an earlier bus incarnation did reach `PASS_CLOSED` — 3 beads on Nov 17, 2026, per `~/memory/2026-11-17.md` — so the flatline is a property of *this* bus's life, not a never-ever. That makes it worse, not better: a terminal state that used to fire stopped firing, and nothing noticed.)
3. **No native expiry-cause field.** `mast_failure_tag` is `none` on 278 of 285 expired beads. "Died in the grader queue" is *inferred* from last-real-state + `expired` flag — a sound inference (the state machine's only path to expiry from `UNDER_AUDIT` is TTL lapse in that state), but it is an inference, and the Radar must label it as one.
4. **No state-count or stats endpoint.** `/stats`, `/states`, `/summary`, `/beads/count` all return NOT_FOUND. Counts require a full `GET /beads` pull (441 KB at 329 beads) and client-side aggregation. Fine at this scale; it is the adapter's first scaling note.

---

## (b) SIGNAL SET v0 — AUTO / CRUCIAL / BLOCKED

Tier meanings, uniform across all signals:
- **AUTO** — the Radar computes, logs, and files a receipt for this on every poll (poll cadence: 15 min), no human involved.
- **CRUCIAL** — the Radar raises a named alert to a human/agent owner; a human decides what happens next.
- **BLOCKED** — the Radar never does this, at any tier, under any threshold: it never transitions a bead, never extends a TTL, never grades or closes work itself, never auto-retries a stalled item. It is a witness, not a hand.

### S1 — QUEUE-SHARE (where is the live work piled up?)
- **Definition:** for each non-terminal state, share of all live (non-expired, non-closed) items currently sitting in it.
- **Threshold:** any single *waiting* state holds >35% of live items on 2 consecutive polls → CRUCIAL. AUTO: compute + log every poll regardless.
- **Here:** at probe time, live beads = 44, of which `UNDER_AUDIT` = 17 → **38.6%** — over threshold *right now*, on the live system, post-diagnosis. Historically, 220 beads' last real state was `UNDER_AUDIT`, the largest pile in the record.

### S2 — EXPIRY-CAUSE MIX (are things dying, and where?) — *the founding signal*
- **Definition:** over a trailing-24h window, the share of expiries whose last real state was the grading/review state.
- **Threshold:** window expiries ≥10 AND grading-state share ≥50% → CRUCIAL immediately (a death pattern is not a watch item).
- **Here:** first fire **2026-12-24T21:03:51Z** (§a). By Dec 27 the daily mix was 42/42 — 100% of that day's deaths were grader-queue deaths. This signal, alone, catches the founding disease ~4 days before manual detection.

### S3 — TERMINAL FLATLINE (does anything ever finish?)
- **Definition:** success-terminal count (`PASS_CLOSED`) == 0 while work flows: trailing-24h inflow ≥10 and ≥1 expiry has occurred.
- **Threshold:** AUTO watch from first trip; escalates to CRUCIAL if the flatline persists 72h with continued inflow.
- **Here:** first trip **2026-12-24T01:49:49Z** (42 created in trailing 24h, 3 expiries, 0 completions). It has never *stopped* tripping: `PASS_CLOSED` is 0 across the bus's entire recorded life while 329 beads flowed in. Known weakness, stated plainly: at first trip, zero grader-queue deaths had yet occurred (first at 03:10Z) — S3 is an attention signal ("your success exit has never fired"), not a diagnosis. That is why it starts at AUTO and only escalates on persistence.

### S4 — DWELL-vs-TTL RATIO (is the queue eating the whole clock?)
- **Definition:** for items in a waiting state, median age ÷ TTL. v0 proxy: age from `created_at_utc` (the API exposes no state-entry timestamp — §a, missing item 1), labeled as an upper-bound proxy in every receipt.
- **Threshold:** median ratio ≥0.75 on 2 consecutive polls → CRUCIAL.
- **Here:** every one of the 203 grader-queue deaths died at ratio 1.0 — they consumed 100% of their TTL waiting. 185 of them held the standard 24h TTL: the queue's effective service time exceeded a full day, indefinitely, and no instrument was watching the ratio.

### S5 — INFLOW-WITHOUT-THROUGHPUT (filing works, finishing doesn't)
- **Definition:** trailing-24h creations ≥10 AND success-terminal transitions == 0 AND expiries ≥5.
- **Threshold:** all three conditions on 2 consecutive daily evaluations → CRUCIAL.
- **Here:** true on Dec 24, 25, 26, 27, 28 — five consecutive days. Dec 25 alone: 35 expiries, 0 completions, beads still being created. This is the asymmetry signal: a system can look busy (inflow healthy, bus latency 13–24 ms) while its completion path is dead.

---

## (c) THE BLIND SPOT

This signal set sees **flow, not truth, value, or cause** — and it is blind in four specific ways. It cannot tell a bead that *deserved* to expire (stale, superseded, filed twice) from one murdered by the queue; S2 would have fired identically on a healthy cleanup week with the same numbers. It cannot see work that was never filed as a bead or a handover at all — the un-instrumented work is invisible, so a team can route around the Radar simply by not filing, and the map quietly stops being the territory. It cannot say *why* a queue is slow: graders down, grading genuinely hard, and grading blocked on a human's body all produce the same dwell curve, so every CRUCIAL alert still needs a second, causal probe before anyone acts on it. And its thresholds were tuned on exactly one disease — on the SumCode side of the graph, 22 of 27 projects have not been touched since Dec 19–20 and most of them are *finished* artifacts, not stalls; a Radar that cannot distinguish "done and quiet" from "stuck and silent" will train its humans to ignore it, which is the one failure mode worse than having no radar at all.

---

## (d) SUMCODE ADAPTER SURFACE

Connector: `custom.sumcode` (hosted MCP, `https://mcp.sumcode.io/mcp`). Tool inventory taken live during this probe (`list-tools`, 137 tools returned; connector doc says 126 — count has grown). All mappings below are **read-only** tools (`readOnlyHint: true`); the adapter needs no write tool for any v0 signal.

**Live-graph correction to the connector doc:** the doc's Dec 19, 2026 verification ("`list_workspaces` returned count 0") is stale. A live read during this probe (RUNTIME-VERIFIED, 2026-12-30T01:47Z) returns **10 workspaces and 27 projects**. The adapter has a real graph to poll today.

| Signal | SumCode tool(s) | What it returns / how it maps | Gap |
|---|---|---|---|
| S1 queue-share | `list_handovers` (per project) | Handovers with `status` ∈ open/active/blocked/done (default view = non-terminal), `kind`, `assignee`, `actor`. Per-project status counts = the queue-share numerator/denominator. | **No cross-project aggregate.** Adapter must fan out (27 projects = 27 polls) and cache. No single "all queues" call exists. |
| S2 expiry-cause mix | — (no analog) | SumCode work items have **no TTL and no expiry**: nothing in SumCode silently dies the way beads do. | **GAP — the founding signal does not port directly.** Nearest synthesis: a handover in a non-terminal status whose age exceeds a per-workspace threshold is treated as a *presumed* death and counted in a mix. This is a Radar-side invention and must be labeled as such. |
| S3 terminal flatline | `list_handovers` (done vs non-terminal counts) + `list_projects` | `list_projects` returns every project with `updated_at` and `logic_synced_to_version`. Flatline analog: zero handovers reaching `done` while projects/handovers keep being created. Live datum: 22 of 27 projects untouched since Dec 19–20 — mostly finished work (see blind spot), which is exactly why S3 needs the inflow condition, not mere quiet. | Workable, but "done" is set by `complete_handover`/`update_handover` — a human/agent action. If nobody marks done, S3 reads a healthy shop as flatlined. |
| S4 dwell-vs-TTL | `list_handovers` (`age`, `updated_age` fields) | Ages are exposed only as **relative strings** ("2d ago", "5d ago") in the list surface — day granularity. | **GAP (precision):** no ISO `created_at`/`updated_at` on handovers in the list response; exact dwell is UNKNOWN from this surface. (Projects do carry full ISO `updated_at`.) v0 adapter computes dwell in whole days for handovers, exact timestamps for projects. |
| S5 inflow-without-throughput | `watch_project` + `get_publish_job` + `get_project_logic` | `watch_project`: changes since a cursor — new versions (who: human or claude), annotations, handovers created/updated — the natural poll feed for inflow vs completion events. `get_publish_job`: progress/outcome of publish jobs (a publish stall is a throughput stall). `get_project_logic`: returns versions-behind count and `is_stale` — a **native staleness flag** that feeds S1/S3 directly. | `watch_project` is per-project and cursor-based; the adapter owns cursor bookkeeping per project. Publish jobs only exist for site projects. |
| (context) dependency graph | `get_dependencies`, `get_workspace_snapshot` (tabs: `dependencies`, `pipeline`), `get_pipeline` | `get_dependencies` returns a *website's* code/service dependencies (libraries, back-end packages, outside services, plugins) — **not** work-item dependencies. `get_workspace_snapshot` can freeze a branch's `dependencies` and `pipeline` tabs; `get_pipeline` returns the pipeline **as each connected agent reported it** (who reported, when). | **GAP (structural):** no tool exposes dependency *edges between work items* (handover blocks handover, project blocks project). v0 treats projects as nodes and handovers as work items; cross-item blocking must be read out of handover body text/anchors or not at all. Also: `get_pipeline` is self-reported — the *age of the last report* is itself the usable signal, not the report's content. Snapshots are manual point-in-time freezes — audit-grade, not poll-grade. |

### A live SumCode-side datum the Radar would flag today

`list_handovers` on **Kaggle PLE — Submission Review** (RUNTIME-VERIFIED during this probe): one handover, `status: "blocked"`, `kind: "request"`, **assignee: Brandon**, age **5 days**, guarding a Jan 5, 2027 deadline. It is visible only if someone opens that project. Under an S4-style age rule (blocked + human assignee + age ≥48h) the Radar flags it on its first poll — the SumCode mirror of the bead disease: work parked in a queue of one, expiring on a clock nobody is watching.

---

## Probe method & fences honored

- Bead-bus: read-only `GET /healthz` and `GET /beads` only, via the tailnet tunnel proxy (`:3130`). No transitions POSTed; no bead created, moved, or extended.
- SumCode: `list-tools`, `list_workspaces`, `list_projects`, `list_handovers`, `get_handover` — all read-only. Nothing mutated, nothing published.
- No sends, no Dropbox upload, nothing public. This file is the only artifact produced.
