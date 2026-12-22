"""Genome build detection. Synthetic records only; no participant data. Needs bcftools."""

import gzip
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "bin" / "check_allele_switch.py"
VCF = (
    "##fileformat=VCFv4.2\n##reference={build}\n##contig=<ID=chr1>\n"
    '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ts1\n"
    "chr1\t150000000\t.\tA\tG\t.\t.\t.\tGT\t0|1\n"
)
LEGEND = "ID CHROM POS REF ALT\nv1 chr1 150000000 G A\n"


def check(
    build="GRCh37", directory=".", vcf_name="target.vcf", legend_name="panel.legend.gz"
):
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / directory
        data.mkdir(parents=True, exist_ok=True)
        (data / vcf_name).write_text(VCF.format(build=build))
        with gzip.open(data / legend_name, "wt") as fh:
            fh.write(LEGEND)
        run = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                str(data / vcf_name),
                str(data / legend_name),
                "out.tsv",
                "--legend",
            ],
            cwd=tmp,
            capture_output=True,
            text=True,
        )
        out = Path(tmp) / "out.tsv"
        return run, out.read_text() if out.exists() else None


class BuildCheck(unittest.TestCase):
    def assert_compared(self, result):
        run, out = result
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("chr1\t150000000\tA>G|G>A", out)

    def test_large_positions_do_not_mean_hg38(self):
        self.assert_compared(check())

    def test_year_in_a_name_is_not_a_build(self):
        self.assert_compared(
            check(directory="run-2025", legend_name="panel_2025.legend.gz")
        )

    def test_directory_names_are_ignored(self):
        self.assert_compared(check(directory="old_hg38_work"))
        self.assert_compared(
            check(
                build="unstated",
                directory="from_hg19",
                legend_name="panel_hg38.legend.gz",
            )
        )

    def test_real_mismatch_fails_and_writes_no_result(self):
        for build, legend in (
            ("GRCh37", "panel_hg38.legend.gz"),
            ("GRCh38", "panel_GRCh37.legend.gz"),
        ):
            run, out = check(build=build, legend_name=legend)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("BUILD_MISMATCH", run.stderr)
            self.assertIsNone(out)


    def test_file_names_never_reach_a_shell(self):
        run, out = check(vcf_name="a;touch${IFS}pwned;.vcf")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("pwned\n", run.stdout.splitlines(keepends=True))
        self.assertIn("chr1\t150000000\tA>G|G>A", out)


if __name__ == "__main__":
    unittest.main()
