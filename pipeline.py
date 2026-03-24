#!/usr/bin/env python3
"""
AutoLitReview Pipeline — CLI entrypoint.

Usage:
  python pipeline.py run-all          --config pipeline_config.yaml
  python pipeline.py fetch-abstracts  --config pipeline_config.yaml
  python pipeline.py filter           --config pipeline_config.yaml
  python pipeline.py classify         --config pipeline_config.yaml
  python pipeline.py select           --config pipeline_config.yaml
  python pipeline.py bibliography     --config pipeline_config.yaml

Requires: pandas, openai, pyyaml
"""
import argparse
import sys

from pipeline.config import load_config


def cmd_crawl(cfg):
    from pipeline.crawl import crawl_graph
    crawl_graph(cfg)


def cmd_fetch(cfg):
    from pipeline.fetch import fetch_abstracts
    fetch_abstracts(cfg)


def cmd_filter(cfg):
    from pipeline.filter import filter_candidates
    filter_candidates(cfg)


def cmd_classify(cfg):
    from pipeline.classify import run_classify
    run_classify(cfg)


def cmd_select(cfg):
    from pipeline.select import select_papers
    select_papers(cfg)


def cmd_bibliography(cfg):
    from pipeline.bibliography import run_bibliography
    run_bibliography(cfg)


def cmd_run_all(cfg):
    print(f"Running full pipeline for: {cfg.project_name}\n")
    cmd_crawl(cfg)
    print()
    cmd_fetch(cfg)
    print()
    cmd_filter(cfg)
    print()
    cmd_classify(cfg)
    print()
    cmd_select(cfg)
    print()
    cmd_bibliography(cfg)
    print(f"\n{'='*60}")
    print(f"Pipeline complete! Output in: {cfg.output_dir}/")
    print(f"  Bibliographies: {cfg.bib_dir}/")


COMMANDS = {
    'crawl': cmd_crawl,
    'fetch-abstracts': cmd_fetch,
    'filter': cmd_filter,
    'classify': cmd_classify,
    'select': cmd_select,
    'bibliography': cmd_bibliography,
    'run-all': cmd_run_all,
}


def main():
    parser = argparse.ArgumentParser(
        description='AutoLitReview Pipeline — Automated annotated bibliography generation',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Steps (in order):
  crawl             Build citation graph from seed papers (2-hop crawl)
  fetch-abstracts   Fetch paper abstracts from OpenAlex API
  filter            Keyword + structural filtering of candidates
  classify          LLM-based multi-section relevance scoring
  select            Deduplicated top-N selection per section
  bibliography      Generate annotated bibliography documents
  run-all           Execute all steps in sequence
        """
    )
    parser.add_argument('command', choices=COMMANDS.keys(),
                        help='Pipeline step to run')
    parser.add_argument('--config', '-c', required=True,
                        help='Path to YAML config file')

    args = parser.parse_args()

    try:
        cfg = load_config(args.config)
    except FileNotFoundError:
        print(f"Error: Config file not found: {args.config}")
        sys.exit(1)
    except Exception as e:
        print(f"Error loading config: {e}")
        sys.exit(1)

    COMMANDS[args.command](cfg)


if __name__ == '__main__':
    main()
