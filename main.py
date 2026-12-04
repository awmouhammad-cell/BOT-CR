"""Launch AXIOM: python main.py [--no-splash] [--test-source] [--debug] [--diagnose] [--capture-test]"""

import sys

from axiom.app import main

if __name__ == "__main__":
    sys.exit(main())
