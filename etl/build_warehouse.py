import pathlib
import re
import pandas as pd

#  Resolve project paths dynamically so the script works from any working directory
ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW_PEIMS = ROOT / "raw_data" / "peims"
RAW_TAPR = ROOT / "raw_data" / "tapr"
RAW_DISC = ROOT / "raw_data" / "discipline"
DATA_MART = ROOT / "data_mart"
DATA_MART.mkdir(exist_ok=True)  # Create data_mart/ if it doesn't exist yet

#   Explicit 12-CDN allowlist: {6-digit CDN: (Display Name, Is_Charter)}
#    We filter by CDN instead of REGION == '19' because IDEA (108807) is HQ'd in Region 1.
TARGET_CDNS = {
    "071901": ("Clint ISD", False),
    "071902": ("El Paso ISD", False),
    "071903": ("Fabens ISD", False),
    "071904": ("San Elizario ISD", False),
    "071905": ("Ysleta ISD", False),
    "071907": ("Canutillo ISD", False),
    "071908": ("Tornillo ISD", False),
    "071909": ("Socorro ISD", False),
    "108807": ("IDEA Public Schools", True),
    "071806": ("Harmony Public Schools - West TX", True),
    "071801": ("Burnham Wood Charter", True),
    "071804": ("El Paso Academy", True),
}

# Explicit El Paso campus allowlist for multi-region charters (IDEA & Harmony West TX).
# All other 10 CDNs include every campus under their 6-digit CDN.
EL_PASO_CAMPUS_ALLOWLIST = {
    "108807": 
                {
                    "108807040", "108807084", "108807085", "108807140",
                    "108807184", "108807185", "108807201", "108807301",
                }
    ,
    "071806": 
                {
                    "071806001", "071806002", "071806006", "071806007",
                }
    ,
    }

def _clean_campus_id(series: pd.Series) -> pd.Series:
    """Strip legacy TEA apostrophes (') and pad campus IDs to 9 digits."""
    return series.str.lstrip("'").str.strip().str.zfill(9)


def _is_el_paso_campus(df: pd.DataFrame) -> pd.Series:
    """Keep all campuses for local CDNs; apply explicit allowlist for IDEA & Harmony."""
    multi_region = df["cdn"].isin(EL_PASO_CAMPUS_ALLOWLIST)
    in_allowlist = df.apply(
        lambda r: r["campus_id"] in EL_PASO_CAMPUS_ALLOWLIST.get(r["cdn"], set()),
        axis=1,
    )
    return (~multi_region) | in_allowlist

def extract_year(filename: str) -> int:
    """Parse 2-digit ('24') or 4-digit ('2024') year from TEA filenames -> 2024."""
    m = re.search(r"(\d{2,4})", filename)
    yr = int(m.group(1))
    return yr if yr > 1900 else 2000 + yr

def load_peims() -> pd.DataFrame:
    frames = []

    for path in sorted(RAW_PEIMS.glob("*.csv")):
        name = path.name.lower()
        # Only process Actuals files (ACTget* for ISDs, CharAct* for Charters)
        if not (name.startswith("actget") or name.startswith("charact")):
            continue

        is_charter = name.startswith("charact")
        year = extract_year(path.name)

        # Read everything as string first so Pandas doesn't strip leading zeros (e.g., '071902' -> 71902)
        df = pd.read_csv(path, dtype=str)

        # Charters use nonprofit accounting column names; rename them to match ISD columns
        if is_charter:
            df = df.rename(
                columns={
                    "CS_NONPROF_ASSET": "FUND",
                    "CS_NONPROF_FUNC": "FUNCTION",
                    "CS_NONPROF_OBJ": "OBJECT",
                    "CS_NONPROF_PGMIN": "PROGRAM_INTENT",
                }
            )

        # Strip any legacy apostrophes (') and pad CDNs to 6 digits, then filter to our 12 targets early
        df["cdn"] = df["DISTRICT"].str.lstrip("'").str.strip().str.zfill(6)
        df = df.loc[df["cdn"].isin(TARGET_CDNS)].copy()

        # Pad accounting codes to fixed TEA widths so string slicing is 100% consistent
        df["fund"] = df["FUND"].str.strip().str.zfill(3)            # e.g., '199', '420'
        df["function"] = df["FUNCTION"].str.strip().str.zfill(2)    # e.g., '11', '41', '51'
        df["object"] = df["OBJECT"].str.strip().str.zfill(4)        # e.g., '6119' (teacher salaries)
        df["pic"] = df["PROGRAM_INTENT"].str.strip().str.zfill(2)   # e.g., '23' (SpEd)
        df["amount"] = pd.to_numeric(df["ACTAMT"], errors="coerce").fillna(0.0)
        df["school_year"] = year

        # Operating Expenditure Filter:
        # - .str.slice(0, 1) grabs the 1st digit of Fund (1-4 -> keeps ISD 199, Charter 420, Fed 2xx; drops 500s/600s)
        # - .str.slice(0, 2) grabs the first 2 digits of Object (61-64 -> keeps operating; drops 5xxx Rev, 65xx Debt, 66xx Cap)
        op_mask = (
            df["fund"].str.slice(0, 1).isin(["1", "2", "3", "4"])
            & df["object"].str.slice(0, 2).isin(["61", "62", "63", "64"])
        )
        frames.append(df.loc[op_mask, ["cdn", "school_year", "fund", "function", "object", "pic", "amount"]])

    # Stack all years & district/charter files into one clean long table
    raw = pd.concat(frames, ignore_index=True)

    # Start the district-year summary table with total operating spend
    out = (
        raw.groupby(["cdn", "school_year"], as_index=False)["amount"]
        .sum()
        .rename(columns={"amount": "total_operating_spend"})
    )

    # Helper to sum specific Function / PIC / Fund slices and merge them onto `out`
    def sum_where(mask: pd.Series, col_name: str) -> pd.DataFrame:
        return (
            raw.loc[mask]
            .groupby(["cdn", "school_year"], as_index=False)["amount"]
            .sum()
            .rename(columns={"amount": col_name})
        )

    slices = [
        sum_where(raw["function"].isin(["11", "12", "13"]), "instruction_spend"),     # Direct Instruction + Media + Curriculum
        sum_where(raw["function"] == "11", "classroom_spend_fn11"),                   # Classroom Instruction only
        sum_where(raw["function"] == "41", "central_admin_spend_fn41"),               # Central Administration overhead
        sum_where(raw["function"] == "51", "plant_maint_spend_fn51"),                 # Facilities / Plant Maintenance overhead
        sum_where(raw["pic"] == "23", "sped_spend_pic23"),                            # Special Education program spend
        sum_where(raw["pic"].isin(["24", "30"]), "comp_ed_spend_pic24_30"),           # Compensatory / Title I spend
        sum_where(raw["fund"] == "282", "esser_iii_spend_f282"),                      # Federal ESSER III (COVID relief) spend
    ]
    for s in slices:
        out = out.merge(s, on=["cdn", "school_year"], how="left")

    # Fill any missing slice (e.g., $0 ESSER in 2021) with 0.0
    out = out.fillna(0.0)

    # Attach readable district_name and is_charter flags from TARGET_CDNS
    meta = (
        pd.DataFrame.from_dict(TARGET_CDNS, orient="index", columns=["district_name", "is_charter"])
        .rename_axis("cdn")
        .reset_index()
    )
    out = out.merge(meta, on="cdn", how="left")

    # Compute share ratios (independent of statewide vs. local enrollment)
    out["instruction_share"] = out["instruction_spend"] / out["total_operating_spend"]
    out["overhead_share"] = (
        out["central_admin_spend_fn41"] + out["plant_maint_spend_fn51"]
    ) / out["total_operating_spend"]

    return out.sort_values(["school_year", "cdn"]).reset_index(drop=True)

def load_tapr() -> pd.DataFrame:
    campus_frames = []

    # --- A. Legacy TAPR (2021-2023): short TEA codes + enrollment-weighted STAAR % ---
    legacy_years = {2021: "2020-21", 2022: "2021-22", 2023: "2022-23"}
    for yr, sy in legacy_years.items():
        yy = str(yr)[-2:]
        meets_col = f"CD000A0012{yy}R"

        stud = pd.read_csv(RAW_TAPR / f"CSTUD{sy}.csv", dtype=str, usecols=["CAMPUS", "CPETALLC", "CPETECOC", "CPETSPEC"])
        staar = pd.read_csv(RAW_TAPR / f"CSTAAR_ALL{sy}.csv", dtype=str, usecols=["CAMPUS", meets_col])

        stud["campus_id"] = _clean_campus_id(stud["CAMPUS"])
        staar["campus_id"] = _clean_campus_id(staar["CAMPUS"])
        stud["cdn"] = stud["campus_id"].str.slice(0, 6)

        # Filter to our 12 target CDNs early before merging STAAR
        stud = stud.loc[stud["cdn"].isin(TARGET_CDNS)].copy()
        df = stud.merge(staar[["campus_id", meets_col]], on="campus_id", how="left")

        df["school_year"] = yr
        df["enrollment"] = pd.to_numeric(df["CPETALLC"], errors="coerce").fillna(0.0)
        df["econ_disadv_count"] = pd.to_numeric(df["CPETECOC"], errors="coerce").fillna(0.0)
        df["sped_count"] = pd.to_numeric(df["CPETSPEC"], errors="coerce").fillna(0.0)
        df["staar_meets_pct_campus"] = pd.to_numeric(df[meets_col], errors="coerce")

        # Legacy CSTAAR_ALL only gives % (no raw test denominator), so weight by campus enrollment
        df["staar_tests"] = df["enrollment"].where(df["staar_meets_pct_campus"].notna(), 0.0)
        df["staar_meets_num"] = (df["staar_meets_pct_campus"] / 100.0) * df["staar_tests"]
        campus_frames.append(df[["cdn", "campus_id", "school_year", "enrollment", "econ_disadv_count", "sped_count", "staar_tests", "staar_meets_num"]])

    # --- B. Modern TAPR (2024-2026): human-readable headers + exact test counts ---
    for yr in [2024, 2025, 2026]:
        sy = f"{yr - 1}-{str(yr)[-2:]}"
        c_col = "Campus #" if yr == 2026 else "9 Digit Campus Number"
        e_all = f"Campus {yr} Student Enrollment: All Students Count"
        eco_label = "Econ Disadv" if yr == 2024 else "Economically Disadvantaged"
        e_eco = f"Campus {yr} Student Enrollment: {eco_label} Count"
        e_spd = f"Campus {yr} Student Enrollment: Special Ed Count"
        t_col = f"STAAR Performance, All Subjects, SY {sy}, All Students, # of Tests"
        m_col = f"STAAR Performance, All Subjects, SY {sy}, All Students, # At Meets GL Standard or Above"

        stud = pd.read_csv(RAW_TAPR / f"{yr} Campus Student Information.csv", dtype=str, usecols=[c_col, e_all, e_eco, e_spd])
        staar = pd.read_csv(RAW_TAPR / f"{yr} Campus STAAR All Grades.csv", dtype=str, usecols=[c_col, t_col, m_col])

        stud["campus_id"] = _clean_campus_id(stud[c_col])
        staar["campus_id"] = _clean_campus_id(staar[c_col])
        stud["cdn"] = stud["campus_id"].str.slice(0, 6)

        stud = stud.loc[stud["cdn"].isin(TARGET_CDNS)].copy()
        df = stud.merge(staar[["campus_id", t_col, m_col]], on="campus_id", how="left")

        df["school_year"] = yr
        df["enrollment"] = pd.to_numeric(df[e_all], errors="coerce").fillna(0.0)
        df["econ_disadv_count"] = pd.to_numeric(df[e_eco], errors="coerce").fillna(0.0)
        df["sped_count"] = pd.to_numeric(df[e_spd], errors="coerce").fillna(0.0)
        df["staar_tests"] = pd.to_numeric(df[t_col], errors="coerce").fillna(0.0)
        df["staar_meets_num"] = pd.to_numeric(df[m_col], errors="coerce").fillna(0.0)
        campus_frames.append(df[["cdn", "campus_id", "school_year", "enrollment", "econ_disadv_count", "sped_count", "staar_tests", "staar_meets_num"]])

    campuses = pd.concat(campus_frames, ignore_index=True)

    # 1. Statewide enrollment per (cdn, school_year) -> denominator for PEIMS $/pupil
    statewide = (
        campuses.groupby(["cdn", "school_year"], as_index=False)["enrollment"]
        .sum()
        .rename(columns={"enrollment": "statewide_enrollment"})
    )

    # 2. El Paso-only footprint -> demographics & STAAR rates without Lubbock/Odessa/RGV mixing in
    ep_campuses = campuses.loc[_is_el_paso_campus(campuses)]
    ep = (
        ep_campuses.groupby(["cdn", "school_year"], as_index=False)[
            ["enrollment", "econ_disadv_count", "sped_count", "staar_tests", "staar_meets_num"]
        ]
        .sum()
        .rename(columns={"enrollment": "ep_enrollment"})
    )

    out = statewide.merge(ep, on=["cdn", "school_year"], how="left")
    out["econ_disadv_pct"] = out["econ_disadv_count"] / out["ep_enrollment"]
    out["sped_pct"] = out["sped_count"] / out["ep_enrollment"]
    out["staar_meets_pct"] = out["staar_meets_num"] / out["staar_tests"]
    return out.sort_values(["school_year", "cdn"]).reset_index(drop=True)

def load_discipline() -> pd.DataFrame:
    frames = []

    # Map (SECTION, HEADING NAME, INDICATOR) -> clean output column name
    metric_map = {
        ("A-CAMPUS CUMULATIVE YEAR END ENROLLMENT", "CUMULATIVE YEAR END ENROLLMENT", "STUDENT COUNTS"): "cum_enrollment",
        ("A-CAMPUS CUMULATIVE YEAR END ENROLLMENT", "SPECIAL ED.", "STUDENT COUNTS"): "cum_sped_enrollment",
        ("B-DISCIPLINE DATA", "ALL DISCIPLINE", "STUDENT COUNTS"): "all_disc_students",
        ("B-DISCIPLINE DATA", "ALL DISCIPLINE", "ACTION COUNTS"): "all_disc_actions",
        ("B-DISCIPLINE DATA", "IN SCHOOL SUSPENSIONS", "STUDENT COUNTS"): "iss_students",
        ("B-DISCIPLINE DATA", "IN SCHOOL SUSPENSIONS", "ACTION COUNTS"): "iss_actions",
        ("B-DISCIPLINE DATA", "OUT OF SCHOOL SUSPENSIONS", "STUDENT COUNTS"): "oss_students",
        ("B-DISCIPLINE DATA", "OUT OF SCHOOL SUSPENSIONS", "ACTION COUNTS"): "oss_actions",
        ("B-DISCIPLINE DATA", "DAEP PLACEMENTS", "STUDENT COUNTS"): "daep_students",
        ("B-DISCIPLINE DATA", "DAEP PLACEMENTS", "ACTION COUNTS"): "daep_actions",
        ("C-IN SCHOOL SUSPENSIONS", "SPECIAL ED.", "STUDENT COUNTS"): "sped_iss_students",
        ("D-OUT OF SCHOOL SUSPENSIONS", "SPECIAL ED.", "STUDENT COUNTS"): "sped_oss_students",
        ("E-DAEP PLACEMENTS", "SPECIAL ED.", "STUDENT COUNTS"): "sped_daep_students",
    }

    use_cols = ["CAMPUS", "SECTION", "HEADING NAME", "INDICATOR", "VALUE"]

    for path in sorted(RAW_DISC.glob("CAMPUS_summary_*.csv")):
        yr = extract_year(path.name)
        df = pd.read_csv(path, skiprows=6, encoding="latin-1", dtype=str, usecols=use_cols)

        df["campus_id"] = _clean_campus_id(df["CAMPUS"])
        df["cdn"] = df["campus_id"].str.slice(0, 6)

        # Keep only our 12 target CDNs and El Paso campuses (via allowlist)
        df = df.loc[df["cdn"].isin(TARGET_CDNS)].copy()
        df = df.loc[_is_el_paso_campus(df)].copy()

        # Strip whitespace so subtle spacing differences in TEA labels don't break matches
        sec = df["SECTION"].str.strip()
        hdg = df["HEADING NAME"].str.strip()
        ind = df["INDICATOR"].str.strip()

        df["metric"] = [metric_map.get(k) for k in zip(sec, hdg, ind)]
        df = df.loc[df["metric"].notna()].copy()

        # Coerce FERPA-masked strings ('<10') and negative sentinel codes (-999) to NaN -> 0
        val = pd.to_numeric(df["VALUE"].str.strip(), errors="coerce")
        df["num_val"] = val.where(val >= 0).fillna(0.0)
        df["is_masked"] = val.isna() | (val < 0)
        df["school_year"] = yr

        frames.append(df[["cdn", "school_year", "metric", "num_val", "is_masked"]])

    long_df = pd.concat(frames, ignore_index=True)

    # Pivot summed campus counts into one row per (cdn, school_year)
    wide = (
        long_df.pivot_table(
            index=["cdn", "school_year"],
            columns="metric",
            values="num_val",
            aggfunc="sum",
            fill_value=0.0,
        )
        .reset_index()
    )
    wide.columns.name = None

    # Track how many campus-metric cells were FERPA-masked ('<10') per district-year
    masked_counts = (
        long_df.groupby(["cdn", "school_year"], as_index=False)["is_masked"]
        .sum()
        .rename(columns={"is_masked": "disc_masked_cells"})
    )
    wide = wide.merge(masked_counts, on=["cdn", "school_year"], how="left")

    # Compute student-level exclusionary discipline rates (unique students / cumulative enrollment)
    wide["all_disc_rate"] = wide["all_disc_students"] / wide["cum_enrollment"]
    wide["iss_rate"] = wide["iss_students"] / wide["cum_enrollment"]
    wide["oss_rate"] = wide["oss_students"] / wide["cum_enrollment"]
    wide["daep_rate"] = wide["daep_students"] / wide["cum_enrollment"]

    return wide.sort_values(["school_year", "cdn"]).reset_index(drop=True)

if __name__ == "__main__":
    peims = load_peims()
    peims.to_parquet(DATA_MART / "peims_district_year.parquet", index=False)

    tapr = load_tapr()
    tapr.to_parquet(DATA_MART / "tapr_district_year.parquet", index=False)

    disc = load_discipline()
    disc.to_parquet(DATA_MART / "discipline_district_year.parquet", index=False)

    print(f"PEIMS: {len(peims)} rows | TAPR: {len(tapr)} rows | Discipline: {len(disc)} rows\n")
    preview = disc[disc["school_year"] == 2024][
        ["cdn", "cum_enrollment", "iss_rate", "oss_rate", "daep_rate", "all_disc_rate", "disc_masked_cells"]
    ].copy()
    for col in ["iss_rate", "oss_rate", "daep_rate", "all_disc_rate"]:
        preview[col] = preview[col].map(lambda x: f"{x:.1%}")
    print(preview.to_string(index=False))