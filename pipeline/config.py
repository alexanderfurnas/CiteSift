"""
Configuration loader and validation for the AutoLitReview pipeline.
"""
import yaml
import os
from dataclasses import dataclass, field
from typing import Optional


# Pricing per 1M tokens (input, output) by model name
MODEL_PRICING = {
    "gpt-4o":       (2.50, 10.00),
    "gpt-4o-mini":  (0.15, 0.60),
    "gpt-4.1":      (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4-turbo":  (10.00, 30.00),
    "o4-mini":      (1.10, 4.40),
}


@dataclass
class SectionDef:
    """A section of the outline (book chapter, article section, etc.)."""
    number: int
    title: str
    description: str


@dataclass
class PipelineConfig:
    # Project
    project_name: str = "Untitled Project"
    output_dir: str = "output"

    # Data files
    seed_csv: str = "seeds.csv"
    nodes_csv: str = "openalex_network_nodes_aug.csv"
    edges_csv: str = "openalex_network_edges.csv"
    metadata_csv: str = "gephi_network_metadata.csv"

    # OpenAlex API
    openalex_email: str = "research@example.com"
    openalex_batch_size: int = 50

    # Outline (sections can be book chapters, article sections, etc.)
    sections: list[SectionDef] = field(default_factory=list)

    # Filtering
    citation_percentile_min: float = 0.80
    kcore_threshold: int = 10
    keywords: list[str] = field(default_factory=list)
    auto_keywords: bool = True  # generate keywords from section descriptions
    relevant_subfields: list[str] = field(default_factory=list)

    # Classification
    model: str = "gpt-4o"
    temperature: float = 0.1
    max_tokens: int = 4000
    batch_size: int = 10
    concurrency: int = 10
    wave_size: int = 50
    abstract_truncation: int = 500
    timeout: int = 90
    retries: int = 3

    # Selection
    papers_per_section: int = 50
    min_score: int = 5
    deduplicate: bool = True

    # Bibliography
    include_abstracts: bool = True
    synthesize_missing: bool = True
    bib_format: str = "markdown"

    # Derived paths (set in __post_init__)
    candidates_csv: str = ""
    filtered_csv: str = ""
    progress_json: str = ""
    selected_csv: str = ""
    bib_dir: str = ""

    def __post_init__(self):
        os.makedirs(self.output_dir, exist_ok=True)
        if not self.candidates_csv:
            self.candidates_csv = os.path.join(self.output_dir, "candidates_with_abstracts.csv")
        if not self.filtered_csv:
            self.filtered_csv = os.path.join(self.output_dir, "filtered_candidates.csv")
        if not self.progress_json:
            self.progress_json = os.path.join(self.output_dir, "classification_progress.json")
        if not self.selected_csv:
            self.selected_csv = os.path.join(self.output_dir, "selected_papers.csv")
        if not self.bib_dir:
            self.bib_dir = os.path.join(self.output_dir, "annotated_bibliographies")
        os.makedirs(self.bib_dir, exist_ok=True)

    @property
    def input_cost_per_token(self) -> float:
        pricing = MODEL_PRICING.get(self.model, (2.50, 10.00))
        return pricing[0] / 1e6

    @property
    def output_cost_per_token(self) -> float:
        pricing = MODEL_PRICING.get(self.model, (2.50, 10.00))
        return pricing[1] / 1e6

    def section_names(self) -> dict[int, str]:
        return {s.number: s.title for s in self.sections}

    def section_descriptions(self) -> dict[int, str]:
        return {s.number: s.description for s in self.sections}

    def build_system_prompt(self) -> str:
        """Build the classification system prompt from section definitions."""
        header = (
            f'You are classifying academic papers for "{self.project_name}."\n\n'
            f'Score each paper\'s relevance (0-10) to EACH of these {len(self.sections)} sections:\n\n'
        )
        section_text = ""
        for sec in self.sections:
            section_text += f"S{sec.number} — {sec.title}\n{sec.description}\n\n"

        score_fields = ",".join(f"s{sec.number}" for sec in self.sections)
        footer = (
            '0 = completely irrelevant, 10 = perfect fit.\n\n'
            f'Return a JSON object: {{"papers": [{{"id":"...", '
            f'"scores":[{score_fields}], "best":N, "reason":"≤15 words"}}]}}\n'
            'where "best" is the 1-indexed section number with the highest score.'
        )
        return header + section_text + footer


def load_config(path: str) -> PipelineConfig:
    """Load pipeline config from a YAML file."""
    with open(path) as f:
        raw = yaml.safe_load(f)

    sections = []
    for sec in raw.get("outline", {}).get("sections", []):
        sections.append(SectionDef(
            number=sec["number"],
            title=sec["title"],
            description=sec["description"],
        ))

    project = raw.get("project", {})
    data = raw.get("data", {})
    api = raw.get("openalex", {})
    filt = raw.get("filtering", {})
    cls = raw.get("classification", {})
    sel = raw.get("selection", {})
    bib = raw.get("bibliography", {})
    paths = raw.get("paths", {})

    return PipelineConfig(
        project_name=project.get("name", "Untitled Project"),
        output_dir=project.get("output_dir", "output"),
        seed_csv=data.get("seed_csv", "seeds.csv"),
        nodes_csv=data.get("nodes_csv", "openalex_network_nodes_aug.csv"),
        edges_csv=data.get("edges_csv", "openalex_network_edges.csv"),
        metadata_csv=data.get("metadata_csv", "gephi_network_metadata.csv"),
        openalex_email=api.get("email", "research@example.com"),
        openalex_batch_size=api.get("batch_size", 50),
        sections=sections,
        citation_percentile_min=filt.get("citation_percentile_min", 0.80),
        kcore_threshold=filt.get("kcore_threshold", 10),
        keywords=filt.get("keywords", []),
        auto_keywords=filt.get("auto_keywords", True),
        relevant_subfields=filt.get("relevant_subfields", []),
        model=cls.get("model", "gpt-4o"),
        temperature=cls.get("temperature", 0.1),
        max_tokens=cls.get("max_tokens", 4000),
        batch_size=cls.get("batch_size", 10),
        concurrency=cls.get("concurrency", 10),
        wave_size=cls.get("wave_size", 50),
        abstract_truncation=cls.get("abstract_truncation", 500),
        timeout=cls.get("timeout", 90),
        retries=cls.get("retries", 3),
        papers_per_section=sel.get("papers_per_section", 50),
        min_score=sel.get("min_score", 5),
        deduplicate=sel.get("deduplicate", True),
        include_abstracts=bib.get("include_abstracts", True),
        synthesize_missing=bib.get("synthesize_missing", True),
        bib_format=bib.get("format", "markdown"),
        candidates_csv=paths.get("candidates_csv", ""),
        filtered_csv=paths.get("filtered_csv", ""),
        progress_json=paths.get("progress_json", ""),
        selected_csv=paths.get("selected_csv", ""),
        bib_dir=paths.get("bib_dir", ""),
    )
