**What gets saved.** A new genome file and the files that say how it was made.

- The **AGP** file lists, for each new sequence, which input contigs it holds, in which order and orientation, and the gaps between them. Genome archives (NCBI, ENA) ask for it with scaffolded assemblies.
- The **names table** maps every input name to its new name, so results made on the old genome can be matched up.
- **Genes and regions** keep their positions and strand on the new sequences; any on left-out sequences are dropped (the count is in the run record).
- **Coverage** isn't carried over: map the reads to the new genome again.
