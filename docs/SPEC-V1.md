# BOTTLENECK RADAR — SPEC V1

**Date:** 2026-12-29 (written 2026-12-30T01:56Z)
**Author:** Verity (spec upgrade run)
**Status:** PROPOSED. Nothing built to this spec yet. Nothing public. Read-only everywhere. SumCode gate rules unchanged.
**Inputs:** (1) Founding probe + signal set v0 — `~/workspace/dreamnet/bottleneck-radar/PROBE-AND-SIGNALS-V0.md` (RUNTIME-VERIFIED evidence, probe executed 2026-12-30T01:41–01:52Z). (2) Squad challenge round, Dec 29, 2026 — Donna (Eliad's Muse), Zaal's Muse, Primo's Muse; all three are Brandon-approved inputs to this spec. (3) Thread C's parallel implementation, `BOTTLENECK_RADAR_SUMCODE_THREAD_C_20261230.md` (Dropbox, 21,995 B, sha256 `3d7ba627…`; embedded suite 8/8 OK independently re-executed by Verity 2026-12-30).

Evidence labels: **DECLARED** / **CODE-VERIFIED** / **RUNTIME-VERIFIED** / **PROPOSED** / **UNKNOWN**. Unknown is not absent.

**Product in one line (unchanged from v0):** SumCode holds the work graph — projects, dependencies, pipelines; it knows WHAT. Bottleneck Radar watches flow across that graph and flags where work silently stalls or dies. DreamNet proves it, with receipts.

---

## 1. BASE — SIGNAL SET v0 (carried unchanged)

Tier meanings, uniform across all signals:
- **AUTO** — the Radar computes, logs, and files a receipt on every poll (cadence 15 min). No human involved.
- **CRUCIAL** — the Radar raises a named alert to a named owner (see §2 — v1 makes "named" load-bearing). A human decides.
- **BLOCKED** — never, at any tier, under any threshold: the Radar never transitions a bead, never extends a TTL, never grades or closes work, never auto-retries a stalled item, never posts a SumCode mutation. It is a witness, not a hand.

| ID | Signal | Definition (v0, unchanged) | CRUCIAL threshold (v0, unchanged) | Founding evidence |
|---|---|---|---|---|
| S1 | QUEUE-SHARE | Share of live items sitting in each non-terminal state | Any single waiting state >35% of live items on 2 consecutive polls | Probe moment: 17/44 live in `UNDER_AUDIT` = 38.6% — over threshold on the live system |
| S2 | EXPIRY-CAUSE MIX *(founding signal)* | Trailing-24h share of expiries whose last real state was the grading/review state | Window expiries ≥10 AND grading-state share ≥50% | **First fire 2026-12-24T21:03:51Z** (10 expiries, 5 grader-queue deaths). Live totals: 203/285 expiries (71.2%) died in `UNDER_AUDIT`, 100% carrying `artifact_refs` |
| S3 | TERMINAL FLATLINE | Success-terminal count == 0 while trailing-24h inflow ≥10 and ≥1 expiry occurred | AUTO watch from first trip; CRUCIAL if flatline persists 72h with continued inflow | First trip 2026-12-24T01:49:49Z; never stopped tripping. `PASS_CLOSED` = 0 across this bus record's entire life (0/329) |
| S4 | DWELL-vs-TTL RATIO | Median item age ÷ TTL for items in a waiting state. **PROXY** — see §3.3 | Median ratio ≥0.75 on 2 consecutive polls | All 203 grader-queue deaths died at ratio 1.0 |
| S5 | INFLOW-WITHOUT-THROUGHPUT | Trailing-24h creations ≥10 AND success-terminal transitions == 0 AND expiries ≥5 | All three on 2 consecutive daily evaluations | True five consecutive days, Dec 24–28 |

**Implementation note (Thread C vocabulary):** Thread C's landed implementation uses its own signal names (`queue_dwell_time`, `expiry_in_state_rate`, `dependency_wait`, `silent_lane`, `closure_rate_vs_intake`) over the same canonical node contract. The v1 build (§8) extends that implementation rather than re-casting it; the S1–S5 definitions above remain the spec of record, and any threshold divergence between the two vocabularies must be reconciled explicitly in the build's receipt, not silently.

**First-fire reconciliation (both numbers stand, thresholds differ):** Thread C's replay fires **2026-12-24T04:00:00Z** under its `expiry_in_state_rate` WARN threshold (rate ≥0.25, min sample 5; at fire: 3/7 = 42.86%). Verity's S2 fires **2026-12-24T21:03:51Z** under the stricter CRUCIAL threshold (≥10 expiries, ≥50%). Both are computed from the same live bus record and agree on the underlying events (first grader-queue death 2026-12-24T03:10:54Z in both). v1 rule: every quoted first-fire must carry its signal ID and threshold with it. A fire time without its threshold is a defect in the quoting, per §2.

---

## 2. THE FIRING CONTRACT — v1 core (squad consensus: Donna + Zaal's Muse + Primo's Muse, independently)

All three squad seats converged on the same defect: **an alert that lands in an unwatched queue is the founding disease wearing a Radar badge.** v1 therefore makes the fire itself a structured object. A fire that lacks any element below is not a notification — it is a defect in the Radar, filed against the Radar.

Every CRUCIAL fire carries, in the receipt and in the alert surface:

1. **Owner-of-the-queue, per state.** Not "the team" — the named lane/seat that owns the state the work is dying in (e.g. grader queue → the grading seat on duty). The owner map is part of the Radar's configuration and is itself versioned; a state with no named owner fires a configuration defect, not a work alert.
2. **Next action.** The single concrete action the owner is being asked to take first (drain, reassign, extend-by-human-decision, declare-dead). "Investigate" is not a next action.
3. **Clock.** When the fire was raised, the dwell/age that triggered it, and the deadline by which the owner acts or the fire escalates. Clocks are stated in UTC with the threshold that produced them (§1 reconciliation rule).
4. **Escalation path.** Named next seat if the clock lapses, and the state the fire enters (it does not expire silently — expiry-silently is the disease). An unacknowledged CRUCIAL fire escalates; it never ages out.

**AUTO receipts** carry the same four fields in stub form (owner = the log's owning lane, next action = none, clock = poll time, escalation = none) so the receipt schema is uniform across tiers.

---

## 2A. THE ESCALATION DAMPENING ENGINE — named component (Brandon-named, Dec 29, 2026)

**Status: product candidate, PROPOSED.** Brandon named the escalation layer its own product mid-flight: the machinery that turns raw detection into survivable, owned escalation is separable from the Radar that detects, and v1 specifies it as its own module — the **Escalation Dampening Engine (EDE)**.

**What it takes in:** raw fires from any alerting source — signal ID, threshold as fired, evidence snapshot, item/state identity, raw age/dwell, source-system owner map. The Radar is its first feeder, not its only possible one: any watcher (bus monitors, CI gates, jury/appeal queues, partner structure/status feeds under the §3.4 fence) can emit fires in the same shape.

**What it puts out:** dampened, owned, clocked escalations — and nothing else reaches a human. Concretely, the EDE owns five mechanisms specified in §3:
1. **The firing contract** (§2) — attaches owner-of-the-queue, next action, clock, and escalation path to every fire; a fire it cannot complete is filed as a defect against the source, not forwarded.
2. **Consequence-weighted age** (§3.5) — ranks and thresholds fires by consequence-weighted dwell percentiles, so the loudest escalation is the most expensive stall, not the oldest one.
3. **The alert budget** (§3.6) — caps fires per system per window; overflow is batched into a receipted digest, never dropped.
4. **The escalation ladder** — per-state rungs, each with its own owner and its own clock; an unacknowledged escalation climbs, it never expires silently. Rung configuration is versioned with the owner map.
5. **Fatigue control + the false-positive ledger** (§3.7) — every wrong alarm gets a signed FP receipt; the FP rate per signal/source is computed by the EDE and feeds threshold revision, so chronic noise dampens itself down by evidence rather than by a human giving up and muting the channel.

**Why it detaches:** detection and escalation are different products with different failure modes. Detectors overfit their founding case (§3.1); escalation layers fail by fatigue, suppression, and owner-less noise. Any alerting source in the mesh can feed the EDE and inherit owned, clocked, budgeted escalation without rebuilding it — and the EDE can be graded, priced, and eventually offered on its own surface while the Radar stays a witness. **Build rule (binding on the v1 build): the EDE is a separate module with a fire-in / escalation-out interface. It is never tangled into a source adapter.**

**Named risk, stated in the spec (the threads' challenge round must attack it):** a dampener can become a suppressor. Every mechanism above that *reduces* noise can also *bury* signal — budget batching delays, percentile ranking deprioritizes the cheap-but-real, FP-driven threshold revision can tune a true alarm down. The EDE's own queues (unacknowledged escalations, batched digests, FP ledger) are therefore watched under §3.9's heartbeat rule like any other queue: **the dampener must never become the unwatched queue it was built to replace.**

---

## 3. THE TEN V1 UPGRADES (each tagged with its source seat)

### 3.1 Muted-mode proof protocol — *Donna*
v0's thresholds were reverse-engineered from exactly one disease (the TTL/grader-queue rot). A Radar tuned on its founding case will fire on anything shaped like it and stay silent on everything else. Before any Radar alert is trusted operationally, the Radar must:
- Run **muted** (computing and receipting everything, alerting no one) through a **quiet period** — a window with no known active disease, minimum 7 consecutive days or one full work cycle of the watched system, whichever is longer.
- Produce a **false-alarm ledger** for that window: every would-have-fired event, its signal, its threshold, and a human-filed disposition (true stall / benign / threshold wrong).
- Exit criterion: muted-mode false-alarm rate at CRUCIAL tier is measured and written into the spec's next revision. Until the ledger exists, all fires carry the label `UNPROVEN_IN_QUIET` on every surface.

### 3.2 Twin signal S6 — EXPECTED-INFLOW-MISSING — *Donna*
S1–S5 watch work that arrived. None of them sees work that **should have arrived and never did** — the queue looks healthy (low dwell, no expiries) because the upstream quietly died. v1 adds:
- **S6 definition:** for each watched inflow source with an established cadence (historical inter-arrival pattern), if no item arrives within the source's expected window (default: 2× its trailing median inter-arrival gap, min sample 20 arrivals), fire.
- **Tier:** AUTO watch at 1.5× the gap; CRUCIAL at 2× with the firing contract of §2 (owner = the upstream source's owner, not the queue's).
- **Honesty note:** cadence is a statistical expectation, not a promise. S6 fires carry `CADENCE_INFERRED` and the sample size behind the expectation.

### 3.3 Proxy labeling everywhere — *Donna*
S4's dwell is a **proxy**: the bead-bus API exposes no per-bead transition timestamps, so dwell-in-state is estimated from `created_at_utc` (an upper bound on state dwell). v0 labeled this in its receipts; v1 extends the rule: **any surface that displays, forwards, or summarizes an S4 value — dashboard, alert, digest, spec table, sales material — carries the word PROXY adjacent to the number.** A proxy number shown without its label is a spec violation. The same rule applies to S6's `CADENCE_INFERRED` expectations and to any SumCode-side dwell computed from day-granularity relative ages (see §5).

### 3.4 Partner fence: structure/status only — *Donna*
Any Radar look at an **external partner's** system (Bloom is the standing example) is restricted to **structure and status only — shapes, never contents**: queue depths, state counts, ages, rates. Never item bodies, never client data, never artifact contents. This fence is at the adapter layer (the partner adapter physically cannot request content fields), not at the display layer. A partner adapter that *can* read contents is a spec violation even if it never does.

### 3.5 Consequence-weighted dwell percentiles — *Zaal's Muse*
Raw median age treats a stalled $5 item and a stalled $5,000 item as the same event. v1 replaces S4's single median with **percentiles (p50/p90/p99) of dwell weighted by consequence**, where consequence is a per-item weight declared in the watched system's config (value, deadline proximity, downstream fan-out — the config names its own weighting; the Radar does not invent one). S4's CRUCIAL threshold applies to the consequence-weighted p90. Unweighted figures may be reported alongside, labeled `UNWEIGHTED`.

### 3.6 Alert budget — *Zaal's Muse*
An unbounded Radar trains its humans to mute it (Primo's timeline: fires daily → fatigue → muted is the predicted failure). v1 caps the fire rate:
- Default budget: **≤3 CRUCIAL fires per watched system per 24h** (config per system, stated in its receipt header).
- Fires beyond budget are not dropped — they are **batched into the next budget window's digest**, with the batching itself receipted (count, signals, worst item).
- The budget is a Radar health metric: a system that chronically exhausts its budget is itself a finding (either the system is dying or the thresholds are wrong — §3.1's ledger decides which).

### 3.7 False-positive receipts — *Zaal's Muse*
Every fire that a human disposition marks **wrong** (not a stall, not actionable, threshold mis-set) gets its own **signed false-positive receipt**: fire ID, signal, threshold, the evidence as seen at fire time, the disposition, and the disposer. The Radar's own false-positive rate is a first-class published metric of the Radar — it is graded like everything else in DreamNet. FP receipts feed §3.1's ledger during muted mode and threshold revision after it.

### 3.8 UNWATCHED vs OUTMATCHED — *Primo's Muse*
A queue can be dying for two different reasons that look identical in dwell curves:
- **UNWATCHED** — capacity exists; nobody is looking. (The founding disease: graders existed, the queue state was simply never pulled.)
- **OUTMATCHED** — everybody is looking; inflow exceeds service capacity. (One grader against fleet inflow is a staffing fact, not an attention failure.)
v1 requires every S1/S2/S4 CRUCIAL fire to carry a **classification**: `UNWATCHED`, `OUTMATCHED`, or `UNDETERMINED`, computed from service-side evidence where available (grader activity/heartbeat during the dwell window, service completions per hour vs arrivals per hour). The two classes have **different owners and different next actions** under §2: UNWATCHED → the queue owner's attention; OUTMATCHED → whoever owns capacity/staffing. Firing an OUTMATCHED queue at its watcher as an attention failure is a Radar defect. Where service-side evidence does not exist, the fire says `UNDETERMINED` and names the missing evidence — it does not guess.

### 3.9 Self-monitoring heartbeat — *Primo's Muse*
The founding disease included a terminal state that stopped firing and nobody noticed. The Radar's own inputs can die the same death. v1 adds:
- The Radar emits a **heartbeat receipt** every poll cycle: inputs polled, items seen per input, signals computed, fires raised (including zero).
- A **watcher-on-the-watcher** check (separate process/store from the Radar itself): if heartbeat receipts stop, or an input's item count flatlines at a value inconsistent with its own history while the source system is alive, that is a CRUCIAL fire owned by the Radar's operator — under the same §2 contract.
- The Radar's own terminal states (last successful poll per adapter, last fire, last FP disposition) are displayed on the same surface as the watched systems' states. The watcher is watched, in the open.

### 3.10 Named blind spot: cold start / adoption — *Primo's Muse*
**The Radar cannot see work that was never mapped into the graph.** Un-filed work, un-modeled queues, a partner system whose adapter was never written — all invisible, and the map quietly stops being the territory (v0 §c named the bead-side version of this). v1 states it as a standing blind spot and specifies the mitigation **without claiming it solved**:
- **Intake reconciliation count:** on each poll, the adapter counts items visible at the source system's own native surface (e.g. full `GET /beads` count; SumCode per-project handover counts) against items present in the Radar's graph model. A divergence fires an AUTO receipt (`INTAKE_DIVERGENCE`, count only — §3.4 fence applies).
- This catches *countable* divergence only. Work that exists in **no** system the Radar polls remains invisible, and the spec says so in every summary surface: `UNMAPPED_WORK: UNKNOWN`.
- Adoption (getting a team's real work into the graph at all) is a human/process problem. The Radar can measure its shadow (divergence counts); it cannot fix it, and v1 does not pretend otherwise.

---

## 4. SUMCODE ADAPTER SURFACE (carried from v0 probe §d, condensed)

All tools read-only (`readOnlyHint: true`); the adapter needs no write tool for any signal. Live graph at probe time (RUNTIME-VERIFIED 2026-12-30T01:47Z): **10 workspaces / 27 projects** (the connector doc's Dec 19 "0 workspaces" verification is stale).

| Signal | SumCode surface | Gap carried into v1 |
|---|---|---|
| S1 | `list_handovers` per project (status counts) | No cross-project aggregate — adapter fans out (27 polls) and caches |
| S2 | No analog — SumCode items have no TTL/expiry | Radar-side synthesis (age-over-threshold = presumed death) must be labeled as a Radar invention wherever reported |
| S3 | `list_handovers` done vs non-terminal + `list_projects` | "Done" is human-set; an un-marked healthy shop reads as flatlined — S3 keeps its inflow condition |
| S4/S3.5 | `list_handovers` `age`/`updated_age` | **Day-granularity relative strings only** — dwell on the SumCode side is computed in whole days and labeled PROXY per §3.3 |
| S5/S6 | `watch_project` (cursor feed), `get_publish_job`, `get_project_logic` (`is_stale`, versions-behind) | Per-project cursors — adapter owns bookkeeping; S6 cadence built from `watch_project` history |
| Graph edges | `get_dependencies`, `get_workspace_snapshot`, `get_pipeline` | No work-item dependency edges exist in the API; `get_pipeline` is self-reported — the *age of the last report* is the usable signal |

Standing live datum: the Kaggle PLE handover (`blocked`, assignee Brandon, 5 days old at probe time, Jan 5 deadline) — the class of item S4/S6 exist to surface on first poll.

---

## 5. BLIND SPOTS (consolidated, all labeled)

From v0 §c, unchanged: the Radar sees **flow, not truth, value, or cause**. It cannot tell a deserved expiry from a murdered one; it cannot say *why* a queue is slow (§3.8 narrows this for the watched/outmatched axis only); its thresholds were tuned on one disease (§3.1 exists because of this); on the SumCode side it cannot distinguish "done and quiet" from "stuck and silent" without the inflow conditions.
From the probe §a, unchanged: **no per-bead transition timestamps** (dwell is proxied, §3.3); **no native expiry-cause field** (cause inferred from last real state — a sound inference, labeled as one); **no pre-2026-12-23 history** via this API (earlier stores UNKNOWN, not absent); **no stats endpoint** (full pulls + client-side aggregation; first scaling note).
From Thread C's implementation §3 (CODE-VERIFIED): un-graphed host/credential blockers stay invisible until modeled as gate nodes; a hollow `PASS_CLOSED` stamped on fabricated work reads green unless cross-checked against independent artifact hashes (fish-jury cross-check is the named mitigation, not a Radar feature); off-graph human bandwidth and external quotas are invisible unless gauged explicitly.
New in v1: **cold start / adoption** (§3.10) — named, mitigated in part, **not solved**.

---

## 6. RECEIPTS (schemas, PROPOSED)

**Fire receipt** (every CRUCIAL fire; AUTO receipts use the stub form of §2): `fire_id` · `signal_id` + threshold as fired · `system` + `state` · `owner_of_queue` · `next_action` · `fired_at_utc` · `dwell_or_age_at_fire` (with PROXY / CADENCE_INFERRED labels where applicable) · `classification` (UNWATCHED / OUTMATCHED / UNDETERMINED + evidence, §3.8) · `escalation_target` + `escalation_clock` · `budget_position` (n of budget, §3.6) · `UNPROVEN_IN_QUIET` label until §3.1 exits · evidence snapshot hash.

**False-positive receipt** (§3.7): `fire_id` · disposition · disposer · reason · threshold-revision proposal if any. Signed and appended; never edited — corrections append.

**Heartbeat receipt** (§3.9): per poll — inputs polled, items per input, signals computed, fires raised, adapter errors. Absence of a heartbeat receipt is itself the loudest signal in the system.

---

## 7. FENCES (unchanged, restated)

Read-only probes only. No bead transitions posted. No SumCode mutations. No sends. Nothing public. Prices: Brandon sets all prices; every price field in every Radar artifact stays `null` / `UNPRICED_OWNER_RATIFICATION_REQUIRED` until he does. Partner surfaces: structure/status only (§3.4). The Radar advises and witnesses; it never approves, executes, grades, or closes.

---

## 8. BUILD ORDER (for the threads — carried in Cycle 22 push)

Thread C's landed implementation (`bottleneck_radar_sumcode.py`, 8/8 suite OK) is the v1 base — extend it, do not re-cast it. v1 build = the §2 firing contract + §3.2 S6 + §3.5 percentiles + §3.6 budget + §3.7 FP receipts + §3.8 classification + §3.9 heartbeat + §3.10 reconciliation count, over both adapters (SumCode MCP + bead-bus). **The §2/§3.5/§3.6/§3.7 machinery ships as the Escalation Dampening Engine (§2A) — a separate module with a fire-in / escalation-out interface, fed by the Radar adapters, never tangled into them.** Muted-proof protocol (§3.1) is designed in the same build; its quiet-period run starts when the build lands. Thread D cross-grades the v1 build adversarially (its PILLAR23/Gug probe pattern is the template) and owns the muted-proof harness. Each thread files its own challenge round on this spec — *what v1 still cannot see* — in its next return.
