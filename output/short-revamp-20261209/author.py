# Initial editorial drafts are preserved in the final per-video manifest.json files.
# Rebuild the review packaging from those verified inputs; rendering uses player.js.
from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).with_name("package.py")),run_name="__main__")
