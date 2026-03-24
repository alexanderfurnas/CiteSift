"""
Step 2: Filter candidates by keyword relevance and structural importance.

Input:  candidates_with_abstracts.csv
Output: filtered_candidates.csv
"""
import pandas as pd
import re
from pipeline.config import PipelineConfig


# Default broad keywords for science-politics topics
DEFAULT_KEYWORDS = [
    r'epistemic', r'science.{0,5}politic', r'politic.{0,5}science', r'scientific authority',
    r'science.{0,5}power', r'knowledge.{0,5}power', r'expertise.{0,15}democra',
    r'co.?production', r'epistemic communit', r'scientific governance',
    r'science.{0,5}democra', r'technocra', r'science policy', r'science.{0,5}state',
    r'science funding', r'research funding', r'r\s*&\s*d\s+(fund|spend|polic|budget)',
    r'advisory committee', r'expert.{0,10}(panel|committee|adviso|advic)',
    r'science advic', r'regulatory.{0,10}science',
    r'think tank', r'policy.{0,10}(knowledge|research|analysis)',
    r'knowledge.{0,10}(intermediar|broker|regime)', r'evidence.{0,10}(polic|based)',
    r'political.{0,10}(speech|rhetoric|discourse)',
    r'(trust|distrust|mistrust).{0,10}(science|expert|institution)',
    r'polariz.{0,15}(science|expert|knowledge)',
    r'public.{0,10}(understanding|engagement|perception).{0,10}science',
    r'(geopolit|knowledge sovereign)',
    r'international.{0,10}(collaborat|cooperat).{0,15}(science|research)',
    r'reproducib', r'replication crisis', r'open science',
    r'science.{0,5}technology.{0,5}(studies|society)',
    r'sociology.{0,10}(science|knowledge)',
    r'(peer review|publication bias|scientific misconduct)',
    r'climate.{0,10}(politic|polic|denial|skepti|governance)',
    r'pandemic.{0,10}(politic|polic|governance|trust)',
]


def generate_keywords_from_sections(cfg: PipelineConfig) -> list[str]:
    """Extract key phrases from section descriptions and convert to regex patterns."""
    import re as _re
    keywords = set()
    for sec in cfg.sections:
        desc = sec.description.lower()
        # Extract multi-word phrases (2-3 words) that seem like searchable concepts
        # Simple heuristic: noun phrases and key terms
        terms = _re.findall(r'[a-z]+(?:\s+[a-z]+){1,2}', desc)
        for term in terms:
            # Skip very common phrases
            if len(term) > 8 and term not in ('and the', 'of the', 'in the', 'how do', 'how does'):
                pattern = term.replace(' ', '.{0,5}')
                keywords.add(pattern)
    return list(keywords)


def filter_candidates(cfg: PipelineConfig):
    """
    Apply keyword + structural filtering to produce a focused candidate set.
    """
    print("=== Step 2: Filter Candidates ===")

    df = pd.read_csv(cfg.candidates_csv)
    print(f"  Loaded {len(df)} candidates ({df['abstract'].notna().sum()} with abstracts)")

    # Build searchable text
    text_cols = ['title', 'abstract', 'subfield', 'primary_topic']
    available_cols = [c for c in text_cols if c in df.columns]
    df['search_text'] = df[available_cols].fillna('').astype(str).agg(' '.join, axis=1).str.lower()

    # Determine keywords
    keywords = cfg.keywords if cfg.keywords else DEFAULT_KEYWORDS
    if cfg.auto_keywords and cfg.sections:
        auto = generate_keywords_from_sections(cfg)
        keywords = list(set(keywords + auto))
        print(f"  Using {len(keywords)} keywords ({len(auto)} auto-generated from sections)")
    else:
        print(f"  Using {len(keywords)} keywords")

    pattern = '|'.join(keywords)
    df['keyword_matches'] = df['search_text'].apply(
        lambda x: len(re.findall(pattern, x)) if isinstance(x, str) else 0
    )

    keyword_mask = df['keyword_matches'] > 0

    # Structural filter
    structural_mask = pd.Series(False, index=df.index)
    if 'kcore' in df.columns and cfg.relevant_subfields:
        structural_mask = (
            (df['kcore'] >= cfg.kcore_threshold) &
            (df['subfield'].isin(cfg.relevant_subfields))
        )
        print(f"  Structural filter: k-core >= {cfg.kcore_threshold} in {len(cfg.relevant_subfields)} subfields")

    filtered = df[keyword_mask | structural_mask].copy()
    filtered.drop(columns=['search_text'], inplace=True)

    filtered.to_csv(cfg.filtered_csv, index=False)
    print(f"  Filtered to {len(filtered)} candidates → {cfg.filtered_csv}")
    print(f"    Keyword matches: {keyword_mask.sum()} | Structural: {structural_mask.sum()}")
    return filtered
