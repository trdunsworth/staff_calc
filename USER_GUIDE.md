# staff-calc User Guide

TUI-based staffing calculator for call-center / 9-1-1 PSAP staffing. Receives
call-center input and recommends staffing using as many different staffing
models as we can find — including all of the Erlang variations (B, C, A, X)
plus other leading models.

> This project is being developed with 9-1-1 / public-safety answering point
> (PSAP) staffing in mind, using NENA-STA-020.2 (9-1-1 Call Processing) as the
> guidepoint for answer-time standards.

---

## 1. Overview

`staff-calc` is a Textual-based terminal user interface (TUI) that lets you:

* Enter call-volume and service-level parameters and get an immediate
  staffing recommendation from **12 different models** at once.
* Compare scenarios side-by-side from a CSV file.
* Export a Markdown report you can share or print.
* Convert on-duty agent counts into 24/7 FTE requirements using shift patterns.
* Build a 9-1-1 / NENA staffing plan with priority call classes (Emergency /
  Urgent / Routine).
* Pick a single consensus recommendation when models disagree.
* Run the project's test suite without leaving the TUI.

Everything is computed with plain Python (no external numerical stack) so the
math is transparent and easy to audit.

---

## 2. Installation & Setup

`staff-calc` is managed with [uv](https://github.com/astral-sh/uv).

```bash
# Clone the project
git clone <repo-url> staff-calc
cd staff-calc

# Sync the uv-managed environment (installs dependencies)
uv sync
```

### Activate the shell (optional)

`uv run` handles activation automatically, but you can activate manually if you prefer:

* PowerShell: `.venv\Scripts\activate.ps1`
* bash/zsh: `source .venv/Scripts/activate` (Git Bash) or
  `source .venv/bin/activate` (Linux/macOS)

### Verify the install

```bash
uv run staff-calc --help   # or just launch: uv run staff-calc
uv run pytest              # run the 49-unit test suite
```

---

## 3. Running the TUI

Launch the app:

```bash
uv run staff-calc
```

### The screen layout

| Region | Purpose |
|---|---|
| **Top bar** | App title ("StaffCalc") and subtitle |
| **Input Parameters** | Call volume, handle time, service level, shrinkage, shift pattern, NENA inputs, scenario CSV |
| **Actions** | Calculate, Export Markdown, Run Tests |
| **Results panel** | Staffing recommendations, model details, NENA plan, picker pick, or test output |
| **Footer** | Key bindings |

### Core workflow (single scenario)

1. Enter your inputs in the **Input Parameters** panel.
2. Press **Calculate** to run all models.
3. Review the results table (net agents, gross agents, key metric per model).
4. Press **Pick Recommendation** to get a consensus staffing level.
5. Press **Export Markdown** to write `staffing_recommendation.md`.

---

## 4. Input Parameters — Tutorial & Configuration

You enter the following parameters, then press **Calculate**.

| Parameter | Meaning | Typical default | 9-1-1 / NENA note |
|---|---|---|---|
| Calls per hour | Incoming call arrival rate | 120 | Use busy-hour volume, not daily average |
| Avg handle time (sec) | Average time an agent spends on a call | 300 | 9-1-1 calls vary widely (seconds to minutes) |
| Avg patience / abandon (sec) | How long a caller waits before hanging up | 120 | In 9-1-1, abandonments are critical failures |
| Target service level | Fraction of calls answered within target time | 0.80 | NENA-STA-020.2-2026: 90% within 15s, 95% within 20s |
| Target answer (sec) | Answer-time threshold for service level | 20 | NENA-STA-020.2-2026: 15 s / 20 s |
| Target blocking probability | Max probability a call finds all lines busy | 0.01 | Applies to loss/Trunk models (Erlang B) |
| Retry rate | Fraction of blocked/busy callers who redial | 0.30 | Applies to Erlang X |
| Retry probability | Probability a blocked caller retries (Erlang B w/ retries) | 0.50 | Applies to Erlang B (with retries) |
| Population | Finite caller population (Engset model) | 500 | Small PSAP service areas |
| Target utilization | Max offered load / agents | 0.85 | Efficiency cap; 9-1-1 often runs lower for surge capacity |
| Shrinkage | Non-productive time (breaks, training, QA, absenteeism) | 0.15 | 9-1-1 often 25–35% due to training/QA |
| Apply shrinkage | Checkbox to gross up all model outputs | true | |
| Hours per week per FTE | FTE denominator for conversion | 40 | |

### Quick-start tutorial

**Scenario:** A small PSAP receives 80 calls per hour during the busy hour,
average handle time is 240 seconds, and management wants 90% of calls answered
within 15 seconds, with 25% shrinkage (9-1-1 training/QA).

| Field | Value |
|---|---|
| Calls per hour | 80 |
| Avg handle time (sec) | 240 |
| Avg patience (sec) | 120 |
| Target service level | 0.90 |
| Target answer (sec) | 15 |
| Target blocking | 0.01 |
| Retry rate | 0.30 |
| Shrinkage | 0.25 |
| Apply shrinkage | ✔ |

Press **Calculate**. You'll see a recommendation from each model (for example,
Erlang C might recommend ~9 net agents while Erlang B recommends ~5 because
loss and delay systems answer different questions). Press **Pick Recommendation**
to get a consensus (p75 by default protects against under-staffing).

---

## 5. The Staffing Models

Twelve models are available (the extended set used by the picker and export).
Each returns **net agents** (pure math) which can be grossed up by shrinkage.

| Model | Use case | Best for |
|---|---|---|
| **Erlang B (loss)** | Loss system — no queue, blocked calls turned away | Trunk lines, IVR ports, circuits where busy = rejected |
| **Erlang B (with retries)** | Erlang B where blocked callers redial | Lines with redial behavior; accounts for retry load |
| **Erlang C (delay)** | Delay system — callers wait in queue | Classic call-center staffing; the default 9-1-1 call-taker model |
| **Erlang C (by ASA)** | Staff to meet a target Average Speed of Answer | When ASA is the governing metric rather than service level |
| **Erlang A (abandonment)** | Erlang C + callers abandon while waiting | High-abandon environments; patience-aware staffing |
| **Erlang X (retry)** | Erlang C + immediate retries / repeated attempts | Systems where blocked callers retry immediately |
| **Engset (finite source)** | Loss model for a small, finite caller population | Small branches / offices with a known caller base |
| **Max utilization staffing** | Pure efficiency rule — cap utilization at a target | Cost-driven staffing without a service-level constraint |
| **Poisson percentile** | Staff to cover a percentile of simultaneous demand | Simple capacity planning when you just need "enough lines" |
| **Poisson service level** | Lightweight Poisson-tail alternative to Erlang C | Fast approximations when Erlang C is overkill |
| **Square-root staffing** | Rule of thumb balancing efficiency & quality | Quick back-of-envelope staffing |
| **M/M/c queueing** | Queue metrics (wait, queue length) for a fixed agent count | Diagnosing an existing staffing level (not sizing) |

### How to read the results

* **Net agents** — the raw mathematical recommendation before shrinkage.
* **Gross agents** — net agents grossed up for shrinkage
  (`ceil(net / (1 − shrinkage))`). This is the number of positions you
  actually need to roster.
* **Key metric** — the model's governing outcome (service level, blocking
  probability, utilization, or percentile CDF).

### When to use which model (selection guide)

* **You need a single defensible number for 9-1-1 call-taking:** Use **Erlang C
  (delay)** or **Erlang C (by ASA)** to meet NENA answer-time standards. Apply
  a minimum staffing floor (e.g., 2 for officer safety/backup).
* **You have trunk lines with no queue:** Use **Erlang B (loss)**.
* **Callers abandon if they wait too long:** Use **Erlang A (abandonment)**.
* **Blocked callers redial:** Use **Erlang X (retry)** or **Erlang B (with retries)**.
* **You have a small, known population of callers:** Use **Engset**.
* **You want a fast, conservative rule of thumb:** Use **Square-root staffing**
  or **Poisson percentile**.
* **You want to check an existing staffing level:** Use **M/M/c queueing** to
  see wait times and queue length.

---

## 6. Recommended Staffing Picker

When models disagree, the picker produces a single consensus recommendation.

Choose a method in the TUI, then press **Pick Recommendation**:

| Method | Behavior | Best for |
|---|---|---|
| **Median** | Median agent count across all models | Robust to outliers (default balanced) |
| **Mean** | Average agent count | General-purpose consensus |
| **75th percentile (p75)** | 75th percentile across models | Conservative; protects against under-staffing |
| **Maximum** | Maximum across all models | Most conservative; satisfies every model |
| **Minimum** | Minimum across all models | Least conservative |

A **minimum staffing floor** can be applied (e.g., 2 for a 9-1-1 PSAP where
officer safety / backup coverage requires a floor regardless of the math).

The results panel shows each model's vote, the **consensus level** (% of models
within ±1 agent), and the **model spread** (min–max).

---

## 7. CSV Scenario Import & Comparison

Prepare a CSV with one row per scenario. Example `scenarios.csv` (included):

```csv
name,calls_per_hour,aht_seconds,avg_patience_seconds,target_service_level,target_answer_seconds,target_blocking,target_asa_seconds,target_utilization,retry_probability,population,shrinkage
Morning Peak,200,300,120,0.80,20,0.01,20,0.85,0.50,500,0.15
Evening Low,60,240,180,0.70,30,0.02,15,0.90,0.30,500,0.10
Weekend,150,360,100,0.85,15,0.005,10,0.80,0.60,300,0.20
```

`name` is required; all other columns fall back to defaults if missing or invalid.

### In the TUI

1. Enter the CSV path and press **Load CSV** (the count shows how many loaded).
2. Press **Compare scenarios** to see a side-by-side table of recommended
   agents per model across all scenarios, plus per-scenario detail metrics.

### Export

With scenarios loaded, press **Export Markdown** to write
`scenario_comparison.md` (comparison table + per-scenario details).

---

## 8. Export Markdown

Press **Export Markdown**:

* **With scenarios loaded** → writes `scenario_comparison.md`
  (comparison table + per-scenario details).
* **Without scenarios** → writes `staffing_recommendation.md` from the current
  single-scenario inputs.

Either file is viewer-friendly Markdown you can download or share.

---

## 9. Shift / FTE Scheduling (24/7 Coverage)

After calculating staffing, choose a shift pattern to convert on-duty
positions into full-time-equivalent (FTE) counts for round-the-clock coverage.

| Shift pattern | Shifts/week | FTE per person | Best for |
|---|---|---|---|
| 5×8 | 5 | 1.0 | Traditional M-F operations |
| 4×10 | 4 | 1.0 | Compressed workweek |
| 4×12 | 4 | 1.2 | 24/7 PSAP operations (most efficient) |
| Pitman 2-3-2 (12hr) | ~3.5 | ~1.05 | Rotating 12-hour coverage |
| Continental 8hr | 5 | 1.0 | Rotating 8-hour across shifts |

### The FTE math

1. **Slots/week** = 168 hours ÷ shift length (slots to fill for one always-on position)
2. **People/position** = ceil(slots ÷ shifts per week), grossed up for shrinkage
3. **FTE/person** = shift length × shifts per week ÷ 40
4. **Total FTEs** = agents × people/position × FTE/person

### Example

7 net max agents at 15% shrinkage → 9 gross positions. With 4×12:
- 14 slots/week ÷ 4 shifts = 4 people/position → ceil(4 ÷ 0.85) = 5 people/position
- 5 × 9 positions = 45 people × 1.2 FTE = **54.0 total FTEs**

---

## 10. 9-1-1 / NENA Staffing Layer

The NENA layer is purpose-built for public-safety answering points (PSAPs).
It uses NENA-STA-020.2-2026 as the guidepoint:

* **90% of all 9-1-1 calls answered within 15 seconds**
* **95% of all 9-1-1 calls answered within 20 seconds**

### Call classes

The layer staffs three priority classes independently, each with its own
volume, handle time, and service-level target:

| Class | Default target | Description | Dispatch share |
|---|---|---|---|
| Emergency | 90% in 15s | Life-safety (in-progress crime, fire, medical) | 100% |
| Urgent | 95% in 20s | Urgent, not immediately life-threatening | 50% |
| Routine | 80% in 60s | Non-emergency | 25% |

### How it works

1. Each call class is staffed with Erlang C (delay system) to meet its own
   service-level target.
2. A hard minimum staffing floor can be applied per class (officer safety /
   backup coverage).
3. Dispatcher positions are staffed separately from radio load
   (dispatched calls × radio seconds per call).
4. All positions are grossed up for shrinkage (9-1-1 training/QA is often
   25–35%) and converted to 24/7 FTEs via your chosen shift pattern.

### In the TUI

Enter the 9-1-1 inputs (Emergency/Urgent/Routine calls per hour and AHTs,
minimum agents, shrinkage), then press **Build NENA Plan**. The results panel
shows per-class call-taker and dispatcher positions, NENA compliance flags,
and total FTEs.

Press **Export Markdown** to write `staffing_recommendation.md` including the
NENA plan section.

---

## 11. Running Tests from the TUI

You can run the project's test suite without leaving the app:

1. Press the **Run Tests** button in the actions bar.
2. The results panel switches to show live pytest output.
3. When complete, the panel displays "Test Results — PASSED" (or FAILED) with
   the exit code and the tail of the test output.
4. The status bar at the bottom reports pass/fail.

This runs `uv run pytest` in a background thread so the UI stays responsive.

You can also run tests from the command line:

```bash
uv run pytest
```

Current test suite: 49 tests across `test_models.py`, `test_nena.py`, and
`test_picker.py`, all passing.

---

## 12. Worked Tutorials

### Tutorial A — Single-scenario staffing (call center)

**Goal:** Staff a call center receiving 120 calls/hour with 300-second AHT,
targeting 80% of calls answered within 20 seconds, 15% shrinkage.

1. Launch `uv run staff-calc`.
2. Set: Calls per hour = `120`, AHT = `300`, Patience = `120`, SL = `0.80`,
   Target answer = `20`, Shrinkage = `0.15`, Apply shrinkage = ✔.
3. Press **Calculate**.
4. Observe recommendations: Erlang C (delay) and Erlang A (abandonment) will
   likely be highest; Erlang B (loss) lowest (it has no queue).
5. Press **Pick Recommendation** (p75) for a conservative consensus.
6. Choose a shift pattern (e.g., 4×12) to see 24/7 FTEs.
7. Press **Export Markdown** to save `staffing_recommendation.md`.

### Tutorial B — 9-1-1 NENA plan

**Goal:** Build a NENA-compliant plan for a PSAP with 40 emergency, 25 urgent,
and 15 routine calls per hour.

1. Scroll to the **9-1-1 / NENA Plan** section.
2. Set Emergency calls/hr = `40`, Emergency AHT = `240`.
3. Set Urgent calls/hr = `25`, Urgent AHT = `180`.
4. Set Routine calls/hr = `15`, Routine AHT = `120`.
5. Set Min agents (total) = `2`, NENA shrinkage = `0.25`.
6. Press **Build NENA Plan**.
7. Review compliance flags: "90% within 15s: MET" and "95% within 20s: MET".
8. Review total FTEs and per-class positions.

### Tutorial C — Scenario comparison

**Goal:** Compare staffing across Morning Peak, Evening Low, and Weekend.

1. Ensure `scenarios.csv` is in the project folder.
2. In the **Scenarios (CSV import)** section, enter `scenarios.csv` and press
   **Load CSV** (should show "3 loaded").
3. Press **Compare scenarios** for a side-by-side model × scenario table.
4. Press **Export Markdown** to write `scenario_comparison.md`.

---

## 13. Project Structure

```
pyproject.toml          uv project manifest + dependencies
uv.lock                 locked dependency versions
scenarios.csv           sample scenario CSV for import
README.md               feature overview + roadmap
USER_GUIDE.md           this file: tutorials and parameter configurations
TODO.md                 future development plan
src/staff_calc/
  __init__.py           package entry (main)
  models.py             all staffing math (Erlang B/C/A/X, etc.)
  nena_layer.py         9-1-1 / NENA staffing layer
  recommended_picker.py consensus / recommended-staffing picker
  app.py                Textual TUI + CSV import + comparison + Markdown export + test runner
tests/
  __init__.py
  conftest.py           pytest fixtures
  test_models.py        staffing model unit tests
  test_nena.py          NENA layer unit tests
  test_picker.py        recommended picker unit tests
```

---

## 14. Commands

```bash
uv sync                    # install / update dependencies
uv run staff-calc          # launch the TUI
uv run pytest              # run the test suite
uv add <package>           # add a runtime dependency
uv add --dev <package>     # add a development dependency
```

Inside the TUI: press **Run Tests** to execute `uv run pytest` and view
results in the results panel.

---

## 15. Troubleshooting & FAQ

| Problem | Likely cause / fix |
|---|---|
| `uv: command not found` | Install uv: https://github.com/astral-sh/uv |
| "Please fix invalid inputs." | One or more parameter fields contains non-numeric text. Enter valid numbers. |
| Test results show stale output | Press **Run Tests** again; the panel is replaced on each run. |
| Erlang C returns max_agents | Offered load is too high for the stability bound; check calls/AHT or raise max agents. |
| NENA compliance NOT MET | Increase agents for that call class, lower the target, or raise the minimum floor. |
| CSV not found | Use a relative path from the project folder or an absolute path. |

### "Erlang C returned 2000 agents"

This means the stability bound (`max_agents`, default 2000) was hit before the
service level was met. Causes: offered load is very high, or the target service
level / answer time is extremely strict. Try reducing the target, increasing
handle-time realism, or accepting more agents.

---

## 16. License

MIT
