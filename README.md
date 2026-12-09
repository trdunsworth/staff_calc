# staff-calc

TUI-based staffing calculator. Receives call-center input and recommends
staffing using as many different staffing models as we can find — including
all of the Erlang variations (B, C, A, X) plus other leading models.

Built with [uv](https://github.com/astral-sh/uv) and [Textual](https://textual.textualize.io/).

> This project is being developed with 9-1-1 / public-safety answering point
> (PSAP) staffing in mind, using NENA-STA-020.2 (9-1-1 Call Processing)
> as the guidepoint for answer-time standards.

---

## Setup

```bash
# Clone / create the project, then sync the uv-managed environment:
uv sync

# Activate the shell (optional — `uv run` handles it automatically):
#   .venv\Scripts\activate.ps1   (PowerShell)
#   .venv\Scripts\activate       (bash/zsh)
```

## Run the TUI

```bash
uv run staff-calc
```

## What it does — parameter reference

You enter the following parameters, then press **Calculate**:

| Parameter | Meaning | Typical default | 9-1-1 / NENA note |
|---|---|---|---|
| Calls per hour | Incoming call arrival rate | 120 | Use busy-hour volume, not daily average |
| Avg handle time (sec) | Average time an agent spends on a call | 300 | 9-1-1 calls vary widely (seconds to minutes) |
| Avg patience / abandon (sec) | How long a caller waits before hanging up | 120 | In 9-1-1, abandonments are critical failures |
| Target service level | Fraction of calls answered within target time | 0.90 | NENA-STA-020.2-2026: 90% within 15s, 95% within 20s |
| Target answer (sec) | Answer-time threshold for service level | 15 | NENA-STA-020.2-2026: 15 s / 20 s |
| Target blocking probability | Max probability a call finds all lines busy | 0.01 | Applies to loss/Trunk models (Erlang B) |
| Retry rate | Fraction of blocked/busy callers who redial | 0.30 | Applies to Erlang X |
| Target ASA (sec) | Max average speed of answer | 20 | Alternative to service-level targeting |
| Target utilization | Max offered load / agents | 0.85 | Efficiency cap; 9-1-1 often runs lower for surge capacity |
| Retry probability | Probability a blocked caller retries (Erlang B with retries) | 0.50 | |
| Population | Finite caller population (Engset model) | 500 | Small PSAP service areas |
| Shrinkage | Non-productive time (breaks, training, QA, absenteeism) | 0.15 | 9-1-1 often 25–35% due to training/QA |
| Apply shrinkage | Checkbox to gross up all model outputs | true | |

The app runs every model, shows recommended **net agents** (pure math) and
**gross agents** (net + shrinkage), plus per-model detail metrics.

## Models implemented

| Model | Use case |
|---|---|
| Erlang B (loss) | Loss system — no queue, blocked calls turned away (trunks/lines) |
| Erlang B (with retries) | Erlang B where blocked callers redial with a given probability |
| Erlang C (delay) | Delay system — callers wait; classic call-center staffing |
| Erlang C (by ASA) | Staff to meet a target Average Speed of Answer |
| Erlang A (abandonment) | Erlang C + customer abandonment while waiting |
| Erlang X (retry) | Erlang C + immediate retries / repeated attempts |
| Engset (finite source) | Loss model for a small, finite caller population |
| Max utilization staffing | Pure efficiency rule — cap utilization at a target |
| Poisson percentile | Staff to cover a percentile of simultaneous demand |
| Poisson service level | Lightweight Poisson-tail alternative to Erlang C |
| Square-root staffing | Rule of thumb balancing efficiency & quality |
| M/M/c queueing | Queue metrics (wait, queue length) for a fixed agent count |

Each result can be grossed up by a shrinkage percentage and converted to FTEs.

## CSV import & scenario comparison

Prepare a CSV with one row per scenario. Example `scenarios.csv` (included in the repo):

```csv
name,calls_per_hour,aht_seconds,avg_patience_seconds,target_service_level,target_answer_seconds,target_blocking,target_asa_seconds,target_utilization,retry_probability,population,shrinkage
Morning Peak,200,300,120,0.80,20,0.01,20,0.85,0.50,500,0.15
Evening Low,60,240,180,0.70,30,0.02,15,0.90,0.30,500,0.10
Weekend,150,360,100,0.85,15,0.005,10,0.80,0.60,300,0.20
```

Column reference matches the parameter table above. `name` is required; all
other columns fall back to defaults if missing or invalid.

In the TUI:

1. Enter the CSV path and press **Load CSV** (the count shows how many loaded).
2. Press **Compare scenarios** to see a side-by-side table of recommended
   agents per model across all scenarios, plus per-scenario detail metrics.

## Export

Press **Export Markdown**:

- With scenarios loaded → writes `scenario_comparison.md` (comparison table +
  per-scenario details).
- Without scenarios → writes `staffing_recommendation.md` from the current
  single-scenario inputs.

Either file is viewer-friendly Markdown you can download or share.

## Shift / FTE scheduling (24/7 coverage)

After calculating staffing, choose a shift pattern to convert on-duty
positions into full-time-equivalent (FTE) counts for round-the-clock
coverage:

| Shift pattern | Shifts/week | FTE per person | Best for |
|---|---|---|---|
| 5×8 | 5 | 1.0 | Traditional M-F operations |
| 4×10 | 4 | 1.0 | Compressed workweek |
| 4×12 | 4 | 1.2 | 24/7 PSAP operations (most efficient) |
| Pitman 2-3-2 (12hr) | ~3.5 | ~1.05 | Rotating 12-hour coverage |
| Continental 8hr | 5 | 1.0 | Rotating 8-hour across shifts |

The FTE math:

1. **Slots/week** = 168 hours ÷ shift length (slots to fill for one always-on position)
2. **People/position** = ceil(slots ÷ shifts per week), grossed up for shrinkage
3. **FTE/person** = shift length × shifts per week ÷ 40
4. **Total FTEs** = agents × people/position × FTE/person

Example: 7 net max agents at 15% shrinkage → 9 gross positions. With 4×12:
- 14 slots/week ÷ 4 shifts = 4 people/position → ceil(4 ÷ 0.85) = 5 people/position
- 5 × 9 positions = 45 people × 1.2 FTE = **54.0 total FTEs**

## Recommended staffing picker

When models disagree, the picker produces a single consensus recommendation.
Choose a method in the TUI, then press **Pick Recommendation**:

| Method | Behavior | Best for |
|---|---|---|
| Median | Median agent count across all models | Robust to outliers (default balanced) |
| Mean | Average agent count | General-purpose consensus |
| 75th percentile (p75) | 75th percentile across models | Conservative; protects against under-staffing |
| Maximum | Maximum across all models | Most conservative; satisfies every model |
| Minimum | Minimum across all models | Least conservative |

A **minimum staffing floor** can be applied (e.g. 2 for a 9-1-1 PSAP where
officer safety / backup coverage requires a floor regardless of the math).

The results panel shows each model's vote, the consensus level (% of models
within ±1 agent), and the model spread (min–max). Press **Export Markdown** to
write `staffing_recommendation.md` with the pick.

## 9-1-1 / NENA staffing layer (NENA-STA-020.2-2026)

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

## Roadmap (in progress)

1. ✅ Multi-model staffing engine (Erlang B/C/A/X, Engset, Poisson, etc.)
2. ✅ CSV scenario import + side-by-side comparison
3. ✅ Markdown export
4. ✅ Shift/FTE scheduling — convert peak agents to 24/7 FTE coverage
5. ✅ 9-1-1 / NENA model layer — multi-call-type, priority classes, NENA answer-time defaults, hard minimum staffing floor
6. ✅ Recommended picker — consensus / highlighted recommendation across models
7. 🔲 Text-to-9-1-1 handling (asynchronous, longer handle times)
8. 🔲 Additional shift patterns from specific centers

## Project structure

```
pyproject.toml          uv project manifest + dependencies
uv.lock                 locked dependency versions
scenarios.csv           sample scenario CSV for import
README.md               this file
src/staff_calc/
  __init__.py           package entry (main)
  models.py             all staffing math (Erlang B/C/A/X, etc.)
  nena_layer.py         9-1-1 / NENA staffing layer
  recommended_picker.py consensus / recommended-staffing picker
  app.py                Textual TUI + CSV import + comparison + Markdown export
tests/
  __init__.py
  conftest.py           pytest fixtures
  test_models.py        staffing model unit tests
  test_nena.py          NENA layer unit tests
  test_picker.py        recommended picker unit tests
```

## Commands

```bash
uv sync                    # install / update dependencies
uv run staff-calc          # launch the TUI
uv run pytest              # run the test suite
uv add <package>           # add a runtime dependency
uv add --dev <package>     # add a development dependency
```

## License

MIT
