from pathlib import Path
import pandas as pd

RAW_DIR = Path("ml/datasets/public")
OUT_DIR = Path("ml/datasets/processed")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def find_csv(filename: str) -> Path | None:
    matches = list(RAW_DIR.rglob(filename))
    return matches[0] if matches else None


def clean_worldcup_matches() -> None:
    path = find_csv("WorldCupMatches.csv")
    if not path:
        print("Skip (not found): WorldCupMatches.csv")
        return

    df = pd.read_csv(path, low_memory=False)
    before = len(df)
    df = df.dropna(how="all")

    key_cols = [c for c in ["Year", "Datetime", "Stage", "Home Team Name", "Away Team Name"] if c in df.columns]
    if "MatchID" in df.columns:
        df = df.drop_duplicates(subset=["MatchID"], keep="first")
    elif key_cols:
        df = df.drop_duplicates(subset=key_cols, keep="first")

    df = df.copy()
    df["data_origin"] = "kaggle_public_reference"
    out_file = OUT_DIR / "cleaned_worldcup_matches.csv"
    df.to_csv(out_file, index=False)
    print(f"WorldCupMatches ({path.parent.name}): {before} -> {len(df)} clean rows saved to {out_file}")


def clean_match_insights() -> None:
    path = find_csv("wc_all_matches.csv")
    if not path:
        print("Skip (not found): wc_all_matches.csv")
        return

    df = pd.read_csv(path, low_memory=False).dropna(how="all")
    dedup_cols = [c for c in ["year", "stage", "team1", "team2", "date"] if c in df.columns]
    before = len(df)
    if dedup_cols:
        df = df.drop_duplicates(subset=dedup_cols, keep="first")

    df = df.copy()
    df["data_origin"] = "kaggle_public_reference"
    out_file = OUT_DIR / "cleaned_wc_all_matches.csv"
    df.to_csv(out_file, index=False)
    print(f"wc_all_matches ({path.parent.name}): {before} -> {len(df)} clean rows saved to {out_file}")


def clean_editions_and_teams() -> None:
    ed_path = find_csv("wc_all_editions.csv")
    if ed_path:
        ed = pd.read_csv(ed_path, low_memory=False).dropna(how="all").drop_duplicates()
        ed["data_origin"] = "kaggle_public_reference"
        ed.to_csv(OUT_DIR / "cleaned_wc_all_editions.csv", index=False)
        print(f"wc_all_editions: {len(ed)} clean rows saved")

    tm_path = find_csv("wc_2026_teams.csv")
    if tm_path:
        tm = pd.read_csv(tm_path, low_memory=False).dropna(how="all").drop_duplicates()
        tm["data_origin"] = "kaggle_public_reference"
        tm.to_csv(OUT_DIR / "cleaned_wc_2026_teams.csv", index=False)
        print(f"wc_2026_teams: {len(tm)} clean rows saved")


if __name__ == "__main__":
    clean_worldcup_matches()
    clean_match_insights()
    clean_editions_and_teams()
