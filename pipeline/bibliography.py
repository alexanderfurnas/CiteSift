"""
Step 5: Generate annotated bibliography documents per outline section.

Input:  selected_papers.csv (+ optional OpenAlex API / edge data for missing abstracts)
Output: One markdown file per section in bib_dir/
"""
import pandas as pd
import json
import time
import asyncio
import urllib.request
from openai import AsyncOpenAI
from pipeline.config import PipelineConfig


async def synthesize_abstract(client, semaphore, paper_title: str,
                              citation_snippets: list[str]) -> str | None:
    """Use LLM to infer an abstract from how citing papers describe this work."""
    prompt = (
        "You are an academic research assistant. Given the title of a paper and "
        "excerpts from papers that cite it, write a brief synthetic abstract "
        "(3-5 sentences) describing what the paper likely argues or contributes.\n\n"
        "Be precise, scholarly, and hedged (use 'appears to,' 'is cited for,' etc.).\n\n"
        'Return JSON: {"synthetic_abstract": "..."}'
    )
    user_content = f'Paper: "{paper_title}"\n\nHow citing papers reference it:\n\n'
    for s in citation_snippets[:5]:
        user_content += f"- {s[:250]}\n"

    try:
        async with semaphore:
            resp = await asyncio.wait_for(
                client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": user_content}
                    ],
                    temperature=0.3, max_tokens=500,
                    response_format={"type": "json_object"}
                ),
                timeout=30
            )
            result = json.loads(resp.choices[0].message.content)
            return result.get('synthetic_abstract', '')
    except Exception:
        return None


def fetch_citation_contexts(missing_ids: list[str], cfg: PipelineConfig) -> dict[str, list[str]]:
    """Find how citing papers describe works missing abstracts."""
    contexts = {}

    # Try local edge data first
    try:
        edges = pd.read_csv(cfg.edges_csv, usecols=['Source', 'Target'])
        candidates = pd.read_csv(cfg.candidates_csv, usecols=['Id', 'title', 'abstract'])
        cand_lookup = candidates.set_index('Id')

        for pid in missing_ids:
            citers = edges[edges['Target'] == pid]['Source'].tolist()
            snippets = []
            for citer_id in citers[:15]:
                if citer_id in cand_lookup.index:
                    row = cand_lookup.loc[citer_id]
                    if pd.notna(row['abstract']):
                        title = str(row['title']) if pd.notna(row['title']) else ''
                        snippets.append(f'"{title}": {str(row["abstract"])[:200]}')
                if len(snippets) >= 5:
                    break
            if snippets:
                contexts[pid] = snippets
    except Exception:
        pass

    # For remaining, try OpenAlex cited_by API
    still_missing = [pid for pid in missing_ids if pid not in contexts]
    for pid in still_missing:
        oa_id = pid if str(pid).startswith('W') else f'W{pid}'
        url = (f"https://api.openalex.org/works?filter=cites:{oa_id}"
               f"&per_page=5&select=title,abstract_inverted_index"
               f"&mailto={cfg.openalex_email}")
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                data = json.loads(resp.read())
                snippets = []
                for work in data.get('results', []):
                    inv = work.get('abstract_inverted_index')
                    if inv:
                        words = sorted(
                            ((pos, w) for w, positions in inv.items() for pos in positions)
                        )
                        abstract = ' '.join(w for _, w in words)[:200]
                        snippets.append(f'"{work.get("title", "")}": {abstract}')
                if snippets:
                    contexts[pid] = snippets
            time.sleep(0.15)
        except Exception:
            pass

    return contexts


def fetch_missing_from_openalex(missing_ids: list[str], cfg: PipelineConfig) -> dict[str, str]:
    """Try to fetch abstracts directly from OpenAlex for papers missing them."""
    from pipeline.fetch import reconstruct_abstract

    fetched = {}
    batch_size = cfg.openalex_batch_size
    for i in range(0, len(missing_ids), batch_size):
        batch = missing_ids[i:i+batch_size]
        oa_ids = '|'.join(
            f"https://openalex.org/works/{pid if str(pid).startswith('W') else f'W{pid}'}"
            for pid in batch
        )
        url = (f"https://api.openalex.org/works?filter=openalex_id:{oa_ids}"
               f"&per_page={batch_size}&mailto={cfg.openalex_email}")
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                data = json.loads(resp.read())
                for work in data.get('results', []):
                    oa_id = work['id'].split('/')[-1]
                    abstract = reconstruct_abstract(work.get('abstract_inverted_index'))
                    if abstract:
                        fetched[oa_id] = abstract
        except Exception:
            pass
        time.sleep(0.2)
    return fetched


async def generate_bibliographies(cfg: PipelineConfig):
    """Generate annotated bibliography markdown files per section."""
    print("=== Step 5: Generate Bibliographies ===")

    df = pd.read_csv(cfg.selected_csv)
    sec_names = cfg.section_names()
    sec_descs = cfg.section_descriptions()

    # Identify papers missing abstracts
    all_primary = df[df['is_primary'] == True]
    missing_abs = all_primary[all_primary['abstract'].isna()]['Id'].unique().tolist()
    print(f"  {len(all_primary)} primary papers, {len(missing_abs)} missing abstracts")

    # Try to fetch missing abstracts from OpenAlex
    fetched_abstracts = {}
    if missing_abs and cfg.include_abstracts:
        print("  Fetching missing abstracts from OpenAlex...")
        fetched_abstracts = fetch_missing_from_openalex(missing_abs, cfg)
        print(f"    Recovered {len(fetched_abstracts)} from API")

    # Get citation contexts for still-missing
    synthetic_abstracts = {}
    if cfg.synthesize_missing:
        still_missing = [pid for pid in missing_abs if pid not in fetched_abstracts]
        if still_missing:
            print(f"  Finding citation contexts for {len(still_missing)} papers...")
            contexts = fetch_citation_contexts(still_missing, cfg)
            print(f"    Found contexts for {len(contexts)} papers")

            if contexts:
                print("  Synthesizing abstracts from citation contexts...")
                client = AsyncOpenAI()
                semaphore = asyncio.Semaphore(8)
                tasks = [
                    synthesize_abstract(client, semaphore, 
                                        df[df['Id'] == pid].iloc[0]['title'],
                                        snippets)
                    for pid, snippets in contexts.items()
                ]
                results = await asyncio.gather(*tasks)
                for (pid, _), result in zip(contexts.items(), results):
                    if result:
                        synthetic_abstracts[pid] = result
                print(f"    Synthesized {len(synthetic_abstracts)} abstracts")

    # Generate markdown per section
    for sec in cfg.sections:
        sec_df = df[df['section'] == sec.number]
        primary = sec_df[sec_df['is_primary'] == True].sort_values('section_score', ascending=False)
        cross_refs = sec_df[sec_df['is_primary'] == False].sort_values('section_score', ascending=False)

        md = f"# Section {sec.number}: {sec.title}\n\n"
        md += f"_{sec.description}_\n\n---\n\n"
        md += f"## Primary References ({len(primary)} papers)\n\n"

        def format_entry(row, show_cross_refs=True):
            pid = row['Id']
            title = row['title'] if pd.notna(row['title']) else 'Unknown'
            journal = row['journal'] if pd.notna(row['journal']) else 'N/A'
            doi = row['doi'] if pd.notna(row['doi']) else ''
            cited = int(row['cited_by_count']) if pd.notna(row['cited_by_count']) else 0
            subfield = row['subfield'] if pd.notna(row['subfield']) else 'N/A'
            score = row['section_score']
            also = row['also_relevant_sections'] if pd.notna(row['also_relevant_sections']) else ''
            reason = row['reason'] if pd.notna(row['reason']) else ''

            entry = f"### {title}\n"
            entry += f"- **Journal**: {journal} | **Cited by**: {cited} | **Subfield**: {subfield}\n"
            if doi:
                entry += f"- **DOI**: [{doi}]({doi})\n"
            entry += f"- **Relevance score**: {score}/10\n"
            if also and show_cross_refs:
                entry += f"- **Also relevant to sections**: {also}\n"

            # Best available abstract
            if pd.notna(row['abstract']):
                entry += f"\n> **Abstract**: {row['abstract']}\n"
            elif pid in fetched_abstracts:
                entry += f"\n> **Abstract**: {fetched_abstracts[pid]}\n"
            elif pid in synthetic_abstracts:
                entry += f"\n> **Abstract** *(synthesized from citation context)*: {synthetic_abstracts[pid]}\n"
            else:
                entry += f"\n> *No abstract available.* Classification rationale: {reason}\n"

            entry += "\n"
            return entry

        for _, row in primary.iterrows():
            md += format_entry(row)

        if len(cross_refs) > 0:
            md += f"---\n\n## Cross-References ({len(cross_refs)} papers)\n\n"
            md += "_These papers are primarily assigned to another section but are also relevant here._\n\n"
            for _, row in cross_refs.iterrows():
                md += format_entry(row, show_cross_refs=False)

        safe_name = (sec.title.replace(' ', '_').replace(':', '').replace(',', '')
                     .replace('?', '').replace("'", '')[:50])
        filename = f"{cfg.bib_dir}/section_{sec.number:02d}_{safe_name}.md"
        with open(filename, 'w') as f:
            f.write(md)

        abs_count = sum(
            1 for _, r in primary.iterrows()
            if pd.notna(r['abstract']) or r['Id'] in fetched_abstracts or r['Id'] in synthetic_abstracts
        )
        print(f"  S{sec.number:2d}: {len(primary)} primary + {len(cross_refs)} cross-refs | "
              f"{abs_count}/{len(primary)} abstracts → {filename}")

    print("\n  ✓ All bibliographies generated!")


def run_bibliography(cfg: PipelineConfig):
    """Sync wrapper for async bibliography generation."""
    asyncio.run(generate_bibliographies(cfg))
