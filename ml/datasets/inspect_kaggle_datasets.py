from pathlib import Path
import pandas as pd

DATA_DIR = Path("ml/datasets/public")


def inspect_csv(path: Path) -> None:
    print("=" * 80)
    print(f"FILE: {path.name}")
    df = pd.read_csv(path, low_memory=False)
    print(f"Shape (rows, cols): {df.shape}")
    print(f"Columns ({len(df.columns)}): {list(df.columns)}")

    missing = df.isna().sum()
    missing_nonzero = missing[missing > 0]
    print("Missing values (non-zero columns):")
    if missing_nonzero.empty:
        print("  None")
    else:
        for col, cnt in missing_nonzero.items():
            pct = (cnt / len(df)) * 100 if len(df) else 0
            print(f"  - {col}: {cnt} ({pct:.1f}%)")

    lower_cols = {c.lower(): c for c in df.columns}
    for key in ["matchid", "match_id", "year", "stage", "stadium", "city", "attendance", "home team name", "away team name", "home_team", "away_team"]:
        if key in lower_cols:
            col = lower_cols[key]
            print(f"  [Field '{col}'] non-null: {df[col].notna().sum()}/{len(df)} | unique: {df[col].nunique(dropna=True)}")

    exact_dups = int(df.duplicated().sum())
    print(f"Exact duplicate rows: {exact_dups}")

    match_key_candidates = [
        c for c in df.columns
        if any(tok in c.lower() for tok in ["year", "date", "datetime", "home", "away", "stage", "matchid"])
    ]
    if len(match_key_candidates) >= 2:
        subset_cols = match_key_candidates[:4]
        key_dups = int(df.duplicated(subset=subset_cols).sum())
        print(f"Potential duplicate keys on {subset_cols}: {key_dups}")


def main() -> None:
    csv_files = sorted(DATA_DIR.rglob("*.csv"))
    if not csv_files:
        print(f"No CSV files found under {DATA_DIR.resolve()}. Download and extract Kaggle CSVs first.")
        return
    for csv_path in csv_files:
        inspect_csv(csv_path)


if __name__ == "__main__":
    main()
