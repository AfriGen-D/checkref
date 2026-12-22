"""Records that share a position. Synthetic records only; no participant data. Needs bcftools."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "bin"
HEADER = (
    "##fileformat=VCFv4.2\n##reference=GRCh37\n##contig=<ID=chr1>\n"
    '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ts1\n"
)


def vcf(*records):
    return HEADER + "".join(
        f"chr1\t{pos}\t.\t{ref}\t{alt}\t.\t.\t.\tGT\t0|1\n" for pos, ref, alt in records
    )


def legend(*records):
    return "ID CHROM POS REF ALT\n" + "".join(
        f"v{i} chr1 {pos} {ref} {alt}\n" for i, (pos, ref, alt) in enumerate(records)
    )


def compare(target, panel):
    """Run the check. Returns (stdout, switch rows without the header)."""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "target.vcf").write_text(vcf(*target))
        (Path(tmp) / "panel.legend").write_text(legend(*panel))
        args = [BIN / "check_allele_switch.py", "target.vcf", "panel.legend", "out.tsv"]
        run = subprocess.run(
            [sys.executable, *args, "--legend"],
            cwd=tmp,
            capture_output=True,
            text=True,
            check=True,
        )
        rows = (Path(tmp) / "out.tsv").read_text().splitlines()[1:]
    return run.stdout, sorted(rows)


class CheckSamePosition(unittest.TestCase):
    def test_switch_is_found_in_either_target_order(self):
        records = [(100, "A", "G"), (100, "C", "T")]
        for target in (records, records[::-1]):
            _, rows = compare(target, [(100, "G", "A"), (100, "C", "T")])
            self.assertEqual(rows, ["chr1\t100\tA>G|G>A"], target)

    def test_exact_match_wins_in_either_panel_order(self):
        records = [(100, "A", "G"), (100, "A", "T")]
        for panel in (records, records[::-1]):
            out, rows = compare([(100, "A", "G")], panel)
            self.assertEqual(rows, [])
            self.assertIn("Matched variants: 1 (100.00%)", out)

    def test_two_switched_records_are_both_reported(self):
        _, rows = compare(
            [(100, "A", "G"), (100, "C", "T")], [(100, "G", "A"), (100, "T", "C")]
        )
        self.assertEqual(rows, ["chr1\t100\tA>G|G>A", "chr1\t100\tC>T|T>C"])

    def test_record_missing_from_the_panel_is_not_counted(self):
        out, _ = compare([(100, "A", "G"), (100, "A", "T")], [(100, "A", "G")])
        self.assertIn("Total variants in target VCF: 2", out)
        self.assertIn("Total variants at common positions: 1", out)
        self.assertIn("Overlap with reference: 1/1 (100.00%)", out)

    def test_lone_mismatch_is_still_counted(self):
        out, _ = compare([(100, "A", "G")], [(100, "A", "T")])
        self.assertIn("Other inconsistencies: 1 (100.00%)", out)


class RemoveSwitched(unittest.TestCase):
    def remove(self, records, rows):
        with tempfile.TemporaryDirectory() as tmp:
            table = Path(tmp) / "switches.tsv"
            table.write_text("CHROM\tPOS\tALLELE_SWITCH\n" + "".join(rows))
            run = subprocess.run(
                [sys.executable, BIN / "remove_switched.py", table],
                input=vcf(*records),
                capture_output=True,
                text=True,
                check=True,
            )
        kept = [l.split("\t") for l in run.stdout.splitlines() if l[0] != "#"]
        return [(int(f[1]), f[3], f[4]) for f in kept], run.stderr

    def test_only_the_switched_record_is_removed(self):
        kept, log = self.remove(
            [(100, "A", "G"), (100, "C", "T"), (200, "A", "G")],
            ["chr1\t100\tA>G|G>A\n"],
        )
        self.assertEqual(kept, [(100, "C", "T"), (200, "A", "G")])
        self.assertIn("Removed 1 records", log)

    def test_multiallelic_record_is_matched_by_its_first_alt(self):
        kept, _ = self.remove([(100, "A", "G,T")], ["chr1\t100\tA>G|G>A\n"])
        self.assertEqual(kept, [])

    def test_no_switches_keeps_everything(self):
        kept, _ = self.remove([(100, "A", "G")], [])
        self.assertEqual(kept, [(100, "A", "G")])


if __name__ == "__main__":
    unittest.main()
