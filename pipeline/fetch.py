"""
Step 1: Fetch abstracts from OpenAlex API for candidate papers.

Input:  nodes CSV (filtered by citation percentile)
Output: candidates_with_abstracts.csv
"""
import pandas as pd
import json
import time
import urllib.request
from pipeline.config import PipelineConfig


def reconstruct_abstract(inv_index: dict) -> str | None:
    """Reconstruct abstract from OpenAlex inverted index format."""
    if not inv_index:
        return None
    words = []
    for word, positions in inv_index.items():
        for pos in positions:
            words.append((pos, word))
    words.sort()
    return ' '.join(w for _, w in words)


def fetch_abstracts(cfg: PipelineConfig, resume: bool = True):
    """
    Load nodes CSV, filter by citation percentile, fetch missing abstracts
    from OpenAlex, and save enriched CSV.
    """
    print("=== Step 1: Fetch Abstracts ===")

    # Load and filter nodes
    print(f"Loading {cfg.nodes_csv}...")
    df = pd.read_csv(cfg.nodes_csv)
    total_nodes = len(df)

    if 'citation_normalized_percentile' in df.columns:
        df = df[df['citation_normalized_percentile'] >= cfg.citation_percentile_min].copy()
        print(f"  Filtered to {len(df)} papers (percentile >= {cfg.citation_percentile_min}) from {total_nodes}")
    else:
        print(f"  Warning: No citation_normalized_percentile column; using all {len(df)} papers")

    # Resume: load existing abstracts if available
    existing_abstracts = {}
    if resume and pd.io.common.file_exists(cfg.candidates_csv):
        try:
            existing = pd.read_csv(cfg.candidates_csv, usecols=['Id', 'abstract'])
            existing_abstracts = {
                row['Id']: row['abstract']
                for _, row in existing.iterrows()
                if pd.notna(row['abstract'])
            }
            print(f"  Loaded {len(existing_abstracts)} existing abstracts")
        except Exception:
            pass

    # Identify IDs needing abstract fetch
    if 'abstract' not in df.columns:
        df['abstract'] = None

    # Apply existing abstracts
    for idx, row in df.iterrows():
        pid = row['Id']
        if pid in existing_abstracts:
            df.at[idx, 'abstract'] = existing_abstracts[pid]

    missing_ids = df[df['abstract'].isna()]['Id'].tolist()
    print(f"  Need to fetch {len(missing_ids)} abstracts from OpenAlex")

    if not missing_ids:
        df.to_csv(cfg.candidates_csv, index=False)
        print(f"  Saved → {cfg.candidates_csv}")
        return df

    # Normalize IDs
    def to_openalex_url(pid):
        pid_str = str(pid)
        if pid_str.startswith('W'):
            return f"https://openalex.org/works/{pid_str}"
        return f"https://openalex.org/works/W{pid_str}"

    # Batch fetch
    fetched = {}
    batch_size = cfg.openalex_batch_size
    batches = [missing_ids[i:i+batch_size] for i in range(0, len(missing_ids), batch_size)]
    errors = 0
    t0 = time.time()

    for i, batch in enumerate(batches):
        oa_ids = '|'.join(to_openalex_url(pid) for pid in batch)
        url = (f"https://api.openalex.org/works?filter=openalex_id:{oa_ids}"
               f"&per_page={batch_size}&mailto={cfg.openalex_email}")

        try:
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read())
                for work in data.get('results', []):
                    oa_id = work['id'].split('/')[-1]
                    abstract = reconstruct_abstract(work.get('abstract_inverted_index'))
                    if abstract:
                        fetched[oa_id] = abstract
        except Exception as e:
            errors += 1
            if '429' in str(e):
                time.sleep(1)

        if (i + 1) % 200 == 0 or i == len(batches) - 1:
            elapsed = time.time() - t0
            print(f"  Batch {i+1}/{len(batches)} | {len(fetched)} fetched | {errors} errors | {elapsed:.0f}s")

        time.sleep(0.1)

    # Apply fetched abstracts
    for idx, row in df.iterrows():
        pid = str(row['Id'])
        if pid in fetched:
            df.at[idx, 'abstract'] = fetched[pid]

    df.to_csv(cfg.candidates_csv, index=False)
    has_abstract = df['abstract'].notna().sum()
    print(f"  Saved {len(df)} papers ({has_abstract} with abstracts) → {cfg.candidates_csv}")
    return df
