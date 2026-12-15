"""So cặp có dấu / không dấu — giữ đường dẫn cũ, logic ở eval/paired_compare.py (dùng chung với VTDD).

    python eval/codau_vs_khongdau/compare.py eval/codau_vs_khongdau/results/<run>.json [--markdown]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paired_compare import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
