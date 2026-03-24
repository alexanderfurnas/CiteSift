"""
AutoLitReview Pipeline — Automated annotated bibliography generation
from OpenAlex citation network data.

Steps:
  0. crawl: Build citation graph from seed papers (2-hop)
  1. fetch-abstracts: Enrich nodes with abstracts from OpenAlex API
  2. filter: Keyword + structural filtering of candidates
  3. classify: LLM-based multi-section relevance scoring
  4. select: Deduplicated top-N selection per section
  5. bibliography: Generate annotated bibliography documents
"""
