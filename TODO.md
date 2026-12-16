# TODO — staff_calc future development

Project: TUI staffing calculator (Erlang B/C/A/X, Engset, Poisson, NENA layer,
shift/FTE scheduling, recommended picker).

Three current development themes:

1. **Game-centric queueing models** — evaluate queueing models suited to
   game-style workloads (bursty / session-based arrivals, concurrent-player
   matching, lobby queues, retry storms) alongside the existing call-center
   models.
2. **Adaptive / forecast-responsive models** — models that can adapt as volume
   forecasts change (forecast roll-forward, sensitivity bands, online
   re-staffing triggers) instead of computing a static snapshot.
3. **AI screening / non-emergency call deflection** — adapt staffing models for
   centres using an AI screening step on inbound non-emergency calls, and
   forecast how that intervention changes required human staffing.

---

## 1. Game-centric queueing models (new evaluation)

Goal: add and benchmark queueing models that reflect game / interactive
service workloads, then compare their staffing recommendations against the
existing Erlang models on the same scenario inputs.

- [ ] Survey game-centric queueing literature / models (e.g., M/M/c with
      batch arrivals, M/M/c/K with retrials, session-based loss models,
      matching/lobby queue models, priority preemption for party-based
      matchmaking).
- [ ] Prototype 1–2 candidate models in `src/staff_calc/models.py` as
      standalone functions returning `ModelResult` (same shape as existing
      models so they plug into `run_all_models_extended`).
- [ ] Add game-relevant input parameters to the TUI (or an optional "game
      mode" panel): e.g., batch size distribution, session arrival rate,
      abandon-after-match timeout, retry storm multiplier, priority classes
      (party vs. solo).
- [ ] Benchmark: run game models + Erlang models over `scenarios.csv` plus
      new synthetic game scenarios; record agent counts and delta vs. Erlang C.
- [ ] Write unit tests under `tests/` for each new game model (blocking,
      stability edge cases, shrinkage passthrough).
- [ ] Document each game model in `README.md` ("Models implemented" table +
      parameter reference) with use case and limitations.
- [ ] Decide (in a follow-up task) which game models graduate to the default
      model set vs. remain opt-in.

## 2. Adaptive / forecast-responsive staffing models

Goal: move from "compute staffing for one static snapshot" to models that
adapt when the volume forecast changes (re-forecast, intraday updates,
seasonal bands).

- [ ] Design the adaptation interface: a forecast object (series of
      `calls_per_hour` over time buckets) plus a re-staffing trigger policy
      (e.g., re-calculate when forecast deviates > X% from plan).
- [ ] Prototype a rolling-horizon staffing function: given a forecast series
      and current staffing, output per-bucket recommended agents plus change
      deltas (add/remove positions vs. current roster).
- [ ] Add forecast-sensitivity output: for a base scenario, show how
      recommended agents shift across a volume band (e.g., ±10%, ±25%, ±50%)
      so planners see staffing risk as forecast uncertainty changes.
- [ ] Add an "adaptive staffing" mode to the TUI: load a forecast CSV
      (time bucket → volume), pick an adaptation policy, view per-bucket
      recommendations + total FTE impact.
- [ ] Unit tests: rolling-horizon staffing, sensitivity band calculation,
      trigger-policy edge cases (zero volume, stability constraints).
- [ ] Document in README: how adaptive mode works, what inputs it needs, how
      it differs from single-snapshot models.

## 3. AI screening / non-emergency call deflection

Goal: model the staffing impact of an AI screening step that handles (or
deflects) inbound non-emergency calls before they reach a human agent, and
forecast how that intervention reduces required human staffing over time.

Key idea: non-emergency calls (e.g. NENA "Routine" class, or any
non-life-safety volume) are triaged by AI. A share are fully contained by the
AI (no human needed), a share are escalated to a human (often with context /
shorter handle time), and a share may bounce back for re-screening. The
effective arrival rate and handle time seen by human agents change, so every
Erlang-style model needs an "AI-adjusted" variant.

- [ ] Define AI screening input parameters: AI containment / deflection rate
      (fraction of non-emergency calls fully resolved by AI), AI handle time
      per screened call, human escalation rate (fraction passed to a human),
      escalated-call AHT (often shorter because AI gathered context),
      re-screen / bounce-back rate, and which call classes are in scope
      (non-emergency only by default).
- [ ] Prototype an "AI-adjusted arrival rate" helper: given raw non-emergency
      volume, compute effective human-facing arrival rate =
      volume × escalation_rate × (1 + bounce_back_rate), plus AI-side load
      = volume × (containment + escalation) for capacity planning of the AI
      step itself.
- [ ] Prototype AI-adapted variants of core models (Erlang C, Erlang A,
      Poisson service level, max-utilization) that accept the adjusted arrival
      rate and handle time and return `ModelResult` so they plug into
      `run_all_models_extended` alongside the plain models.
- [ ] Add a forecasting layer: given a baseline non-emergency forecast series
      and a planned AI rollout (containment rate ramp over time buckets),
      output per-bucket human staffing before vs. after AI, plus delta
      (agents saved) and cumulative FTE impact.
- [ ] Add AI screening inputs to the TUI (optional panel / "AI mode" toggle):
      containment rate, AI handle time, escalation rate, escalated AHT,
      bounce-back rate, in-scope call classes. Show side-by-side staffing
      with/without AI.
- [ ] Benchmark: run AI-adapted vs. plain models over `scenarios.csv` plus
      synthetic non-emergency-heavy scenarios; record agents saved and
      service-level impact.
- [ ] Write unit tests under `tests/` for the AI adjustment helper and each
      AI-adapted model (zero-containment edge case = plain model, full
      containment = zero human load, stability constraints).
- [ ] Document the AI screening model(s) in `README.md`: parameters, use case,
      assumptions (e.g., AI handle time is independent of human AHT), and
      limitations.

## 4. Carried-over roadmap items (from README)

These were already tracked in the README roadmap and remain outstanding:

- [ ] Text-to-9-1-1 handling (asynchronous, longer handle times) — separate
      call class with its own AHT / service-level target in the NENA layer.
- [ ] Additional shift patterns from specific centers (extend
      `SHIFT_PATTERNS` in `models.py`).

## 5. Code quality / testing / CI

- [ ] Keep test coverage high as new models are added (`uv run pytest`).
- [ ] Add a scenario-based snapshot test: recommended agents per model for
      each row of `scenarios.csv`, so regressions in model math are caught.
- [ ] Review `run_all_models` (6-model subset) vs.
      `run_all_models_extended` (12-model subset) — consolidate or document
      why both exist; make sure new game/adaptive/AI models are wired into the
      extended set at minimum.
- [ ] Consider type-checking (mypy/pyright) given heavy use of `Dict[str,
      float]` and `list[ModelResult]`.

## 6. Documentation

- [ ] `TODO.md` — this file; review and re-prioritize at the start of each
      dev cycle.
- [ ] Update `README.md` "Roadmap (in progress)" as items ship.
- [ ] Add a "Model selection guide" section to README: when to use Erlang C
      vs. Erlang A vs. Poisson vs. a game-centric model vs. max-utilization vs.
      an AI-adjusted model.

---

## How to use this file

- Check off items as they are completed (convert `- [ ]` to `- [x]`).
- Add new items under the relevant theme as they come up.
- Re-prioritize at sprint planning: game-centric evaluation, adaptive
  forecasting, and AI screening/deflection are the three active themes;
  everything else is carried over or maintenance.
