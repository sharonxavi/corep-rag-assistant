"""Paths and settings shared by every module."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_PATH = ROOT / "data" / "source" / "c0100-template.xlsx"
INSTRUCTIONS_PATH = ROOT / "data" / "source" / "corep-own-funds-instructions.pdf"
RULES_PATH = ROOT / "data" / "rules.json"

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
