"""Double-click launcher (no console window). Also used by 'Start with Windows'."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sentinel.__main__ import main

sys.exit(main())
