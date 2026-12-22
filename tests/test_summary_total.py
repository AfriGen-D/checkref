"""Combined summary totals. Synthetic counts only. Needs bash and awk."""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

MAIN = Path(__file__).resolve().parents[1] / "main.nf"


def summarise(counts):
    """Run the CREATE_SUMMARY script on one summary per (name, reference, common)."""
    process = MAIN.read_text().split("process CREATE_SUMMARY {", 1)[1]
    script = process.split('"""')[1]
    names = [f"{name}_allele_switch_summary.txt" for name, _, _ in counts]
    script = re.sub(r"(?<!\\)\$\{summary_files\}", " ".join(names), script)
    script = re.sub(r"\\(.)", r"\1", script)  # Groovy string escapes
    with tempfile.TemporaryDirectory() as tmp:
        for name, (_, reference, common) in zip(names, counts):
            (Path(tmp) / name).write_text(
                f"Total variants in target VCF: {common}\n"
                f"Total variants in reference: {reference}\n"
                f"Total variants at common positions: {common}\n"
            )
        subprocess.run(["bash", "-ue", "-c", script], cwd=tmp, check=True)
        return (Path(tmp) / "all_chromosomes_summary.txt").read_text()


class SummaryTotals(unittest.TestCase):
    def test_reference_total_covers_every_chromosome(self):
        out = summarise([("chr1", 6, 2), ("chr2", 4, 3)])
        self.assertIn("Total variants in reference: 10\n", out)
        self.assertIn("Reference coverage: 5/10 (50.00%)", out)

    def test_one_chromosome_is_unchanged(self):
        out = summarise([("chr1", 6, 2)])
        self.assertIn("Total variants in reference: 6\n", out)


if __name__ == "__main__":
    unittest.main()
