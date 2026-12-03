**What the edits do.** They change how the genome is written out, never the input file. Each is recorded and can be
undone.

- **Order** only changes the order sequences are written in; *Longest first* is usual for draft assemblies.
- **Flip** reverse-complements a sequence: use it so a contig reads the same way as its neighbours before joining.
- **Join** puts contigs end to end with a run of N between them. Join only with evidence (a related genome, a map, Hi-C or long reads); a wrong join is hard to spot later.
- **Leave out** drops a sequence from the export, for example contamination or very short pieces. It stays in the table, greyed, so you can put it back.
