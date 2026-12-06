"""Generate a handwritten stroke PDF with the bundled library by default."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from plotnote.handwritten_pdf import main


if __name__ == '__main__':
    main()
