#!/usr/bin/env python
"""Command-line entry point for the reusable PDF transcription toolkit."""
import os
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pdfscore.cli import main
else:
    from .cli import main

raise SystemExit(main())
