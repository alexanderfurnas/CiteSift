# CiteSift

**Automated annotated bibliography generation from citation networks.**

CiteSift takes a set of seed papers, builds a citation graph via [OpenAlex](https://openalex.org/), and uses LLMs to classify and curate papers into sections of your outline — producing a ready-to-use annotated bibliography for each section.

It works for any scholarly writing project: book chapters, review article sections, dissertation chapters, grant proposal literature reviews, etc.

## How It Works

```
seeds.csv (your seed papers)
    ↓  citesift crawl
Citation graph (nodes + edges via 2-hop crawl)
    ↓  citesift fetch-abstracts
Papers enriched with abstracts
    ↓  citesift filter
Keyword + structural filtering
    ↓  citesift classify
LLM scores each paper against every section (0-10)
    ↓  citesift select
Top-N unique papers per section (deduplicated)
    ↓  citesift bibliography
Annotated bibliography markdown files
```

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Set your OpenAI API key

```bash
export OPENAI_API_KEY="sk-..."
```

### 3. Create your config

```bash
cp pipeline_config.example.yaml pipeline_config.yaml
```

Edit `pipeline_config.yaml` with your project name, outline sections, and data paths.

### 4. Prepare seed papers

Create a CSV with a `doi` column (or `openalex_id` column):

```csv
doi
10.1234/example.paper.1
10.5678/example.paper.2
```

### 5. Run the pipeline

```bash
# Run everything end-to-end
python pipeline.py run-all --config pipeline_config.yaml

# Or run individual steps
python pipeline.py crawl           -c pipeline_config.yaml
python pipeline.py fetch-abstracts -c pipeline_config.yaml
python pipeline.py filter          -c pipeline_config.yaml
python pipeline.py classify        -c pipeline_config.yaml
python pipeline.py select          -c pipeline_config.yaml
python pipeline.py bibliography    -c pipeline_config.yaml
```

## Pipeline Steps

### Step 0: `crawl`
Builds a citation graph from seed papers using the OpenAlex API. Performs a **2-hop crawl** in both directions (papers citing your seeds + papers cited by your seeds), then repeats from the discovered papers. Outputs a nodes CSV and edges CSV.

### Step 1: `fetch-abstracts`
Filters nodes by citation percentile and fetches abstracts from the OpenAlex API. Abstracts are reconstructed from OpenAlex's inverted index format. Supports resuming from partial progress.

### Step 2: `filter`
Applies keyword matching and structural filtering (k-core decomposition) to narrow the candidate pool. Keywords can be provided manually or auto-generated from your outline section descriptions.

### Step 3: `classify`
Uses an LLM (default: GPT-4o) to score every candidate paper's relevance (0–10) against each section of your outline. Runs asynchronously with configurable concurrency. Saves progress incrementally and supports resuming.

### Step 4: `select`
Selects the top N papers per section with deduplication — each paper is assigned to its highest-scoring section and counts against that section's quota only. Cross-references are flagged but don't consume slots.

### Step 5: `bibliography`
Generates one annotated bibliography markdown file per section. Includes:
- Paper metadata (title, journal, DOI, citation count, subfield)
- Relevance score and cross-reference flags
- Full abstract (fetched from OpenAlex)
- For papers without abstracts: synthesized descriptions from citation context

## Configuration

All settings live in a single YAML file. See [`pipeline_config.example.yaml`](pipeline_config.example.yaml) for a fully documented template.

### Key settings

| Setting | Description | Default |
|---------|-------------|---------|
| `outline.sections` | Your outline sections (number, title, description) | — |
| `data.seed_csv` | CSV with seed paper DOIs or OpenAlex IDs | `seeds.csv` |
| `classification.model` | OpenAI model for classification | `gpt-4o` |
| `selection.papers_per_section` | Target papers per section | `50` |
| `selection.deduplicate` | Each paper counts in only one section | `true` |
| `filtering.citation_percentile_min` | Minimum citation percentile | `0.80` |
| `filtering.auto_keywords` | Auto-generate keywords from section descriptions | `true` |
| `bibliography.synthesize_missing` | Infer abstracts from citation context | `true` |

### Outline sections

Sections are defined in the YAML config. They can represent anything — book chapters, article sections, thematic categories:

```yaml
outline:
  sections:
    - number: 1
      title: "Literature Review"
      description: >
        Prior work on X, Y, and Z. Key debates include...
    - number: 2
      title: "Methods"
      description: >
        Methodological approaches including...
```

## Data Sources

- **[OpenAlex](https://openalex.org/)**: Free, open citation data covering 250M+ works. No API key required; add your email for faster rate limits.
- **OpenAI API**: Used for classification and abstract synthesis. Requires an API key.

### Cost Estimates

| Model | ~35K papers | ~7K papers |
|-------|-------------|------------|
| gpt-4o | ~$30–35 | ~$7–10 |
| gpt-4o-mini | ~$1.50 | ~$0.50 |

## Requirements

- Python 3.10+
- `pandas >= 2.0`
- `openai >= 1.0`
- `pyyaml >= 6.0`

## Project Structure

```
pipeline.py                    # CLI entrypoint
pipeline_config.example.yaml   # Config template
requirements.txt               # Dependencies
pipeline/
  __init__.py
  config.py                    # Config loader, model pricing, prompt builder
  crawl.py                     # Step 0: Citation graph from seeds
  fetch.py                     # Step 1: Abstract fetching from OpenAlex
  filter.py                    # Step 2: Keyword + structural filtering
  classify.py                  # Step 3: LLM classification
  select.py                    # Step 4: Dedup selection
  bibliography.py              # Step 5: Annotated bibliography generation
```

## License

MIT
