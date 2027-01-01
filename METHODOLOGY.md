
# Methodology & Analytical Decisions

## 1. Instructional Spend Composite (`Fn 11–13`) vs. Classroom-Only (`Fn 11`)
- **Decision:** Define `instruction_spend` as `Function 11 + 12 + 13` (Classroom Instruction + Instructional Media/Libraries + Curriculum & Staff Development), while retaining `classroom_spend_fn11` as a separate drill-down column.
- **Why:** Districts and charters vary in how they code instructional coaches, campus tech specialists, and curriculum staff. Grouping `11–13` prevents accounting classification differences from distorting headline ISD vs. Charter comparisons, while keeping `Fn 11` separate lets us test whether an organization spends heavily on PD/consultants (`Fn 13`) relative to direct classroom teachers.

## 2. Operating Expenditure Boundary (`Fund 100–499`, `Object 61xx–64xx`)
- **Decision:** Include Funds `100–499` (specifically capturing Charter Fund `420` alongside ISD `199` and Federal `2xx`) and restrict `OBJECT` codes to `61xx–64xx`.
- **Why:** TEA PEIMS actuals mix revenues (`5xxx`) and debt/capital (`65xx`/`66xx`, Funds `500s`/`600s`) in the same file. Filtering to `61xx–64xx` isolates true day-to-day operating costs and prevents charter operating budgets (`Fund 420`) from being dropped.

## 3. Multi-Region Charter Boundary Rule (PEIMS vs. TAPR/Discipline)
- **Decision:** Calculate multi-region charter `$/pupil` metrics using statewide PEIMS ÷ statewide TAPR enrollment, while isolating El Paso-only campuses (via explicit Campus ID allowlist) for demographics, STAAR, and discipline.
- **Why:** TEA stamps HQ county onto all campuses (`HIDALGO` for IDEA; `EL PASO` for Harmony West TX including Lubbock/Odessa), and central admin (`Fn 41`) sits on district-wide `FIN_UNIT` codes rather than campus suffixes.

## 4. TAPR Legacy (`2021–2023`) vs. Modern (`2024–2026`) Schema Harmonization
- **Decision:** Use TEA **Student Enrollment** (Fall Snapshot) counts rather than **Student Membership** in `2024–2026` (`All Students Count`, `Econ Disadv` / `Economically Disadvantaged Count`, `Special Ed Count`) so they align 1-to-1 with legacy `CSTUD` Fall Snapshot codes (`CPETALLC`, `CPETECOC`, `CPETSPEC`).
- **Why:** TEA changed both ID column names (`'9 Digit Campus Number'` → `'Campus #'` in `2026`) and demographic labels (`'Econ Disadv'` in `2024` → `'Economically Disadvantaged'` in `2025–2026`). Standardizing on Fall Snapshot enrollment prevents an artificial step-change between `2023` and `2024`.

## 5. Enrollment-Weighted STAAR "Meets Grade Level" Aggregation
- **Decision:** Compute district-level `staar_meets_pct` from summed raw numerators and denominators rather than averaging campus percentages.
  - **`2024–2026`:** Sum exact `# At Meets GL Standard or Above` ÷ `# of Tests` across El Paso campuses.
  - **`2021–2023`:** Legacy `CSTAAR_ALL` provides campus-level percentages (`CD000A0012{yy}R`) without raw test counts, so we weight each unmasked campus rate by its `CPETALLC` enrollment (excluding FERPA-masked `"."` cells from both numerator and denominator).
- **Why:** Unweighted campus averages let tiny alternative or new campuses distort a district's overall proficiency rate.
