#!/usr/bin/env python3
"""Swap REF and ALT at switched sites and recode everything that depends on them.

Usage: swap_alleles.py <in.vcf[.gz]> <switch_results.tsv> <out.vcf[.gz]>
"""

import gzip
import re
import sys

# Per-allele FORMAT fields of a biallelic record whose order follows REF, ALT.
REVERSED = {"AD", "ADF", "ADR", "GP", "GL", "PL"}
SWITCHED_HEADER = '##INFO=<ID=SWITCHED,Number=0,Type=Flag,Description="Alleles were switched to match reference">\n'


def load_sites(path):
    """Read CHROM, POS, "REF>ALT|PANEL_REF>PANEL_ALT" rows. Returns (sites, skipped)."""
    sites, skipped = {}, 0
    with open(path) as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            match = re.match(r"([ACGT])>([ACGT])\|([ACGT])>([ACGT])$", parts[2]) if len(parts) >= 3 else None
            if not match:
                continue
            ref, alt, new_ref, new_alt = match.groups()
            if ref == new_alt and alt == new_ref:
                sites[(parts[0], parts[1])] = (ref, alt)
            else:
                skipped += 1
    return sites, skipped


def number(value):
    return format(value, ".6g")


def swap_info(info):
    items = [] if info == "." else info.split(";")
    values = dict(item.split("=", 1) for item in items if "=" in item)
    out = []
    for item in items:
        key = item.split("=", 1)[0]
        value = values.get(key)
        if key == "AF" and value != ".":
            item = f"AF={number(1 - float(value))}"
        elif key == "AC":
            if "AN" not in values:
                continue  # cannot be recomputed, so do not keep a wrong count
            item = f"AC={int(values['AN']) - int(value)}"
        out.append(item)
    out.append("SWITCHED")
    return ";".join(out)


def swap_sample(keys, sample):
    values = sample.split(":")
    ploidy = len(re.split(r"[|/]", values[0])) if keys[0] == "GT" else 2
    for i, (key, value) in enumerate(zip(keys, values)):
        if value == ".":
            continue
        if key == "GT":
            values[i] = value.translate(str.maketrans("01", "10"))
        elif key in REVERSED:
            values[i] = ",".join(reversed(value.split(",")))
        elif key == "DS":
            values[i] = number(ploidy - float(value))
        elif key == "HDS":
            values[i] = ",".join(x if x == "." else number(1 - float(x)) for x in value.split(","))
    return ":".join(values)


def swap_line(parts, alleles):
    """Swap one split VCF record in place. Returns False if the alleles differ."""
    if (parts[3], parts[4]) != alleles:
        return False
    parts[3], parts[4] = parts[4], parts[3]
    parts[7] = swap_info(parts[7])
    if len(parts) > 9:
        keys = parts[8].split(":")
        parts[9:] = [swap_sample(keys, sample) for sample in parts[9:]]
    return True


def open_text(path, mode):
    return gzip.open(path, mode + "t") if path.endswith(".gz") else open(path, mode)


def main():
    vcf, switches, output = sys.argv[1:4]
    sites, skipped = load_sites(switches)
    fixed = 0
    has_contig = set()
    with open_text(vcf, "r") as infile, open_text(output, "w") as outfile:
        for line in infile:
            if line.startswith("#"):
                if line.startswith("##contig=<ID="):
                    has_contig.add(re.split(r"[,>]", line[len("##contig=<ID="):])[0])
                if line.startswith("#CHROM"):
                    for chrom in sorted({c for c, _ in sites} - has_contig):
                        outfile.write(f"##contig=<ID={chrom}>\n")
                    outfile.write(SWITCHED_HEADER)
                outfile.write(line)
                continue
            parts = line.rstrip("\n").split("\t")
            alleles = sites.get((parts[0], parts[1]))
            if alleles and swap_line(parts, alleles):
                fixed += 1
            outfile.write("\t".join(parts) + "\n")

    print(f"Corrected {fixed} sites; skipped {skipped} that were not a plain REF/ALT swap")
    with open("fixed_count.txt", "w") as fh:
        fh.write(str(fixed))
    with open("failed_count.txt", "w") as fh:
        fh.write(str(skipped))


if __name__ == "__main__":
    main()
