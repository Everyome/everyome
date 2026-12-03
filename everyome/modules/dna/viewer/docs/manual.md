# Genome viewer

Opens a genome FASTA on this computer and lets you look along it, from whole sequences down to single bases, with its
genes and any number of tracks: signal (read coverage, ATAC-seq, ChIP-seq), peaks and other regions, and variants.
You can also tidy the assembly: put the sequences in order, rename them, flip them, leave some out and join contigs
into scaffolds, check it for telomeres and coverage changes, then export the edited genome with its genes and regions
moved to match. Along the way you can bookmark regions, find a motif or primer, and save any view as a figure. It runs
on this computer: no cluster needed, and the genome never leaves it.

## Getting started

1. On **Connect**, choose **This computer** (or the demo cluster).
2. Create or open a project, choose **Genome viewer**, and give the genome FASTA. Genes and tracks are optional:
   choose a folder and *Find tracks in the folder* lists every file it can draw, or add rows by hand. *Fill in the
   example* loads a made-up draft assembly with a few things to find and fix, and tracks to draw on it.
3. Create the run. The first time, Everyome reads the genome once to index it (a minute or two for a large genome);
   after that every view is quick.

## What it reads

| File | Formats | Notes |
|---|---|---|
| Genome | FASTA, plain or gzipped | Required. Read where it is and never changed. A gzipped or unevenly wrapped FASTA is copied once, as plain FASTA, into the run folder so it can be read by position. |
| Genes | GFF3 or GTF, plain or gzipped | Genes with their exons and coding parts (the first transcript of each gene). Files with only CDS lines, as from Prokka, also work. More gene files can go in the tracks table. |
| Signal tracks | bigWig, bedGraph, or a sorted, indexed BAM | Read coverage, ATAC-seq, ChIP-seq, CUT&RUN. bigWig and bedGraph need nothing extra. BAM needs pysam (`pip install "everyome[genome]"`) and its `.bai` index next to it. |
| Region tracks | BED (3 to 12 columns), narrowPeak, broadPeak, bigBed | Peaks, repeats, marked areas. MACS peaks are shaded by their signal, with the summit marked. |
| Variant tracks | VCF, plain or gzipped | SNVs and indels, with every sample's genotype when zoomed in. |

Each row of the tracks table has a **name** and a **group**: tracks in one group (for example the replicates of one
condition) share a colour and can share a scale. The folder search guesses the group from the file name
(`atac_control_rep1.bw` → control).

The sequence names in genes, regions and coverage must match the FASTA headers (the first word after `>`). If some
don't, the session says how many and gives examples.

## Steps

1. **Sequences.** The genome's size, N50 and largest sequence, before and after your edits; a chart of every
   sequence by GC content and read coverage (or length); and the edit tools and table.
2. **Browse the genome.** One sequence at a time: the contigs it is made of, unknown bases (N), GC content, every
   track and, zoomed in, the bases themselves. Drag to move along, double-click to zoom in, or type a place
   (`chr2:120000-180000`), a gene, a peak or a bookmark. Click any feature for its details, to bookmark it, or to
   copy its sequence. Below the view:
   - **Tracks**: show or hide each one, put them in order, choose colours and heights, and the signal scale (the
     same for every track, the same within a group, each its own, or a fixed top; a track can also keep its own).
   - **Bookmarks**: name and annotate regions, go back to them, download them as BED.
   - **Find a sequence**: a motif or primer (IUPAC codes allowed) on both strands, with up to 3 mismatches, in this
     sequence or all of them. Matches are drawn as a track.
   - **Save as SVG or PNG**: the view as it is on screen, for a figure.
3. **Check the assembly.** Telomere repeats at each end of each sequence (and inside it, or at joins), and stretches
   where read coverage falls far below or rises far above the genome's typical level. The results are kept on the
   input contigs, so they stay right as you flip and join: a correctly rebuilt chromosome shows telomeres at both
   ends.
4. **Export.** The edited genome and everything that goes with it, saved to the run's `results/` folder.

## Editing the assembly

| Edit | How | What it does |
|---|---|---|
| Order | *Longest first*, *By name* or *As in the file*; or drag a row by ⠿ | Changes the order the sequences are written in. |
| Rename | Type in the name box, then Enter | Names can't contain spaces and must be unique. |
| Flip | *Flip* | Reverse-complements the sequence (genes and regions turn round with it). |
| Leave out | *Leave out*, or *Leave out sequences shorter than* | The sequence isn't exported. *Put back* undoes it. |
| Join | Tick sequences in order, give a name, *Join* | One scaffold, with a run of N (100 by default) between neighbours. Flip a contig first if it reads the wrong way. |
| Split | *Split* on a scaffold | Back to its contigs. |

Every edit is recorded in order and can be undone (*Undo last edit*, or *Undo every edit*). Nothing touches the input
file until you export, and even then a new file is written.

**Joining is a claim about the genome.** Put contigs together only when you have evidence for the order and
orientation: a closely related genome, a genetic map, Hi-C contacts or long reads that span the gap. The 100 N between
joined contigs say "a gap of unknown size", as NCBI expects.

## What export writes

- `<name>.fa`: the edited genome, 60 bases per line.
- `<name>.agp`: how each sequence is built from the input contigs (AGP 2.1, the format NCBI and ENA ask for with
  scaffolded assemblies).
- `<name>_names.tsv`: every input sequence with its new name, orientation and place, and whether it was kept.
- `<name>.gff3` or `.gtf`, and one file per region track (`<name>_<track>.bed`, `.narrowPeak` …): genes and
  regions moved onto the new sequences, MACS summits included. Features on left-out sequences are dropped.
- `<name>_bookmarks.bed`: your bookmarks, in the new names and positions.

Signal, variant and bigBed tracks are not moved: map the reads and call the variants again on the edited genome.

## Good to know

- **Big genomes.** Only the part on screen is read. Zoomed far out, GC and Ns come from a summary made while
  indexing (every 1,000 bases), and genes or regions are drawn as a density until there are few enough to draw one by
  one.
- **Coverage from a BAM**, zoomed out, is estimated from reads starting in each stretch times the typical read
  length; zoomed in to 20 kb or less it is the exact depth.
- **The coverage column** on the Sequences step and the coverage checks use the signal track that looks like read
  coverage (a name with coverage, reads or depth, or a BAM), or the first signal track.
- **Saved figures** use the colours on screen; fonts fall back to the computer's sans-serif in PNG files.
- **The methods text** says what was left out, joined, flipped, renamed and reordered, and how the files were made.

## Credits

The FASTA index follows samtools (Li et al., 2009, https://doi.org/10.1093/bioinformatics/btp352); bigWig is the
format of Kent et al. (2010, https://doi.org/10.1093/bioinformatics/btq351); scaffolds are described in NCBI's AGP 2.1
(https://www.ncbi.nlm.nih.gov/genbank/genome_agp_specification/). Peaks follow MACS's narrowPeak and broadPeak
formats (Zhang et al., 2008, https://doi.org/10.1186/gb-2008-9-9-r137) and variants the VCF specification (Danecek et
al., 2011, https://doi.org/10.1093/bioinformatics/btr330). Telomere repeats by group of organisms follow the Telomerase
Database (Podlevsky et al., 2008, https://doi.org/10.1093/nar/gkm700). The track layout follows genome browsers such as
IGV (Robinson et al., 2011, https://doi.org/10.1038/nbt.1754).
