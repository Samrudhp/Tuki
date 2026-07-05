"""
main.py — Thin entry point for the Evening Concierge CLI.

Usage:
    python main.py

Make sure you have:
  1. Copied .env.example → .env and filled in all values
  2. Installed dependencies:  pip install -r requirements.txt
  3. Set up each MCP server per the README
"""

from src.cli import main

if __name__ == "__main__":
    main()
