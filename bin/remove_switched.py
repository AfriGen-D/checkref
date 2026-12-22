#!/usr/bin/env python3
"""Drop the records listed as switched, matching position and alleles.

Usage: remove_switched.py <switch_results.tsv>   (VCF text on stdin and stdout)
"""

import sys


def main():
    with open(sys.argv[1]) as fh:
        next(fh, None)  # header
        rows = (line.rstrip("\n").split("\t") for line in fh)
        # Third column is "REF>ALT|PANEL_REF>PANEL_ALT"
        switched = {(r[0], r[1], r[2].split("|")[0]) for r in rows if len(r) >= 3}

    removed = 0
    for line in sys.stdin:
        if not line.startswith("#"):
            chrom, pos, _, ref, alt = line.split("\t", 5)[:5]
            # The check compares the first ALT of a multi-allelic record
            if (chrom, pos, f"{ref}>{alt.split(',')[0]}") in switched:
                removed += 1
                continue
        sys.stdout.write(line)
    print(f"Removed {removed} records with allele switches", file=sys.stderr)


if __name__ == "__main__":
    main()
