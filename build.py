"""Compatibility entry point. The course builder lives in portfolio/build.py."""
from pathlib import Path
import runpy,sys
p=Path(__file__).resolve().parent/'portfolio';sys.path.insert(0,str(p))
runpy.run_path(str(p/'build.py'),run_name='__main__')
