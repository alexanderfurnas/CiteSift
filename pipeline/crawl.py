"""
Step 0: Build citation graph from seed papers via 2-hop crawl of OpenAlex.

Input:  CSV with DOIs (column "doi") or OpenAlex IDs (column "openalex_id")
Output: nodes CSV (Id, title, doi, cited_by_count, etc.) + edges CSV (Source, Target)

Crawls both inbound (papers citing seeds) and outbound (papers cited by seeds)
citations, then repeats for hop 2.
"""
import pandas as pd
import json
import time
import csv
import os
import urllib.request
import urllib.parse
from pipeline.config import PipelineConfig


def _api_get(url: str, timeout: int = 30) -> dict | None:
    """Make a GET request to the OpenAlex API."""
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except Exception as e:
        if '429' in str(e):
            time.sleep(2)
            try:
                req = urllib.request.Request(url)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read())
            except Exception:
                pass
        return None


def _resolve_dois_to_openalex(dois: list[str], email: str) -> dict[str, dict]:
    """Resolve DOIs to OpenAlex work objects. Returns {openalex_id: work_dict}."""
    results = {}
    batch_size = 50
    for i in range(0, len(dois), batch_size):
        batch = dois[i:i+batch_size]
        doi_filter = '|'.join(f"https://doi.org/{d.strip()}" for d in batch)
        url = (f"https://api.openalex.org/works?filter=doi:{urllib.parse.quote(doi_filter, safe='|:/')}"
               f"&per_page={batch_size}&mailto={email}")
        data = _api_get(url)
        if data:
            for work in data.get('results', []):
                oa_id = work['id'].split('/')[-1]
                results[oa_id] = work
        time.sleep(0.15)
    return results


def _get_outbound_citations(oa_id: str, email: str) -> list[str]:
    """Get works cited BY this paper (outbound / referenced_works)."""
    url = (f"https://api.openalex.org/works/{oa_id}"
           f"?select=id,referenced_works&mailto={email}")
    data = _api_get(url)
    if data and 'referenced_works' in data:
        return [ref.split('/')[-1] for ref in data['referenced_works']]
    return []


def _get_inbound_citations(oa_id: str, email: str, max_pages: int = 5) -> list[str]:
    """Get works that CITE this paper (inbound). Paginate up to max_pages."""
    all_citing = []
    cursor = '*'
    for page in range(max_pages):
        url = (f"https://api.openalex.org/works?filter=cites:{oa_id}"
               f"&select=id&per_page=200&cursor={cursor}&mailto={email}")
        data = _api_get(url)
        if not data or 'results' not in data:
            break
        for work in data['results']:
            all_citing.append(work['id'].split('/')[-1])
        cursor = data.get('meta', {}).get('next_cursor')
        if not cursor:
            break
        time.sleep(0.12)
    return all_citing


def _fetch_minimal_metadata(oa_ids: list[str], email: str) -> list[dict]:
    """Fetch minimal metadata for a batch of OpenAlex IDs."""
    results = []
    batch_size = 50
    for i in range(0, len(oa_ids), batch_size):
        batch = oa_ids[i:i+batch_size]
        id_filter = '|'.join(f"https://openalex.org/works/{wid}" for wid in batch)
        url = (f"https://api.openalex.org/works?filter=openalex_id:{id_filter}"
               f"&select=id,doi,title,cited_by_count,publication_year,"
               f"primary_topic,type"
               f"&per_page={batch_size}&mailto={email}")
        data = _api_get(url)
        if data:
            for work in data.get('results', []):
                oa_id = work['id'].split('/')[-1]
                topic = work.get('primary_topic') or {}
                results.append({
                    'Id': oa_id,
                    'doi': work.get('doi', ''),
                    'title': work.get('title', ''),
                    'cited_by_count': work.get('cited_by_count', 0),
                    'publication_year': work.get('publication_year', ''),
                    'primary_topic': topic.get('display_name', ''),
                    'subfield': topic.get('subfield', {}).get('display_name', ''),
                    'domain': topic.get('domain', {}).get('display_name', ''),
                })
        time.sleep(0.12)

        if (i // batch_size + 1) % 50 == 0:
            print(f"    Metadata: {min(i+batch_size, len(oa_ids))}/{len(oa_ids)}")

    return results


def crawl_graph(cfg: PipelineConfig):
    """
    Build a citation graph from seed papers via 2-hop crawl.

    Reads seed DOIs from the CSV specified in cfg, crawls OpenAlex for
    inbound and outbound citations (2 hops), and writes nodes + edges CSVs.
    """
    print("=== Step 0: Crawl Citation Graph ===")

    seed_csv = cfg.seed_csv
    email = cfg.openalex_email

    # Read seed DOIs
    seed_df = pd.read_csv(seed_csv)
    if 'doi' in seed_df.columns:
        dois = seed_df['doi'].dropna().tolist()
        print(f"  Loaded {len(dois)} seed DOIs from {seed_csv}")
        print("  Resolving DOIs to OpenAlex IDs...")
        seed_works = _resolve_dois_to_openalex(dois, email)
        seed_ids = list(seed_works.keys())
        print(f"  Resolved {len(seed_ids)} seed papers")
    elif 'openalex_id' in seed_df.columns:
        seed_ids = seed_df['openalex_id'].dropna().tolist()
        seed_ids = [sid.split('/')[-1] if '/' in str(sid) else str(sid) for sid in seed_ids]
        print(f"  Loaded {len(seed_ids)} seed OpenAlex IDs from {seed_csv}")
    else:
        raise ValueError(f"Seed CSV must have a 'doi' or 'openalex_id' column. Found: {seed_df.columns.tolist()}")

    # Track all edges and discovered nodes
    edges = set()       # (source, target) = source cites target
    all_nodes = set(seed_ids)

    def crawl_hop(source_ids: list[str], hop_label: str) -> set:
        """Crawl one hop from a set of source IDs. Returns newly discovered IDs."""
        new_ids = set()
        total = len(source_ids)

        for i, sid in enumerate(source_ids):
            # Outbound: papers cited by sid
            outbound = _get_outbound_citations(sid, email)
            for target in outbound:
                edges.add((sid, target))
                if target not in all_nodes:
                    new_ids.add(target)

            # Inbound: papers that cite sid
            inbound = _get_inbound_citations(sid, email, max_pages=5)
            for source in inbound:
                edges.add((source, sid))
                if source not in all_nodes:
                    new_ids.add(source)

            if (i + 1) % 10 == 0 or i == total - 1:
                print(f"    {hop_label}: {i+1}/{total} papers crawled | "
                      f"{len(edges)} edges | {len(new_ids)} new nodes")
            time.sleep(0.1)

        return new_ids

    # Hop 1: crawl from seeds
    print(f"\n  Hop 1: Crawling from {len(seed_ids)} seed papers...")
    hop1_new = crawl_hop(seed_ids, "Hop 1")
    all_nodes.update(hop1_new)
    print(f"  Hop 1 complete: {len(hop1_new)} new nodes, {len(edges)} edges total")

    # Hop 2: crawl from hop-1 discoveries
    hop1_list = list(hop1_new)
    print(f"\n  Hop 2: Crawling from {len(hop1_list)} hop-1 papers...")
    print(f"  (This may take a while for large networks)")
    hop2_new = crawl_hop(hop1_list, "Hop 2")
    all_nodes.update(hop2_new)
    print(f"  Hop 2 complete: {len(hop2_new)} new nodes, {len(edges)} edges total")

    print(f"\n  Graph summary: {len(all_nodes)} nodes, {len(edges)} edges")

    # Write edges CSV
    edges_path = cfg.edges_csv
    print(f"  Writing edges → {edges_path}")
    with open(edges_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['Source', 'Target'])
        for source, target in edges:
            writer.writerow([source, target])

    # Fetch minimal metadata for all nodes
    print(f"\n  Fetching metadata for {len(all_nodes)} nodes...")
    node_list = list(all_nodes)
    metadata = _fetch_minimal_metadata(node_list, email)

    # Create nodes DataFrame with metadata where available
    meta_dict = {m['Id']: m for m in metadata}
    node_rows = []
    for nid in all_nodes:
        if nid in meta_dict:
            row = meta_dict[nid]
            row['is_seed'] = nid in set(seed_ids)
        else:
            row = {'Id': nid, 'is_seed': nid in set(seed_ids)}
        node_rows.append(row)

    nodes_df = pd.DataFrame(node_rows)

    # Compute basic network metrics
    print("  Computing network metrics...")
    from collections import Counter
    indegree = Counter(t for _, t in edges)
    outdegree = Counter(s for s, _ in edges)
    nodes_df['indegree'] = nodes_df['Id'].map(lambda x: indegree.get(x, 0))
    nodes_df['outdegree'] = nodes_df['Id'].map(lambda x: outdegree.get(x, 0))
    nodes_df['Degree'] = nodes_df['indegree'] + nodes_df['outdegree']

    # Compute citation_normalized_percentile from cited_by_count
    if 'cited_by_count' in nodes_df.columns:
        nodes_df['citation_normalized_percentile'] = (
            nodes_df['cited_by_count'].rank(pct=True, method='average')
        )

    nodes_path = cfg.nodes_csv
    print(f"  Writing nodes → {nodes_path}")
    nodes_df.to_csv(nodes_path, index=False)

    print(f"\n  ✓ Graph built: {len(nodes_df)} nodes, {len(edges)} edges")
    print(f"    Seeds: {nodes_df['is_seed'].sum()}")
    print(f"    With titles: {nodes_df['title'].notna().sum() if 'title' in nodes_df.columns else 'N/A'}")
    return nodes_df
