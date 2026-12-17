"""Project-wide configuration. Change the model here and nowhere else."""

from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent

# Loads ANTHROPIC_API_KEY from .env into the environment; the anthropic SDK
# reads it from there. The key is never read or printed by project code.
load_dotenv(PROJECT_ROOT / ".env")

MODEL = "claude-sonnet-5-5"

DATA_DIR = PROJECT_ROOT / "data"
MESSAGES_DIR = DATA_DIR / "messages"
LABELS_PATH = DATA_DIR / "labels.json"
