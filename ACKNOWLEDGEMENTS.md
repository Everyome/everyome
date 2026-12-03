# Acknowledgements

Everyome stands on a great deal of other people's work. This page says what is whose, thanks the people behind it,
and lists the references to cite for the parts of Everyome you use. Each analysis also writes its own methods
section, with the references for exactly the tools it ran.

## What Everyome brings together

Everyome is a way in to analyses, not a replacement for the tools behind them. It gives one place to set up, run
and read two kinds of work:

- **Helen R Horkan's own analyses**, starting with SPLiTscape (SPLiT-seq reads to annotated cell types).
- **Pipelines and tools written by other people**, such as the nf-core pipelines and the programs listed below.
  Everyome runs them as their authors released them, pinned to a version and under their own licences; it sets
  them up, submits them and helps you read the results. The credit for them belongs to their authors, so please
  cite them as well as Everyome.

## People

- **Helen R Horkan PhD** (Stowers Institute for Medical Research) created and wrote Everyome and SPLiTscape: the
  idea, the scientific design, the analysis scripts, the app, the house styles and the logo.

## Institution

- **Stowers Institute for Medical Research**, Helen R Horkan's institution.

## Tools used to build it

Helen used **Claude**, Anthropic's AI assistant (through Claude Code and Claude Cowork), as a coding assistant
while building Everyome: to help draft and check code, documentation, tests and the logo's design files. She
reviewed and tested what it produced, and the decisions about the science, the design and what Everyome does are
hers.

- Anthropic (2026). Claude (Claude Opus models). https://www.anthropic.com/claude
- Anthropic (2026). Claude Code. https://claude.com/claude-code

## Workflows, pipelines and containers

- **nf-core**: Ewels P.A. et al. (2020). The nf-core framework for community-curated bioinformatics pipelines.
  *Nature Biotechnology* 38:276–278. https://doi.org/10.1038/s41587-020-0439-x
- **Nextflow**: Di Tommaso P. et al. (2017). Nextflow enables reproducible computational workflows.
  *Nature Biotechnology* 35:316–319. https://doi.org/10.1038/nbt.3820
- **nf-schema** (Nextflow plugin, Apache 2.0). https://github.com/nextflow-io/nf-schema
- The nf-core pipelines Everyome ships (each MIT-licensed, © its nf-core team):
  - nf-core/rnaseq: https://doi.org/10.5281/zenodo.1400710
  - nf-core/scrnaseq: https://doi.org/10.5281/zenodo.3568187
  - nf-core/genomeassembler: https://doi.org/10.5281/zenodo.14986998
  - nf-core/bacass: https://doi.org/10.5281/zenodo.2669428
  - nf-core/proteinfold: https://doi.org/10.5281/zenodo.7629996
  - nf-core/sarek: https://doi.org/10.5281/zenodo.3476425
  - nf-core/hic: https://doi.org/10.5281/zenodo.2669512
  - nf-core/riboseq: https://doi.org/10.5281/zenodo.10966364
  - nf-core/atacseq: https://doi.org/10.5281/zenodo.2634132
- **Apptainer / Singularity**: Kurtzer G.M., Sochat V., Bauer M.W. (2017). Singularity: scientific containers for
  mobility of compute. *PLoS ONE* 12:e0177459. https://doi.org/10.1371/journal.pone.0177459
- **BioContainers**: da Veiga Leprevost F. et al. (2017). BioContainers: an open-source and community-driven
  framework for software standardization. *Bioinformatics* 33:2580–2582. https://doi.org/10.1093/bioinformatics/btx192
- **Seqera Containers** (images built by Wave, used by nf-core pipelines). https://seqera.io/containers/

## Tools the analyses run

### DNA

- Kolmogorov M. et al. (2019). Flye. *Nature Biotechnology* 37:540–546. https://doi.org/10.1038/s41587-019-0072-8
- Cheng H. et al. (2021). hifiasm. *Nature Methods* 18:170–175. https://doi.org/10.1038/s41592-020-01056-5
- Alonge M. et al. (2022). RagTag. *Genome Biology* 23:258. https://doi.org/10.1186/s13059-022-02823-7
- Walker B.J. et al. (2014). Pilon. *PLoS ONE* 9:e112963. https://doi.org/10.1371/journal.pone.0112963
- Shumate A., Salzberg S.L. (2021). Liftoff. *Bioinformatics* 37:1639–1643. https://doi.org/10.1093/bioinformatics/btaa1016
- Manni M. et al. (2021). BUSCO. *Molecular Biology and Evolution* 38:4647–4654. https://doi.org/10.1093/molbev/msab199
- Gurevich A. et al. (2013). QUAST. *Bioinformatics* 29:1072–1075. https://doi.org/10.1093/bioinformatics/btt086
- Stiehler F. et al. (2021). Helixer. *Bioinformatics* 36:5291–5298. https://doi.org/10.1093/bioinformatics/btaa1044
- Holst F. et al. (2023). Helixer gene models (HelixerPost). *bioRxiv*. https://doi.org/10.1101/2023.02.06.527280
- Pertea G., Pertea M. (2020). GffRead. *F1000Research* 9:304. https://doi.org/10.12688/f1000research.23297.2
- Wick R.R. et al. (2017). Unicycler. *PLoS Computational Biology* 13:e1005595. https://doi.org/10.1371/journal.pcbi.1005595
- Seemann T. (2014). Prokka. *Bioinformatics* 30:2068–2069. https://doi.org/10.1093/bioinformatics/btu153
- Schwengers O. et al. (2021). Bakta. *Microbial Genomics* 7:000685. https://doi.org/10.1099/mgen.0.000685
- Garcia M. et al. (2020). Sarek. *F1000Research* 9:63. https://doi.org/10.12688/f1000research.16665.2
- Hanssen F. et al. (2024). Sarek 3. *NAR Genomics and Bioinformatics* 6:lqae031. https://doi.org/10.1093/nargab/lqae031
- Li H. (2013). BWA-MEM. *arXiv*:1303.3997. https://arxiv.org/abs/1303.3997
- McKenna A. et al. (2010). The Genome Analysis Toolkit (GATK). *Genome Research* 20:1297–1303. https://doi.org/10.1101/gr.107524.110
- Poplin R. et al. (2018). DeepVariant. *Nature Biotechnology* 36:983–987. https://doi.org/10.1038/nbt.4235
- Garrison E., Marth G. (2012). FreeBayes. *arXiv*:1207.3907. https://arxiv.org/abs/1207.3907
- Pedersen B.S., Quinlan A.R. (2018). Mosdepth. *Bioinformatics* 34:867–868. https://doi.org/10.1093/bioinformatics/btx699
- Buenrostro J.D. et al. (2013). ATAC-seq. *Nature Methods* 10:1213–1218. https://doi.org/10.1038/nmeth.2688
- Li H., Durbin R. (2009). BWA. *Bioinformatics* 25:1754–1760. https://doi.org/10.1093/bioinformatics/btp324
- Zhang Y. et al. (2008). MACS. *Genome Biology* 9:R137. https://doi.org/10.1186/gb-2008-9-9-r137
- Liao Y., Smyth G.K., Shi W. (2014). featureCounts. *Bioinformatics* 30:923–930. https://doi.org/10.1093/bioinformatics/btt656
- Servant N. et al. (2015). HiC-Pro. *Genome Biology* 16:259. https://doi.org/10.1186/s13059-015-0831-x
- Langmead B., Salzberg S.L. (2012). Bowtie 2. *Nature Methods* 9:357–359. https://doi.org/10.1038/nmeth.1923
- Abdennur N., Mirny L.A. (2020). Cooler. *Bioinformatics* 36:311–316. https://doi.org/10.1093/bioinformatics/btz540
- Open2C et al. (2024). Cooltools. *PLoS Computational Biology* 20:e1012067. https://doi.org/10.1371/journal.pcbi.1012067
- Ramírez F. et al. (2018). HiCExplorer. *Nature Communications* 9:189. https://doi.org/10.1038/s41467-017-02525-w
- Imakaev M. et al. (2012). Iterative correction (ICE). *Nature Methods* 9:999–1003. https://doi.org/10.1038/nmeth.2148
- Lieberman-Aiden E. et al. (2009). Hi-C and A/B compartments. *Science* 326:289–293. https://doi.org/10.1126/science.1181369
- Crane E. et al. (2015). Insulation score. *Nature* 523:240–244. https://doi.org/10.1038/nature14450
- Li H. et al. (2009). The SAM/BAM format and SAMtools (FASTA index, BAM). *Bioinformatics* 25:2078–2079. https://doi.org/10.1093/bioinformatics/btp352
- Kent W.J. et al. (2010). BigWig and BigBed. *Bioinformatics* 26:2204–2207. https://doi.org/10.1093/bioinformatics/btq351
- NCBI. AGP specification v2.1. https://www.ncbi.nlm.nih.gov/genbank/genome_agp_specification/
- Robinson J.T. et al. (2011). Integrative Genomics Viewer. *Nature Biotechnology* 29:24–26. https://doi.org/10.1038/nbt.1754
- pysam (BAM coverage in the genome viewer). https://github.com/pysam-developers/pysam
- Danecek P. et al. (2011). The variant call format and VCFtools. *Bioinformatics* 27:2156–2158. https://doi.org/10.1093/bioinformatics/btr330
- Podlevsky J.D. et al. (2008). The Telomerase Database (telomere repeats by organism). *Nucleic Acids Research* 36:D339–D343. https://doi.org/10.1093/nar/gkm700

### RNA

- Love M.I., Huber W., Anders S. (2014). DESeq2. *Genome Biology* 15:550. https://doi.org/10.1186/s13059-014-0550-8
- Muzellec B. et al. (2023). PyDESeq2. *Bioinformatics* 39:btad547. https://doi.org/10.1093/bioinformatics/btad547
- Lauria F. et al. (2018). riboWaltz. *PLoS Computational Biology* 14:e1006169. https://doi.org/10.1371/journal.pcbi.1006169
- Dunn J.G., Weissman J.S. (2016). Plastid. *BMC Genomics* 17:958. https://doi.org/10.1186/s12864-016-3278-x
- Zhang P. et al. (2017). Ribo-TISH. *Nature Communications* 8:1749. https://doi.org/10.1038/s41467-017-01981-8
- Xiao Z. et al. (2018). RiboCode. *Nucleic Acids Research* 46:e61. https://doi.org/10.1093/nar/gky179
- Oertlin C. et al. (2019). anota2seq. *Nucleic Acids Research* 47:e70. https://doi.org/10.1093/nar/gkz223
- Smyth G.K. (2004). Moderated t-statistics (limma). *Statistical Applications in Genetics and Molecular Biology* 3:3. https://doi.org/10.2202/1544-6115.1027
- Patro R. et al. (2017). Salmon. *Nature Methods* 14:417–419. https://doi.org/10.1038/nmeth.4197
- Wagner G.P., Kin K., Lynch V.J. (2012). Measurement of mRNA abundance using RNA-seq data (TPM). *Theory in Biosciences* 131:281–285. https://doi.org/10.1007/s12064-012-0162-3

### Single cell and spatial

- Kleshchevnikov V. et al. (2022). Cell2location. *Nature Biotechnology* 40:661–671. https://doi.org/10.1038/s41587-021-01139-4
- Gayoso A. et al. (2022). scvi-tools. *Nature Biotechnology* 40:163–166. https://doi.org/10.1038/s41587-021-01206-w
- Bingham E. et al. (2019). Pyro. *Journal of Machine Learning Research* 20:1–6. https://jmlr.org/papers/v20/18-403.html
- Bredikhin D., Kats I., Stegle O. (2022). MUON. *Genome Biology* 23:42. https://doi.org/10.1186/s13059-021-02577-8
- Hao Y. et al. (2021). Integrated analysis of multimodal single-cell data (weighted nearest neighbours). *Cell* 184:3573–3587. https://doi.org/10.1016/j.cell.2021.04.048
- Cusanovich D.A. et al. (2015). TF-IDF and LSI for single-cell ATAC. *Science* 348:910–914. https://doi.org/10.1126/science.aab1601
- Zhang K. et al. (2024). SnapATAC2. *Nature Methods* 21:217–227. https://doi.org/10.1038/s41592-023-02139-9
- Zhang H. et al. (2021). Chromap. *Nature Communications* 12:6566. https://doi.org/10.1038/s41467-021-26865-w
- Buenrostro J.D. et al. (2015). Single-cell chromatin accessibility. *Nature* 523:486–490. https://doi.org/10.1038/nature14590
- Wolf F.A., Angerer P., Theis F.J. (2018). Scanpy. *Genome Biology* 19:15. https://doi.org/10.1186/s13059-017-1382-0
- Virshup I. et al. (2024). anndata: access and store annotated data matrices. *Journal of Open Source Software*
  9:4371. https://doi.org/10.21105/joss.04371
- Korsunsky I. et al. (2019). Harmony. *Nature Methods* 16:1289–1296. https://doi.org/10.1038/s41592-019-0619-0
- Traag V.A., Waltman L., van Eck N.J. (2019). Leiden. *Scientific Reports* 9:5233. https://doi.org/10.1038/s41598-019-41695-z
- igraph: Csárdi G., Nepusz T. (2006). The igraph software package for complex network research. *InterJournal*
  Complex Systems 1695. https://igraph.org
- McInnes L., Healy J., Melville J. (2018). UMAP. arXiv:1802.03426. https://arxiv.org/abs/1802.03426
- He D. et al. (2022). Alevin-fry. *Nature Methods* 19:316–322. https://doi.org/10.1038/s41592-022-01408-3
- Fleming S.J. et al. (2023). CellBender. *Nature Methods* 20:1323–1335. https://doi.org/10.1038/s41592-023-01943-7
- Rosenberg A.B. et al. (2018). SPLiT-seq. *Science* 360:176–182. https://doi.org/10.1126/science.aam8999
- Split-seq toolbox (Rebekka Wegmann, MIT). https://github.com/RebekkaWegmann/splitseq_toolbox
- Drop-seq tools (Broad Institute, MIT): Macosko E.Z. et al. (2015). *Cell* 161:1202–1214.
  https://doi.org/10.1016/j.cell.2015.05.002 · https://github.com/broadinstitute/Drop-seq
- Pairfq (S. Evan Staton, MIT). https://github.com/sestaton/Pairfq
- Dobin A. et al. (2013). STAR. *Bioinformatics* 29:15–21. https://doi.org/10.1093/bioinformatics/bts635
- Martin M. (2011). Cutadapt. *EMBnet.journal* 17:10–12. https://doi.org/10.14806/ej.17.1.200
- Danecek P. et al. (2021). Twelve years of SAMtools and BCFtools. *GigaScience* 10:giab008. https://doi.org/10.1093/gigascience/giab008
- Picard (Broad Institute). https://broadinstitute.github.io/picard/
- FastQC (Babraham Bioinformatics). https://www.bioinformatics.babraham.ac.uk/projects/fastqc/
- Ståhl P.L. et al. (2016). Spatial transcriptomics. *Science* 353:78–82. https://doi.org/10.1126/science.aaf2403
- Palla G. et al. (2022). Squidpy. *Nature Methods* 19:171–178. https://doi.org/10.1038/s41592-021-01358-2
- Janesick A. et al. (2023). Xenium. *Nature Communications* 14:8353. https://doi.org/10.1038/s41467-023-43458-x
- Chen K.H. et al. (2015). MERFISH. *Science* 348:aaa6090. https://doi.org/10.1126/science.aaa6090
- He S. et al. (2022). CosMx spatial molecular imaging. *Nature Biotechnology* 40:1794–1806. https://doi.org/10.1038/s41587-022-01483-z
- Oliveira M.F. et al. (2025). Visium HD. *Nature Genetics* 57:1512–1523. https://doi.org/10.1038/s41588-025-02193-3
- Chen A. et al. (2022). Stereo-seq. *Cell* 185:1777–1792. https://doi.org/10.1016/j.cell.2022.04.003
- Rodriques S.G. et al. (2019). Slide-seq. *Science* 363:1463–1467. https://doi.org/10.1126/science.aaw1219
- Moran P.A.P. (1950). Moran's I. *Biometrika* 37:17–23. https://doi.org/10.1093/biomet/37.1-2.17

### Protein

- Jumper J. et al. (2021). AlphaFold. *Nature* 596:583–589. https://doi.org/10.1038/s41586-021-03819-2
- Abramson J. et al. (2024). AlphaFold 3. *Nature* 630:493–500. https://doi.org/10.1038/s41586-024-07487-w
- Lin Z. et al. (2023). ESMFold. *Science* 379:1123–1130. https://doi.org/10.1126/science.ade2574
- Mirdita M. et al. (2022). ColabFold. *Nature Methods* 19:679–682. https://doi.org/10.1038/s41592-022-01488-1
- Evans R. et al. (2022). AlphaFold-Multimer. *bioRxiv*. https://doi.org/10.1101/2021.10.04.463034
- Bryant P., Pozzati G., Elofsson A. (2022). pDockQ. *Nature Communications* 13:1265. https://doi.org/10.1038/s41467-022-28865-w
- Jones P. et al. (2014). InterProScan 5. *Bioinformatics* 30:1236–1240. https://doi.org/10.1093/bioinformatics/btu031
- Blum M. et al. (2025). InterPro in 2025. *Nucleic Acids Research* 53:D444–D456. https://doi.org/10.1093/nar/gkae1082
- The Gene Ontology Consortium (2023). *Genetics* 224:iyad031. https://doi.org/10.1093/genetics/iyad031
- Kabsch W. (1976). Kabsch superposition. *Acta Crystallographica* A32:922–923. https://doi.org/10.1107/S0567739476001873

### Molecular biology

- Untergasser A. et al. (2012). Primer3. *Nucleic Acids Research* 40:e115. https://doi.org/10.1093/nar/gks596
- primer3-py (libnano). https://github.com/libnano/primer3-py
- Cock P.J.A. et al. (2009). Biopython. *Bioinformatics* 25:1422–1423. https://doi.org/10.1093/bioinformatics/btp163
- Hellemans J. et al. (2007). qBase relative quantification. *Genome Biology* 8:R19. https://doi.org/10.1186/gb-2007-8-2-r19
- Vandesompele J. et al. (2002). geNorm. *Genome Biology* 3:research0034. https://doi.org/10.1186/gb-2002-3-7-research0034
- Pfaffl M.W. (2001). Efficiency-corrected relative quantification. *Nucleic Acids Research* 29:e45. https://doi.org/10.1093/nar/29.9.e45
- Livak K.J. & Schmittgen T.D. (2001). The 2−ΔΔCT method. *Methods* 25:402–408. https://doi.org/10.1006/meth.2001.1262
- Bustin S.A. et al. (2009). The MIQE guidelines. *Clinical Chemistry* 55:611–622. https://doi.org/10.1373/clinchem.2008.112797

### Phylogenetics

- Katoh K., Standley D.M. (2013). MAFFT. *Molecular Biology and Evolution* 30:772–780. https://doi.org/10.1093/molbev/mst010
- Capella-Gutiérrez S., Silla-Martínez J.M., Gabaldón T. (2009). trimAl. *Bioinformatics* 25:1972–1973. https://doi.org/10.1093/bioinformatics/btp348
- Wong T.K.F. et al. (2025). IQ-TREE 3. EcoEvoRxiv. https://doi.org/10.32942/X2P62N
- Minh B.Q. et al. (2020). IQ-TREE 2. *Molecular Biology and Evolution* 37:1530–1534. https://doi.org/10.1093/molbev/msaa015
- Kalyaanamoorthy S. et al. (2017). ModelFinder. *Nature Methods* 14:587–589. https://doi.org/10.1038/nmeth.4285
- Hoang D.T. et al. (2018). UFBoot2. *Molecular Biology and Evolution* 35:518–522. https://doi.org/10.1093/molbev/msx281
- Guindon S. et al. (2010). PhyML 3.0 and SH-aLRT. *Systematic Biology* 59:307–321. https://doi.org/10.1093/sysbio/syq010

## The software Everyome itself is built with

- **FastAPI** (https://fastapi.tiangolo.com), **Uvicorn** (https://www.uvicorn.org), **HTTPX**
  (https://www.python-httpx.org), **PyYAML** (https://pyyaml.org), **python-multipart** and **setproctitle**.
- **NumPy**: Harris C.R. et al. (2020). *Nature* 585:357–362. https://doi.org/10.1038/s41586-020-2649-2
- **SciPy**: Virtanen P. et al. (2020). *Nature Methods* 17:261–272. https://doi.org/10.1038/s41592-019-0686-2
- **pandas**: McKinney W. (2010). Proceedings of the 9th Python in Science Conference, 56–61.
  https://doi.org/10.25080/Majora-92bf1922-00a
- **Matplotlib**: Hunter J.D. (2007). *Computing in Science & Engineering* 9:90–95. https://doi.org/10.1109/MCSE.2007.55
- **seaborn**: Waskom M.L. (2021). *Journal of Open Source Software* 6:3021. https://doi.org/10.21105/joss.03021
- **openpyxl** (https://openpyxl.readthedocs.io) and **pytest** (https://pytest.org).
- **UMAP-JS** (PAIR, Google; Apache 2.0), bundled for the single-cell playground. https://github.com/PAIR-code/umap-js

## Design

- **Fonts**: all under the SIL Open Font License, served from **Fontsource** (https://fontsource.org); the logo uses
  **JetBrains Mono** (JetBrains) and **Playfair Display** (Claus Eggers Sørensen). Each font's licence ships with it in
  `everyome/static/fonts/`.
- **Themes**: each is drawn from the documented colouring of a cnidarian species. The Anthopleura theme's pink and
  green follow GitHub's **Primer** colours (MIT). https://primer.style
