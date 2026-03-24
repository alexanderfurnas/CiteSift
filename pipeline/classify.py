"""
Step 3: Classify papers against outline sections using an LLM.

Input:  filtered_candidates.csv
Output: classification_progress.json
"""
import pandas as pd
import json
import time
import os
import asyncio
from openai import AsyncOpenAI
from pipeline.config import PipelineConfig


async def classify_batch(client, cfg: PipelineConfig, papers: list[dict],
                         semaphore: asyncio.Semaphore):
    """Classify a batch of papers and return results + token counts."""
    system_prompt = cfg.build_system_prompt()
    trunc = cfg.abstract_truncation

    user_content = "Classify these papers and return JSON:\n\n"
    for p in papers:
        abstract = p.get('abstract', '') or ''
        if len(abstract) > trunc:
            abstract = abstract[:trunc] + "..."
        user_content += f"[{p['id']}] {p.get('title','?')} | {p.get('subfield','N/A')} | {abstract}\n\n"

    for attempt in range(cfg.retries):
        try:
            async with semaphore:
                resp = await asyncio.wait_for(
                    client.chat.completions.create(
                        model=cfg.model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_content}
                        ],
                        temperature=cfg.temperature,
                        max_tokens=cfg.max_tokens,
                        response_format={"type": "json_object"}
                    ),
                    timeout=cfg.timeout
                )
                result = json.loads(resp.choices[0].message.content)
                return (
                    result.get('papers', []),
                    resp.usage.prompt_tokens,
                    resp.usage.completion_tokens
                )
        except asyncio.TimeoutError:
            print(f"    Timeout on attempt {attempt+1}")
        except Exception as e:
            err = str(e)
            if '429' in err:
                wait_time = 2 ** (attempt + 1)
                print(f"    Rate limited, waiting {wait_time}s...")
                await asyncio.sleep(wait_time)
            else:
                print(f"    Error: {err[:120]}")
        if attempt < cfg.retries - 1:
            await asyncio.sleep(1)
    return [], 0, 0


async def classify_papers(cfg: PipelineConfig):
    """
    Classify all filtered candidates against outline sections.
    Saves progress incrementally to resume on interruption.
    """
    print("=== Step 3: Classify Papers ===")
    print(f"  Model: {cfg.model} | Batch: {cfg.batch_size} | Concurrency: {cfg.concurrency}")

    client = AsyncOpenAI()
    semaphore = asyncio.Semaphore(cfg.concurrency)

    df = pd.read_csv(cfg.filtered_csv)

    # Resume from progress
    if os.path.exists(cfg.progress_json) and os.path.getsize(cfg.progress_json) > 2:
        with open(cfg.progress_json) as f:
            all_results = json.load(f)
        classified_ids = {r['id'] for r in all_results}
        print(f"  Resuming: {len(all_results)} already classified")
    else:
        all_results = []
        classified_ids = set()

    papers = []
    for _, row in df.iterrows():
        pid = row['Id']
        if pid in classified_ids:
            continue
        papers.append({
            'id': pid,
            'title': row['title'] if pd.notna(row['title']) else 'Unknown',
            'abstract': row['abstract'] if pd.notna(row['abstract']) else None,
            'subfield': row['subfield'] if pd.notna(row.get('subfield')) else 'N/A'
        })

    batches = [papers[i:i+cfg.batch_size] for i in range(0, len(papers), cfg.batch_size)]
    total_batches = len(batches)
    print(f"  Classifying {len(papers)} papers in {total_batches} batches...")

    total_pt = total_ct = 0
    t0 = time.time()

    for wave_start in range(0, len(batches), cfg.wave_size):
        wave = batches[wave_start:wave_start + cfg.wave_size]
        tasks = [classify_batch(client, cfg, b, semaphore) for b in wave]
        results = await asyncio.gather(*tasks)

        for paper_results, pt, ct in results:
            all_results.extend(paper_results)
            total_pt += pt
            total_ct += ct

        with open(cfg.progress_json, 'w') as f:
            json.dump(all_results, f)

        batch_num = min(wave_start + cfg.wave_size, total_batches)
        elapsed = time.time() - t0
        cost = total_pt * cfg.input_cost_per_token + total_ct * cfg.output_cost_per_token
        rate = batch_num / elapsed if elapsed > 0 else 0
        eta = (total_batches - batch_num) / rate / 60 if rate > 0 else 0
        print(f"  {batch_num}/{total_batches} | {len(all_results)} classified | "
              f"${cost:.2f} | {elapsed:.0f}s | ETA {eta:.0f}min")

    cost = total_pt * cfg.input_cost_per_token + total_ct * cfg.output_cost_per_token
    print(f"\n  Done! {len(all_results)} papers | ${cost:.2f} | {time.time()-t0:.0f}s")

    # Summary
    num_sections = len(cfg.sections)
    sec_names = cfg.section_names()
    section_counts = {}
    for r in all_results:
        best = r.get('best', 0)
        section_counts[best] = section_counts.get(best, 0) + 1
    print("\n  Papers per best-fit section:")
    for s in sorted(section_counts):
        name = sec_names.get(s, "???")
        print(f"    S{s} ({name}): {section_counts[s]}")

    return all_results


def run_classify(cfg: PipelineConfig):
    """Sync wrapper for async classification."""
    return asyncio.run(classify_papers(cfg))
