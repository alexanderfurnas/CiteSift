# Copilot Instructions — AutoLitReview

## Project Overview

This project uses **bibliometric citation network data** from [OpenAlex](https://openalex.org/) to support writing the book **"Science and Power: The Political Science of Science"** — a field-defining book on how political institutions structure epistemic power (who produces, vets, and deploys scientific knowledge) and how science in turn shapes political possibility.

The core workflow is:
1. **Filter** the citation network to find high-impact, structurally important papers (using centrality, k-coreness, citation percentile).
2. **Classify** those papers into chapters/sections of the book outline based on their content (title, topic, subfield).
3. **Populate** the outline document (`.docx`) with relevant references organized by chapter.

## Book Outline (in `.docx`)

The book follows the "life of knowledge" through epistemic infrastructure, organized into five parts:

### Part I – The New Terrain and the Framework
1. **Chapter 1. A New Age of Epistemic Power** — Six converging forces reshaping science & politics (Big Science, specialization, globalization, geopolitics/China, heightened stakes, polarization). Develops the concept of epistemic power: science as organizing reality for collective action.
2. **Chapter 2. Epistemic Infrastructure and the Life of Knowledge** — Defines epistemic infrastructure; lays out the four stages: Funding → Advisory/translation → Use/rhetoric → Evaluation/gatekeeping.

### Part II – How Institutions Allocate Scientific Power (Inside the State)
3. **Chapter 3. Who Funds What Science? Partisan Control and the State** — Partisan control and science funding across agencies (NSF, NIH, DoD, DOE, CDC, NASA) from 1980–2020. Competing visions of which science should structure policy.
4. **Chapter 4. Advisory Committees and the Architecture of Expertise** — Who counts as an "expert" in government; FACA data on composition, partisan shifts, and how advisory recommendations align with policy outputs.
5. **Chapter 5. Policy Knowledge: Think Tanks, Agencies, and Science-Based Expertise** — Think tanks and agencies as knowledge intermediaries; partisan segmentation of policy-knowledge networks; science-grounded documents as cross-cutting connective tissue.

### Part III – Elites, Publics, and the Social Life of Science
6. **Chapter 6. How Political Elites Talk About Science** — Political speech as performance of epistemic authority; tracking references to "science," "experts," "evidence" in Congressional speeches, hearings, platforms.
7. **Chapter 7. What Political Elites Believe About Science and Policy** — Elites' scientific beliefs, trust in institutions, and how epistemic attitudes predict deference to experts; survey data on political elites.
8. **Chapter 8. Science and the Public: The Social Contract of Knowledge** — Public investment in science and the distribution of benefits (patents, clinical guidelines, media); who enjoys the fruits of epistemic power.

### Part IV – Geopolitics and the Global Contest Over Knowledge
9. **Chapter 9. Science, Geopolitics, and Knowledge Sovereignty** — U.S.–China collaboration, knowledge sovereignty, nationality-based restrictions vs. targeted safeguards; survey experiments on collaboration evaluation.

### Part V – Rebuilding Epistemic Infrastructure
10. **Chapter 10. Diagnosing Failure Modes of Epistemic Infrastructure** — Synthesis of failure modes: over-politicization, partisan knowledge regimes, opaque advisory systems, blunt geopolitical restrictions, inequalities in who benefits.
11. **Chapter 11. Designing for Epistemic Resilience: Toward a New Social Contract of Science** — Principles for epistemic resilience: transparency, pluralism, robustness to partisan turnover, appropriate insulation, redundancy across knowledge channels.

## Data Files

- **`openalex_network_nodes_aug.csv`** (~1.2M rows): One row per paper. Key columns:
  - `Id`: OpenAlex work ID (e.g., `W2147001747`; some are numeric-only without `W` prefix)
  - `title`, `doi`, `journal`: Paper metadata (~173K nodes have titles; the rest are stub citation targets)
  - `cited_by_count`, `citation_normalized_percentile`: Impact metrics
  - `indegree`, `outdegree`, `Degree`, `eigencentrality`: Pre-computed network centrality
  - `primary_topic`, `subfield`, `domain`: OpenAlex subject classifications
  - `modularity_class`: Community detection label from Gephi
- **`openalex_network_edges.csv`** (~2.3M rows): Directed citation edges (`Source` → `Target`).
- **`gephi_network_metadata.csv`** (~1.2M rows): Supplementary metadata lookup (DOI, title, journal, topics) for nodes.

## Key Conventions

- The network is **directed** — edges go from citing paper to cited paper.
- ~59K nodes have `citation_normalized_percentile >= 0.95`; these are the most-cited papers and the primary candidates for inclusion in the review.
- Top subfields in the data: Sociology & Political Science, Political Science & IR, Economics, Strategy & Management, Education, AI, Cognitive Neuroscience, Social Psychology, Climate, Communication.
- The book will draw on a substantial bibliography. Use `citation_normalized_percentile` (which normalizes by publication year) as a **minimum threshold filter** — exclude papers below a reasonable percentile cutoff. Beyond that threshold, **topical fit is the primary selection criterion**: how well a paper supports the specific argument in each chapter. A paper that perfectly fits a chapter's point always beats a more-cited paper that is only tangentially relevant.
- When selecting papers, combine structural importance (centrality/k-core) with topical relevance (title + subfield + abstract matching to book chapters).

## OpenAlex API

Use the [OpenAlex API](https://docs.openalex.org/) to fetch abstracts and additional metadata not in the CSV files. Key endpoints:
- Single work: `https://api.openalex.org/works/<ID>` (e.g., `https://api.openalex.org/works/W2147001747`)
- Abstracts are returned as inverted indexes in `abstract_inverted_index`; reconstruct by sorting positions.
- Batch lookup: `https://api.openalex.org/works?filter=openalex_id:<ID1>|<ID2>|...` (up to 50 per request).
- Add `mailto=user@example.com` as a query parameter for polite pool (faster rate limits).
- No API key required; rate limit is ~10 req/s (polite pool) or ~1 req/s (default).

## Working with the Data

- These are large files. Use `pandas` with column selection (`usecols`) or chunked reading, or use `polars`/`duckdb` for better performance.
- For network analysis (k-core decomposition, community detection), use `networkx`. Load edges only; the full edge list fits in memory but takes ~30s.
- When prototyping, filter to high-percentile nodes first to reduce dataset size.
- Python 3 with `pandas`, `networkx`, and `openai` are available in the environment.
