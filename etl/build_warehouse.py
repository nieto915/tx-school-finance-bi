import pathlib
import re
import pandas as pd

# 1. Resolve project paths dynamically so the script works from any working directory
ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW_PEIMS = ROOT / "raw_data" / "peims"
DATA_MART = ROOT / "data_mart"
DATA_MART.mkdir(exist_ok=True)  # Create data_mart/ if it doesn't exist yet

# 2. Explicit 12-CDN allowlist: {6-digit CDN: (Display Name, Is_Charter)}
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

if __name__ == "__main__":
    peims = load_peims()
    out_path = DATA_MART / "peims_district_year.parquet"
    peims.to_parquet(out_path, index=False)

    print(f"Saved {len(peims)} rows -> {out_path}\n")
    preview = peims[peims["school_year"] == 2024][
        ["cdn", "district_name", "total_operating_spend", "instruction_share", "overhead_share"]
    ].copy()
    preview["total_operating_spend"] = preview["total_operating_spend"].map(lambda x: f"${x:,.0f}")
    preview["instruction_share"] = preview["instruction_share"].map(lambda x: f"{x:.1%}")
    preview["overhead_share"] = preview["overhead_share"].map(lambda x: f"{x:.1%}")
    print(preview.to_string(index=False))
 