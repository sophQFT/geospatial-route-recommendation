"""解説 Notebook を GitHub Pages 用の HTML（docs/index.html）に書き出す。コードは表示しない。

    uv run jupyter nbconvert --to notebook --execute --inplace notebooks/route_recommendation.ipynb
    uv run python scripts/build_docs.py
"""
import subprocess
import sys
from pathlib import Path

import nbformat

ROOT = Path(__file__).resolve().parents[1]
src = ROOT / "notebooks" / "route_recommendation.ipynb"
nb = nbformat.read(src, as_version=4)
nb.metadata["title"] = "鳥羽の経路推薦｜制約付き経路推薦アルゴリズムの解説"
tmp = ROOT / "docs" / "_page.ipynb"
nbformat.write(nb, tmp)
subprocess.run([sys.executable, "-m", "jupyter", "nbconvert", "--to", "html", "--no-input", "--no-prompt",
                "--output", "index", "--output-dir", str(ROOT / "docs"), str(tmp)], check=True)
tmp.unlink()
(ROOT / "docs" / ".nojekyll").write_text("", encoding="utf-8")
print("docs/index.html", round((ROOT / "docs" / "index.html").stat().st_size / 1e6, 2), "MB")
