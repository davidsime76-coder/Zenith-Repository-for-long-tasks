"""Load and validate relevance_rules.yaml."""
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
DEFAULT_RULES_PATH = CONFIG_DIR / "relevance_rules.yaml"
EXAMPLE_RULES_PATH = CONFIG_DIR / "relevance_rules.example.yaml"


def load_rules(path: Path = DEFAULT_RULES_PATH) -> dict:
    if not path.exists():
        if EXAMPLE_RULES_PATH.exists():
            raise FileNotFoundError(
                f"{path} not found. Copy {EXAMPLE_RULES_PATH.name} to "
                f"{path.name} and edit it with your own keywords first."
            )
        raise FileNotFoundError(f"{path} not found and no example file to copy from.")

    with open(path) as f:
        rules = yaml.safe_load(f) or {}

    rules.setdefault("categories", {})
    rules.setdefault("prune", {}).setdefault("protect_categories", [])
    rules["prune"].setdefault("stale_after_days", 730)
    rules.setdefault("staleness", {}).setdefault("very_stale_after_days", 1460)
    return rules


def iter_keyword_groups(rules: dict):
    """Yield (category, subgroup_or_None, keywords, weight) for every tag group."""
    categories = rules.get("categories", {})

    for cat_name in ("partner", "funder"):
        group = categories.get(cat_name)
        if group:
            yield cat_name, None, group.get("keywords", []), group.get("weight", 1.0)

    for cat_name in ("industry", "custom", "reach_topics"):
        group = categories.get(cat_name, {})
        for sub_name, sub in (group or {}).items():
            yield cat_name, sub_name, sub.get("keywords", []), sub.get("weight", 1.0)
