# Project Handoff: Texas School Costs & Outcomes BI Portfolio (v3.2)

## 1. Objective & Portfolio Angle
Build an interactive, static-hosted Business Intelligence and econometric portfolio application analyzing public school expenditures, student composition, disciplinary practices, and academic outcomes across El Paso–area traditional school districts and open-enrollment charters, paired with a fiscal stress-test simulator for Texas's voucher program (**Texas Education Freedom Accounts / TEFA**).
- **Core Narrative ("Follow the Money & Selection Effects"):**
  1. **Fiscal Efficiency & Overhead:** Track per-pupil operating spend, direct classroom instruction share (`Function 11–13`) vs. administrative/facility overhead (`Function 41`, `51`), and 5-year post-ESSER spending shifts (`2020-2021` through `2024-2025`).
  2. **Demographics, Special Ed & Discipline Sorting:** Compare Economically Disadvantaged %, Special Education enrollment/spending (`PIC 23`), and exclusionary discipline rates (`ISS`, `OSS`, `DAEP`) between traditional ISDs and open-enrollment charters to evaluate demographic-adjusted academic performance.
  3. **TEFA Voucher Fiscal Impact Simulation:** Model district-level revenue vs. fixed-cost exposure under simulated student outflow rates using TEFA statutory award tiers.
- **Target Scope (12 Local Districts & Charters by 6-digit CDN):**
  - *Traditional ISDs (ESC Region 19):* El Paso ISD (`071902`), Ysleta ISD (`071905`), Socorro ISD (`071909`), Clint ISD (`071901`), Fabens ISD (`071903`), San Elizario ISD (`071904`), Canutillo ISD (`071907`), Tornillo ISD (`071908`).
  - *Open-Enrollment Charters Operating in El Paso:* IDEA Public Schools (`108807` — HQ Region 1), Harmony Public Schools - West Texas (`071806` — Region 19), Burnham Wood Charter School District (`071801` — Region 19), El Paso Academy (`071804` — Region 19).

## 2. Tech Stack & Zero-Cost Architecture
- **Environment:** macOS (Apple Silicon / MacBook Air) — zero proprietary Windows/Power BI Desktop dependency.
- **Python Runtime & Isolation:** Python `3.14.11` managed by `uv` in a shared parent environment (`~/Projects/.venv`, auto-activated via `~/.zshrc` hook) with `pandas 3.1.2`, `duckdb`, `pyarrow`, `openpyxl`, `scipy`, `statsmodels`, and `ipykernel` (for VS Code `.ipynb` scratch notebooks). VS Code interpreter pointed to `/Users/nieto/Projects/.venv/bin/python`.
- **ETL & Statistical Layer:** Python (`etl/build_warehouse.py` + `etl/run_models.py`) transforming local TEA CSVs into typed Parquet/DuckDB outputs (`data_mart/school_finance.duckdb` + Parquet tables) consumed by Observable Data Loaders (`src/data/*.parquet.py`).
- **BI / Front-End Layer:** **Observable Framework** (SQL + Markdown BI-as-Code). Executes SQL queries against Parquet/DuckDB directly in the browser via **DuckDB-WASM** with Observable Plot charts and reactive JavaScript/SQL simulation sliders.
- **Hosting:** GitHub repository (`github.com/nieto915/tx-school-finance-bi`) deployed as a static site via GitHub Pages (\$0/month, no backend database server or vendor account required).

## 3. Data Sources, Download Portals & Verified Schema Rules
1. **TEA PEIMS Single File Financial Actual Data** (`2020-2021` through `2024-2025` District & Charter CSVs; `2025-2026` actuals release Spring 2027):
   - **Source URL:** `https://tea.texas.gov/about-tea/state-funding/state-funding-reports-and-data/peims-single-file-financial-data-downloads`
   - **Pull Actuals Only (skip Budget):** Download both District (`ACTgetYYYY.csv`) and Charter (`CharActYY.csv`) `.zip` files and unzip into `raw_data/peims/`.
   - **Verified Schema Split (ISD vs. Charter):**
     - *District (`ACTget*`):* `DISTRICT`, `FUND`, `FUNDYEAR`, `FUNCTION`, `OBJECT`, `FIN_UNIT`, `PROGRAM_INTENT`, `ACTAMT`, `DTUPDATE`
     - *Charter (`CharAct*`):* `DISTRICT`, `CS_NONPROF_ASSET`, `FISCALYR`, `CS_NONPROF_FUNC`, `CS_NONPROF_OBJ`, `FIN_UNIT`, `CS_NONPROF_PGMIN`, `ACTAMT`, `DTUPDATE`
   - **Critical Charter Operating Fund Rule (`420`):** Traditional ISDs use `199` for General Operating; charters put their main Foundation School Program operating budget in **`420`** (alongside `199`, federal `200–289`, and state grants like `410`/`429`). Do NOT filter charters to `100–199` only or operating spend will be dropped.
   - **Formatting & Pandas 3.x Rules:** Preserve leading zeros (`zfill(6)` CDN, `zfill(2)` Function/Program, `zfill(3)` Fund). Filter explicitly on the 12 target CDNs (never `REGION == '19'`). Use `select_dtypes(include="string")` and single-step `.loc[...]` assignments (Copy-on-Write enforced).
   - **Function & Program Intent (`PIC`) Separation:**
     - Exclude Debt Service (`500s`) and Capital Projects (`600s`).
     - Flag direct instruction (`Function 11` Classroom Instruction, `12` Media/Library, `13` Curriculum/Staff Dev) vs. overhead (`41` Central Admin, `51` Plant Maintenance).
     - Extract Program Intent rollups: `PIC 23` (Special Education spend per SPED student) and `PIC 24` + `PIC 30` (Compensatory / Title I Accelerated Education spend per Economically Disadvantaged student).

2. **TEA TAPR Data Downloads — Campus-Level** (`2020-2021` through `2025-2026` downloaded in `raw_data/tapr/`):
   - **Source URLs:**
     - *2023-24 to 2025-26:* `https://rptsvr1.tea.texas.gov/perfreport/tapr/tapr_dd_download.html`
     - *2020-21 to 2022-23 (Direct Legacy Route):* `https://rptsvr1.tea.texas.gov/perfreport/tapr/<YEAR>/xplore/DownloadSelData.html` (swap `<YEAR>` for `2021`, `2022`, `2023`).
   - **Why Campus-Level (`C*` / `Campus`) + Explicit Allowlist:** TEA stamps the charter's HQ county onto all campuses (e.g., `HIDALGO` for IDEA `108807`; `EL PASO` for Harmony `071806` including Lubbock/Odessa). Filter **TAPR & Discipline** using an explicit El Paso campus allowlist:
     - *IDEA (`108807`):* `108807040`, `108807084`, `108807085`, `108807140`, `108807184`, `108807185`, `108807201`, `108807301`
     - *Harmony West TX (`071806`):* `071806001`, `071806002`, `071806006`, `071806007` (excludes Lubbock `071806004` & Odessa `071806005`)
   - **Verified Schema Split:**
     - *Legacy (`2020-21`–`2022-23`):* Short TEA variable codes (`CREF`, `CSTUD`, `CSTAAR_ALL`, `CDROP_ATT`, `CSTAF`). Legacy CSVs prepend leading apostrophes (`'001902`) to IDs—strip with `.str.lstrip("'").str.strip().str.zfill(6)`. Verify exact column codes against `raw_data/peims/datadict-tapr-2020.pdf` (suffixes shift by year, e.g., `21R`).
     - *Modern (`2024`–`2026`):* Human-readable headers (e.g., `'9 Digit Campus Number'`, `'6 Digit County District Number'`, `'Campus 2023 Attendance: All Students Days Present'`).

3. **TEA PEIMS Discipline Summary Downloads — Campus-Level** (`2020-2021` through `2025-2026` in `raw_data/discipline/`):
   - **Source URL:** `https://tea.texas.gov/data-reports/student-data/discipline-data-products/discipline-reports`
   - **Verified File Quirk:** All files (`CAMPUS_summary_21.csv` through `CAMPUS_summary_26.csv`) have a **6-line metadata title block** before the 10-column header (`skiprows=6`, `encoding='latin-1'`).
   - **Schema:** Long format (`AGGREGATION LEVEL`, `CAMPUS`, `REGION`, `DISTRICT NAME AND NUMBER`, `CHARTER_STATUS`, `CAMPUS NAME AND NUMBER`, `SECTION`, `HEADING NAME`, `INDICATOR`, `VALUE`).
   - **Key Sections:** `A-CAMPUS CUMULATIVE YEAR END ENROLLMENT`, `B-DISCIPLINE DATA` (unmasked campus totals for `ALL DISCIPLINE`, `IN SCHOOL SUSPENSIONS`, `OUT OF SCHOOL SUSPENSIONS`, `DAEP PLACEMENTS`, `DISCRETIONARY DAEP PLACEMENTS`, `MANDATORY DAEP PLACEMENTS`), plus `C-IN SCHOOL SUSPENSIONS`, `D-OUT OF SCHOOL SUSPENSIONS`, and `E-DAEP PLACEMENTS` for demographic/Special Ed subgroup splits.
   - **FERPA Masking:** `VALUE` contains `"<10"` strings for small cell counts; handle explicitly during campus-to-district aggregation.

4. **Private School & TEFA Benchmark Layer (`src/data/tefa_and_private_benchmarks.csv`):**
   - Local private school published tuition benchmarks (Cathedral, Loretto, Radford) for reference lines (private schools do not report PEIMS/TAPR/Discipline to TEA).
   - Statutory TEFA voucher parameters (`2026-27` launch / `2027-28` rates): **\$10,474** (`2026-27`) / **\$10,673** (`2027-28`) private school transfer (85% of statewide average state+local funding), up to **\$30,000** for students with an active TEA IEP, and **\$2,000** for homeschooling.

## 4. Statistical & Simulation Modeling Layer (`etl/run_models.py`)
Pre-compute statistical outputs into Parquet tables during ETL so Observable renders exact model diagnostics and confidence intervals without browser compute overhead:
1. **Demographic-Adjusted Outcome Regression (OLS / WLS with Clustered Standard Errors):**
   - Model `STAAR_Meets_Pct ~ Is_Charter + Econ_Disadv_Pct + SpEd_Pct + Per_Pupil_Instruction_Spend + Discipline_Removal_Rate + C(School_Year)` weighted by enrollment to test whether charter vs. traditional ISD score gaps persist after controlling for poverty, Special Ed share, and exclusionary discipline.
2. **Fixed-Overhead Stranded Cost Elasticity (Panel Fixed-Effects):**
   - Estimate how 1% enrollment declines in traditional Region 19 ISDs affect per-pupil fixed overhead (`Function 51` plant maintenance + `Function 41` central admin) over `2020-2025`.
3. **TEFA Fiscal Outflow & Stranded-Cost Simulator (Interactive in Observable):**
   - Expose browser sliders for **Student Outflow Rate (0.5%–5.0%)**, **IEP Share of Exiting Students**, and **Short-Run Fixed Cost Stickiness (50%–85%)** to calculate net district revenue loss vs. variable cost savings per district.

## 5. Resilience & Context-Preservation Strategy
1. **Single Source of Truth Split:**
   - `00_HUB_INDEX` (Notebook) = Cross-project traffic control, active priorities, and dated Session Logs.
   - `HANDOFF.md` (GitHub repo + mirrored Note) = Technical architecture, verified schema quirks, and exact download URLs.
2. **Git Hygiene:** Commit `HANDOFF.md` and `etl/` code to GitHub after each working milestone. Keep `raw_data/`, `scratch/`, `*.duckdb`, and `node_modules/` in `.gitignore` (raw TEA files are reproducible via the documented URLs in Section 3).
3. **Note Versioning:** Periodically remove superseded `-v2`/`-v3` notes in the UI so only the latest `00_HUB_INDEX` and `HANDOFF.md` remain active.

## 6. Target Repo Structure
```text
tx-school-finance-bi/
├── .gitignore                        # Ignores raw_data/, scratch/, node_modules/, .observablehq/, *.duckdb
├── HANDOFF.md                        # Project specification & architecture handoff (v3.2)
├── observablehq.config.js            # Site title, theme, and sidebar navigation
├── package.json                      # Observable Framework dependencies
├── raw_data/                         # Local TEA CSV downloads (not committed to Git)
│   ├── peims/                        # TEA District & Charter Financial Actual CSVs (2021-2025)
│   ├── tapr/                         # TEA TAPR Campus CSVs (2021-2026)
│   └── discipline/                   # TEA PEIMS Discipline Summary CSVs (2021-2026)
├── scratch/                          # Local .ipynb scrap notebooks (gitignored)
├── etl/
│   ├── build_warehouse.py            # Cleans PEIMS + TAPR + Discipline -> exports Parquet & DuckDB
│   └── run_models.py                 # Runs OLS/panel regressions & outputs model_results.parquet
└── src/
    ├── data/
    │   ├── district_finance.parquet.py   # Observable Data Loader serving cleaned panel Parquet
    │   ├── model_results.parquet.py      # Observable Data Loader serving regression & residual outputs
    │   └── tefa_benchmarks.csv           # Private school tuition & TEFA statutory parameters
    ├── index.md                      # Page 1: Executive KPIs, Spend vs. STAAR Scatter, Expense Breakdown
    ├── equity-discipline.md          # Page 2: Special Ed, Discipline Rates & Demographic-Adjusted Regressions
    └── tefa-simulator.md             # Page 3: Peer Comparison, Post-ESSER Trends & TEFA Fiscal Simulator
```

## 7. Build Roadmap & Checkpoints
- [ ] **Step 1 — Pre-ETL Sanity Check:** Verify all 12 corrected target CDNs (`071901–071909`, `108807`, `071806`, `071801`, `071804`) across `2021–2025` PEIMS, confirm IDEA `FIN_UNIT` campus breakout, and lock in Charter operating fund codes (`420`, `199`, `2xx`, `410`, `429`).
- [ ] **Step 2 — Warehouse ETL (`etl/build_warehouse.py`):**
  - [ ] *Stage A (PEIMS):* Normalize `ACTget*` + `CharAct*` (`Function 11–13`, `41`, `51`, `PIC 23`/`24`/`30`, drop `500s`/`600s`) → `peims_district_year.parquet`
  - [ ] *Stage B (TAPR):* Map legacy (`2020–23`) + modern (`2024–25`) campus schemas, apply El Paso campus allowlist, roll up to 12 CDNs → `tapr_district_year.parquet`
  - [ ] *Stage C (Discipline):* Parse `CAMPUS_summary_21–26` (`skiprows=6`), pull `B-DISCIPLINE DATA` totals + `C/D/E` subgroup splits → `discipline_district_year.parquet`
  - [ ] *Stage D (DuckDB + QA):* Join on `(cdn, school_year)` into `data_mart/school_finance.duckdb` + `district_finance.parquet` and run automated completeness/range checks.
- [ ] **Step 3 — Statistical Modeling (`etl/run_models.py`):** Run WLS outcome regression (`STAAR_Meets_Pct`) + Panel Fixed-Effects overhead elasticity (`Function 41/51`) → `model_results.parquet`.
- [ ] **Step 4 — Observable Dashboard (`src/`):** Wire `src/data/*.parquet.py` loaders, add `tefa_and_private_benchmarks.csv` (Cathedral, Loretto, Radford + TEFA tiers), and build `index.md`, `equity-discipline.md`, and `tefa-simulator.md`.
