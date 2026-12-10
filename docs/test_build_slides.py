import hashlib
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pptx import Presentation


class DeckTest(unittest.TestCase):
    def test_regeneration_from_another_directory_matches_committed_deck(self):
        docs = Path(__file__).resolve().parent
        filename = "techsummit-demo.pptx"
        with TemporaryDirectory() as tmp:
            checkout = Path(tmp) / "docs"
            checkout.mkdir()
            script = shutil.copy(docs / "build_slides.py", checkout)
            subprocess.run([sys.executable, script], cwd=tmp, check=True)

            generated = checkout / filename
            self.assertEqual(len(Presentation(generated).slides), 6)
            self.assertEqual(
                hashlib.sha256(generated.read_bytes()).hexdigest(),
                hashlib.sha256((docs / filename).read_bytes()).hexdigest(),
            )
