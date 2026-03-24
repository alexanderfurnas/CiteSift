"""
Step 4: Select top papers per section with deduplication.

Input:  classification_progress.json + filtered_candidates.csv
Output: selected_papers.csv
"""
import pandas as pd
import json
from pipeline.config import PipelineConfig


def select_papers(cfg: PipelineConfig):
    """
    Select top N unique papers per section. Papers are assigned to their
    highest-scoring section first; if already claimed, they appear as
    cross-references but don't count against the quota.
    """
    print("=== Step 4: Select Papers ===")

    with open(cfg.progress_json) as f:
        results = json.load(f)

    meta = pd.read_csv(cfg.filtered_csv).set_index('Id')
    num_sections = len(cfg.sections)
    sec_names = cfg.section_names()

    # Build per-paper records
    papers = []
    for r in results:
        scores = r.get('scores', [])
        if len(scores) != num_sections:
            continue
        pid = r['id']
        m = meta.loc[pid] if pid in meta.index else None

        def get_meta(col, default=''):
            if m is not None and col in meta.columns and pd.notna(m[col]):
                return m[col]
            return default

        papers.append({
            'id': pid,
            'scores': scores,
            'best': r.get('best', 0),
            'reason': r.get('reason', ''),
            'title': get_meta('title', 'Unknown'),
            'doi': get_meta('doi'),
            'journal': get_meta('journal'),
            'cited_by_count': get_meta('cited_by_count', 0),
            'citation_normalized_percentile': get_meta('citation_normalized_percentile', 0),
            'subfield': get_meta('subfield'),
            'primary_topic': get_meta('primary_topic'),
            'kcore': get_meta('kcore', 0),
            'pagerank': get_meta('pagerank', 0),
            'abstract': get_meta('abstract'),
        })

    claimed = set()
    all_rows = []

    for sec in cfg.sections:
        sec_idx = sec.number - 1

        ranked = sorted(papers, key=lambda p: (
            p['scores'][sec_idx],
            p['kcore'],
            p['pagerank']
        ), reverse=True)

        count = 0
        for p in ranked:
            if p['scores'][sec_idx] < cfg.min_score:
                break

            is_primary = p['id'] not in claimed
            if count >= cfg.papers_per_section:
                continue

            also_relevant = [
                s.number for s in cfg.sections
                if s.number != sec.number and p['scores'][s.number - 1] >= 6
            ]

            if is_primary and cfg.deduplicate:
                claimed.add(p['id'])
                count += 1
            elif not cfg.deduplicate:
                count += 1

            all_rows.append({
                'section': sec.number,
                'section_name': sec.title,
                'is_primary': is_primary,
                'Id': p['id'],
                'title': p['title'],
                'doi': p['doi'],
                'journal': p['journal'],
                'cited_by_count': p['cited_by_count'],
                'citation_normalized_percentile': p['citation_normalized_percentile'],
                'subfield': p['subfield'],
                'section_score': p['scores'][sec_idx],
                'all_scores': str(p['scores']),
                'also_relevant_sections': str(also_relevant) if also_relevant else '',
                'reason': p['reason'],
                'kcore': p['kcore'],
                'pagerank': p['pagerank'],
                'abstract': p['abstract'],
            })

    df_out = pd.DataFrame(all_rows)

    print("\n  Selection Summary:")
    for sec in cfg.sections:
        sec_df = df_out[df_out['section'] == sec.number]
        primary = sec_df[sec_df['is_primary'] == True]
        also = sec_df[sec_df['is_primary'] == False]
        print(f"  S{sec.number:2d} {sec.title[:50]:50s}  primary: {len(primary):3d}  cross-ref: {len(also):3d}")

    total_primary = len(df_out[df_out['is_primary'] == True])
    print(f"\n  Total unique primary papers: {total_primary}")

    df_out.to_csv(cfg.selected_csv, index=False)
    print(f"  Saved → {cfg.selected_csv}")
    return df_out
