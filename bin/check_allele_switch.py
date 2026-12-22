#!/usr/bin/env python3
import sys
import subprocess
import re
import argparse
import gzip
import os

def write_snps(vcf_file, table):
    """Write CHROM, POS, REF, ALT of the SNPs. No shell: file names are user input."""
    view = subprocess.Popen(['bcftools', 'view', '-v', 'snps', vcf_file], stdout=subprocess.PIPE)
    with open(table, 'w') as out:
        query = subprocess.run(['bcftools', 'query', '-f', '%CHROM\\t%POS\\t%REF\\t%ALT\\n'],
                               stdin=view.stdout, stdout=out)
    view.stdout.close()
    if view.wait() or query.returncode:
        sys.exit(f"bcftools could not read {vcf_file}")

def parse_legend_file(legend_file):
    """Parse a legend file and return variants information"""
    variants = {}
    original_chroms = {}
    
    # Detect if file is gzipped
    open_func = gzip.open if legend_file.endswith('.gz') else open
    mode = 'rt' if legend_file.endswith('.gz') else 'r'
    
    try:
        with open_func(legend_file, mode) as f:
            # Read header
            header = f.readline().strip()
            print(f"Legend file header: {header}")
            
            # Check if header exists
            if header.startswith('id') or header.startswith('ID'):
                header_cols = header.upper().split()
                if 'CHROM' in header_cols:
                    chrom_idx = header_cols.index('CHROM')
                else:
                    chrom_idx = None
                    
                if 'POS' in header_cols:
                    pos_idx = header_cols.index('POS')
                elif 'POSITION' in header_cols:
                    pos_idx = header_cols.index('POSITION')
                else:
                    pos_idx = 2  # Default position index
                    
                if 'REF' in header_cols:
                    ref_idx = header_cols.index('REF')
                elif 'A0' in header_cols:
                    ref_idx = header_cols.index('A0')
                else:
                    ref_idx = 3  # Default reference index
                    
                if 'ALT' in header_cols:
                    alt_idx = header_cols.index('ALT')
                elif 'A1' in header_cols:
                    alt_idx = header_cols.index('A1')
                else:
                    alt_idx = 4  # Default alternate index
                
                print(f"Using column indices - CHROM: {chrom_idx if chrom_idx is not None else 'N/A'}, POS: {pos_idx}, REF: {ref_idx}, ALT: {alt_idx}")
            else:
                # Default column order in legend file: ID position a0 a1
                chrom_idx = None
                pos_idx = 1
                ref_idx = 2
                alt_idx = 3
                # Rewind if we skipped a non-header line
                f.seek(0)
                
            line_count = 0
            for line in f:
                line_count += 1
                cols = line.strip().split()
                if len(cols) <= max(pos_idx, ref_idx, alt_idx, chrom_idx if chrom_idx is not None else 0):
                    continue
                    
                # Determine chromosome
                if chrom_idx is not None:
                    original_chrom = cols[chrom_idx]
                    chrom = original_chrom.lstrip('chr')
                else:
                    # Try to extract chromosome from ID
                    id_parts = cols[0].split('_')
                    if len(id_parts) > 0 and id_parts[0].startswith(('chr', 'CHR')):
                        original_chrom = id_parts[0]
                        chrom = original_chrom.lstrip('chrCHR')
                    else:
                        # Default to chromosome from filename
                        match = re.search(r'(chr\d+|chrX|chrY|chrMT)', legend_file)
                        if match:
                            original_chrom = match.group(1)
                        else:
                            match = re.search(r'(\d+|X|Y|MT)', legend_file)
                            original_chrom = f"chr{match.group(1)}" if match else "unknown"
                        chrom = original_chrom.lstrip('chr')
                
                pos = cols[pos_idx]
                ref = cols[ref_idx]
                alt = cols[alt_idx]
                
                # Store position without 'chr' prefix for matching
                variants.setdefault((chrom, pos), []).append((ref, alt))
                # Store original chromosome notation
                original_chroms[chrom] = original_chrom
                
                # Print sample of variants being processed
                if line_count <= 5 or line_count % 100000 == 0:
                    print(f"Sample variant {line_count}: CHROM={original_chrom}, POS={pos}, REF={ref}, ALT={alt}")
            
            print(f"Finished processing {line_count} lines from legend file.")
    except Exception as e:
        print(f"Error parsing legend file: {e}")
        print(f"File exists: {os.path.exists(legend_file)}")
        print(f"File size: {os.path.getsize(legend_file) if os.path.exists(legend_file) else 'N/A'}")
        raise
    
    return variants, original_chroms

def build_from_name(path):
    """Build named in the file name. Directory names and positions say nothing reliable."""
    name = os.path.basename(path)
    if 'hg38' in name or 'GRCh38' in name:
        return 'hg38'
    if 'hg19' in name or 'GRCh37' in name:
        return 'hg19'
    return 'unknown'

def detect_genome_build(vcf_file):
    """Detect genome build from VCF file"""
    try:
        # Check VCF header for build information
        header_output = subprocess.run(['bcftools', 'view', '-h', '--no-version', vcf_file],
                                       capture_output=True, text=True, check=True).stdout

        # Look for build indicators in header
        if 'GRCh38' in header_output or 'hg38' in header_output:
            return 'hg38'
        elif 'GRCh37' in header_output or 'hg19' in header_output:
            return 'hg19'

        return build_from_name(vcf_file)
    except:
        return 'unknown'

def pair_records(targets, refs):
    """Pair the records at one position: identical alleles first, then swapped ones.

    A record left over is compared with a panel record nothing else explains, so a
    lone mismatch is still counted and a record the panel lacks is not.
    """
    pairs, leftover = [], []
    for target in targets:
        if target in refs:
            pairs.append((target, target))
        elif target[::-1] in refs:
            pairs.append((target, target[::-1]))
        else:
            leftover.append(target)
    used = {ref for _, ref in pairs}
    unused = [ref for ref in refs if ref not in used]
    for target in leftover:
        if not unused:
            break
        ref = next((r for r in unused if is_complement(target[0], r[0]) and is_complement(target[1], r[1])),
                   next((r for r in unused if is_complement(target[0], r[1]) and is_complement(target[1], r[0])),
                        unused[0]))
        unused.remove(ref)
        pairs.append((target, ref))
    return pairs

def check_allele_switch(target_vcf, reference_file, output_file, use_legend=False):
    """Check for allele switches between target and reference files"""
    print(f"Checking allele switches between {target_vcf} and {reference_file}")

    # Detect genome builds
    target_build = detect_genome_build(target_vcf)
    legend_build = build_from_name(reference_file)

    print(f"Detected target VCF build: {target_build}")
    print(f"Detected reference legend build: {legend_build}")

    # A real mismatch must fail the run: an empty result would let the fix step
    # publish the input unchanged.
    if 'unknown' not in (target_build, legend_build) and target_build != legend_build:
        sys.exit(f"BUILD_MISMATCH target={target_build} reference={legend_build}\n"
                 "The target VCF and the reference panel use different genome builds. "
                 "Lift over the VCF or choose a panel on the same build.")

    # Warn about uncertain builds
    if target_build == 'unknown' or legend_build == 'unknown':
        print("WARNING: Could not definitively determine genome builds from file names/headers")
        print("WARNING: Please verify that both files use the same genome build")
        print("WARNING: Proceeding with analysis but results may be incorrect if builds differ")

    # Get variants from target VCF
    print("Extracting variants from target VCF...")
    write_snps(target_vcf, "target_variants.txt")
    
    target_variants = {}
    original_chroms = {}
    
    print("Processing target variants...")
    with open("target_variants.txt", "r") as f:
        line_count = 0
        for line in f:
            line_count += 1
            try:
                chrom, pos, ref, alt = line.strip().split()
                # Handle multi-allelic variants by taking first alt
                alt = alt.split(',')[0]
                # Save original chromosome notation
                original_chrom = chrom
                # Store without 'chr' prefix for consistent matching
                chrom = chrom.lstrip('chr')
                target_variants.setdefault((chrom, pos), []).append((ref, alt))
                # Store original chromosome notation
                original_chroms[chrom] = original_chrom
                
                # Print sample of variants being processed
                if line_count <= 5 or line_count % 100000 == 0:
                    print(f"Sample target variant {line_count}: CHROM={original_chrom}, POS={pos}, REF={ref}, ALT={alt}")
            except ValueError:
                # Skip malformed lines
                continue
    
    target_total = sum(map(len, target_variants.values()))
    print(f"Processed {target_total} variants from target VCF.")
    
    # Get variants from reference file
    if use_legend:
        print("Parsing reference legend file...")
        ref_variants, ref_chroms = parse_legend_file(reference_file)
        # Merge chromosome notations, prioritizing target VCF notation
        for chrom in ref_chroms:
            if chrom not in original_chroms:
                original_chroms[chrom] = ref_chroms[chrom]
    else:
        print("Extracting variants from reference VCF...")
        write_snps(reference_file, "ref_variants.txt")
        
        ref_variants = {}
        print("Processing reference variants...")
        with open("ref_variants.txt", "r") as f:
            line_count = 0
            for line in f:
                line_count += 1
                try:
                    chrom, pos, ref, alt = line.strip().split()
                    # Handle multi-allelic variants by taking first alt
                    alt = alt.split(',')[0]
                    # Save original chromosome notation
                    original_chrom = chrom
                    # Store without 'chr' prefix for consistent matching
                    chrom = chrom.lstrip('chr')
                    ref_variants.setdefault((chrom, pos), []).append((ref, alt))
                    # Store original chromosome notation if not already present
                    if chrom not in original_chroms:
                        original_chroms[chrom] = original_chrom
                except ValueError:
                    # Skip malformed lines
                    continue
                
                # Print status every 100,000 lines
                if line_count % 100000 == 0:
                    print(f"Processed {line_count} lines from reference file...")
    
    ref_total = sum(map(len, ref_variants.values()))
    print(f"Processed {ref_total} variants from reference file.")
    
    # Pair records that share a position by their alleles
    common_positions = sorted(set(target_variants) & set(ref_variants))
    pairs = [(key, target, ref) for key in common_positions
             for target, ref in pair_records(target_variants[key], ref_variants[key])]
    num_common = len(pairs)
    print(f"Found {num_common} variants at common positions")
    
    # Sample a few common positions for debugging
    for (chrom, position), target, ref in pairs[:5]:
        original_chrom = original_chroms.get(chrom, f"chr{chrom}")
        print(f"Sample common position: CHROM={original_chrom}, POS={position}, Target: {target[0]}/{target[1]}, Reference: {ref[0]}/{ref[1]}")
    
    # Check for allele switches
    matched = 0
    switched = 0
    complementary = 0
    complement_switched = 0
    other = 0
    
    # Get reference panel name from the reference file path  
    ref_panel_name = reference_file.split('/')[-1].replace('.legend.gz', '').replace('.legend', '')
    ref_panel_file = f"{ref_panel_name}_extracted.legend.gz"
    
    with open(output_file, "w") as out:
        # Write header for allele switches
        out.write("CHROM\tPOS\tALLELE_SWITCH\n")
        
        for (chrom, position), (target_ref, target_alt), (ref_ref, ref_alt) in pairs:
            
            # Use original chromosome notation with 'chr' prefix
            original_chrom = original_chroms.get(chrom, f"chr{chrom}")
            
            # Same alleles
            if target_ref == ref_ref and target_alt == ref_alt:
                status = "MATCH"
                matched += 1
            # Switched alleles
            elif target_ref == ref_alt and target_alt == ref_ref:
                status = "SWITCH"
                switched += 1
                # Only write SWITCH variants in 1-based coordinate format
                # Add additional info as a third column
                allele_info = f"{target_ref}>{target_alt}|{ref_ref}>{ref_alt}"
                out.write(f"{original_chrom}\t{position}\t{allele_info}\n")
            # Complementary alleles (A↔T, C↔G)
            elif (is_complement(target_ref, ref_ref) and is_complement(target_alt, ref_alt)):
                status = "COMPLEMENT"
                complementary += 1
            # Complementary + switch
            elif (is_complement(target_ref, ref_alt) and is_complement(target_alt, ref_ref)):
                status = "COMPLEMENT_SWITCH"
                complement_switched += 1
            else:
                status = "OTHER"
                other += 1
    
    compared = sorted({(key, ref) for key, _, ref in pairs})
    
    # Create the reference panel legend file with ONLY variants that were compared
    try:
        with gzip.open(ref_panel_file, 'wt') as ref_out:
            # Write legend header (matching the original format)
            ref_out.write("ID\tCHROM\tPOS\tREF\tALT\n")

            # Write ONLY reference variants at common positions (sites that were actually compared)
            variants_written = 0
            for (chrom, position), (ref_ref, ref_alt) in compared:
                # Use original chromosome notation
                original_chrom = original_chroms.get(chrom, f"chr{chrom}")

                # Create variant ID
                variant_id = f"{original_chrom}:{position}:{ref_ref}:{ref_alt}"

                # Write variant
                ref_out.write(f"{variant_id}\t{original_chrom}\t{position}\t{ref_ref}\t{ref_alt}\n")
                variants_written += 1
        print(f"Successfully created reference legend file: {ref_panel_file}")
        print(f"Wrote {variants_written:,} reference variants at compared positions")
    except Exception as e:
        print(f"Error creating reference legend file: {e}")
        # Create a simple uncompressed legend file as fallback
        try:
            ref_panel_file_txt = ref_panel_file.replace('.gz', '')
            variants_written = 0
            with open(ref_panel_file_txt, 'w') as ref_out:
                ref_out.write("ID\tCHROM\tPOS\tREF\tALT\n")
                for (chrom, position), (ref_ref, ref_alt) in compared:
                    original_chrom = original_chroms.get(chrom, f"chr{chrom}")
                    variant_id = f"{original_chrom}:{position}:{ref_ref}:{ref_alt}"
                    ref_out.write(f"{variant_id}\t{original_chrom}\t{position}\t{ref_ref}\t{ref_alt}\n")
                    variants_written += 1
            print(f"Created uncompressed reference legend file: {ref_panel_file_txt}")
            print(f"Wrote {variants_written:,} reference variants at compared positions")
        except Exception as e2:
            print(f"Error creating uncompressed legend file: {e2}")
    
    # Clean up
    os.remove("target_variants.txt")
    if not use_legend:
        os.remove("ref_variants.txt")
    
    # Print summary
    print("\nResults Summary:")
    print(f"Total variants in target VCF: {target_total}")
    print(f"Total variants in reference: {ref_total}")
    print(f"Total variants at common positions: {num_common}")
    
    # Calculate overlap percentages
    if target_total > 0:
        target_overlap_pct = (num_common / target_total) * 100
        print(f"Overlap with target VCF: {num_common}/{target_total} ({target_overlap_pct:.2f}%)")
    
    if ref_total > 0:
        ref_overlap_pct = (len(compared) / ref_total) * 100
        print(f"Overlap with reference: {len(compared)}/{ref_total} ({ref_overlap_pct:.2f}%)")
    
    if num_common > 0:
        print(f"Matched variants: {matched} ({matched/num_common*100:.2f}%)")
        print(f"Switched alleles (written to file): {switched} ({switched/num_common*100:.2f}%)")
        print(f"Complementary strand issues: {complementary} ({complementary/num_common*100:.2f}%)")
        print(f"Complement + switch issues: {complement_switched} ({complement_switched/num_common*100:.2f}%)")
        print(f"Other inconsistencies: {other} ({other/num_common*100:.2f}%)")
    else:
        print("No common positions found between target and reference files.")
    
    print(f"Switched alleles written to file: {output_file}")
    print(f"Reference panel legend file created: {ref_panel_file}")
    print(f"Total variants in source reference: {ref_total}")
    print(f"Variants compared (written to extracted legend): {len(compared)}")
    print(f"  - Matched: {num_common}")
    print(f"  - Switched: {switched}")

def is_complement(allele1, allele2):
    """Check if alleles are complementary (A↔T, C↔G)"""
    complements = {'A': 'T', 'T': 'A', 'C': 'G', 'G': 'C'}
    
    if len(allele1) != len(allele2):
        return False
    
    for i in range(len(allele1)):
        if i >= len(allele2) or allele2[i] != complements.get(allele1[i], 'X'):
            return False
    
    return True

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Check allele switches between VCF files')
    parser.add_argument('target_vcf', help='Target VCF file')
    parser.add_argument('reference_file', help='Reference file (VCF or legend)')
    parser.add_argument('output_file', help='Output file to write results in 1-based coordinates')
    parser.add_argument('--legend', action='store_true', help='Use legend file format for reference')

    args = parser.parse_args()

    check_allele_switch(args.target_vcf, args.reference_file, args.output_file, args.legend)