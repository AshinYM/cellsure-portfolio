"""시험이 `ai-data/analysis/` 안의 모듈을 `from contracts import ...`처럼 불러오게 경로를 잡는다."""
import sys
from pathlib import Path

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
if str(ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYSIS_DIR))
