"""Synthetic records only; no participant data."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "bin" / "swap_alleles.py"
HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ts1\ts2\ts3\n"


def swap(record, site="chr1\t100\tA>G|G>A\n"):
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "in.vcf").write_text(HEADER + record)
        (Path(tmp) / "sites.tsv").write_text("CHROM\tPOS\tALLELE_SWITCH\n" + site)
        subprocess.run([sys.executable, str(SCRIPT), "in.vcf", "sites.tsv", "out.vcf"],
                       cwd=tmp, check=True, capture_output=True)
        return (Path(tmp) / "out.vcf").read_text().splitlines()[-1].split("\t")


class SwapAlleles(unittest.TestCase):
    def test_genotypes_dosages_and_counts_follow_the_alleles(self):
        out = swap("chr1\t100\t.\tA\tG\t.\t.\tAC=3;AN=5;AF=0.75\tGT:DS:GP:AD\t"
                   "1|1:2:0,0.1,0.9:0,7\t0/1:0.9:0.1,0.9,0:4,3\t1:1:0,1:0,5\n")
        self.assertEqual(out[3:5], ["G", "A"])
        self.assertEqual(out[7], "AC=2;AN=5;AF=0.25;SWITCHED")
        self.assertEqual(out[9:], ["0|0:0:0.9,0.1,0:7,0", "1/0:1.1:0,0.9,0.1:3,4", "0:0:1,0:5,0"])

    def test_missing_values_stay_missing(self):
        out = swap("chr1\t100\t.\tA\tG\t.\t.\t.\tGT:DS\t./.:.\t.|1:.\t0|0:0\n")
        self.assertEqual(out[9:], ["./.:.", ".|0:.", "1|1:2"])

    def test_record_with_other_alleles_is_untouched(self):
        record = "chr1\t100\t.\tA\tT\t.\t.\t.\tGT\t0|1\t1|1\t0|0"
        self.assertEqual(swap(record + "\n"), record.split("\t"))


if __name__ == "__main__":
    unittest.main()
