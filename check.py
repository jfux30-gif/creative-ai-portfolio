from pathlib import Path
from scripts.check_portfolio import check
root=Path(__file__).resolve().parent
check(root)
check(root/'dist')
