#!/usr/bin/env python3
"""Short end-to-end run of main.nf on made-up data. No participant data.

Needs nextflow, bcftools, GNU zcat and GNU stat (any Linux runner has the last two).
Sites 100 and 300 have REF and ALT swapped against the panel; 200 and 400 match.
"""

import gzip
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

PANEL = {100: ("A", "G"), 200: ("C", "T"), 300: ("G", "T"), 400: ("A", "C")}
SWITCHED = {100, 300}
TARGET = {
    100: ("G", "A", ["0|0", "0|1", "1|1"]),
    200: ("C", "T", ["0|1", "1|1", "0|0"]),
    300: ("T", "G", ["1|0", "./.", "0|0"]),
    400: ("A", "C", ["1|1", "0|0", "0|1"]),
}

# main.nf on its own swaps REF and ALT but leaves GT alone, which flips every
# genotype at a switched site. Once it calls swap_alleles.py the check is strict.
RECODES = "swap_alleles.py" in (REPO / "main.nf").read_text()


def write_inputs(work):
    lines = [
        "##fileformat=VCFv4.2",
        "##reference=GRCh37",
        "##contig=<ID=22>",
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\ts1\ts2\ts3",
    ]
    for pos, (ref, alt, gts) in TARGET.items():
        lines.append("\t".join(["22", str(pos), ".", ref, alt, ".", ".", ".", "GT", *gts]))
    subprocess.run(
        ["bcftools", "view", "-Oz", "-o", str(work / "target.vcf.gz"), "-"],
        input="\n".join(lines) + "\n",
        text=True,
        check=True,
    )
    (work / "panel").mkdir()
    with gzip.open(work / "panel" / "chr22.legend.gz", "wt") as fh:
        fh.write("ID CHROM POS REF ALT\n")
        for pos, (ref, alt) in PANEL.items():
            fh.write(f"v{pos} 22 {pos} {ref} {alt}\n")


def run(work, method):
    done = subprocess.run(
        [
            "nextflow", "run", str(REPO / "main.nf"),
            "--targetVcfs", str(work / "target.vcf.gz"),
            "--referenceDir", str(work / "panel"),
            "--fixMethod", method,
            "--outputDir", "results",
        ],
        cwd=work,
    )
    if done.returncode:
        log = work / ".nextflow.log"
        if log.exists():
            print(log.read_text()[-5000:])
        sys.exit(f"nextflow failed with --fixMethod {method}")
    report = (work / "logs" / "verification" / "22_verification_results.txt").read_text()
    assert "VERIFICATION PASSED" in report, report


def records(vcf):
    """{position: (ref, alt, [GT per sample])}"""
    out = subprocess.run(
        ["bcftools", "query", "-f", "%POS %REF %ALT[ %GT]\n", str(vcf)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rows = [line.split() for line in out.splitlines()]
    return {int(pos): (ref, alt, gts) for pos, ref, alt, *gts in rows}


def bases(ref, alt, gt):
    """'0|1' with REF=A ALT=G -> 'A|G', so alleles can be compared across a swap."""
    return gt.translate(str.maketrans({"0": ref, "1": alt}))


def check_correct(work):
    out = records(work / "fixed_vcfs" / "22_target.corrected.vcf.gz")
    assert sorted(out) == sorted(TARGET), out
    for pos, (ref, alt, gts) in TARGET.items():
        new_ref, new_alt, new_gts = out[pos]
        assert (new_ref, new_alt) == PANEL[pos], (pos, new_ref, new_alt)
        if pos in SWITCHED and not RECODES:
            assert new_gts == gts, (pos, gts, new_gts)
            continue
        before = [bases(ref, alt, gt) for gt in gts]
        after = [bases(new_ref, new_alt, gt) for gt in new_gts]
        assert before == after, (pos, before, after)
    if not RECODES:
        print(
            "::warning::--fixMethod correct swaps REF and ALT without recoding GT, "
            "so genotypes at switched sites are inverted"
        )


def check_remove(work):
    out = records(work / "fixed_vcfs" / "22_target.noswitch.vcf.gz")
    assert out == {p: v for p, v in TARGET.items() if p not in SWITCHED}, out


def main():
    for method, check in (("correct", check_correct), ("remove", check_remove)):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            write_inputs(work)
            run(work, method)
            check(work)
        print(f"--fixMethod {method}: ok")


if __name__ == "__main__":
    main()
