"""The desktop app: the full version of Inkling in a window of its own."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# .env, the documents and the built page are all found from here.
os.chdir(ROOT)

# The window has one space, the one with the documents already added, whatever .env says.
os.environ["WEB_VERSION"] = "false"
os.environ["SEPARATE_SPACES"] = "false"
