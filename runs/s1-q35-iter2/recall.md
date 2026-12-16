# s1-q35-iter2: recall diagnostics

Gold articles are the demo answers' example PMIDs; other articles can be valid support.

| q | PMID | in corpus | initial-round rank | candidate pool | writer evidence | cited |
|---|---|---|---|---|---|---|
| PMT2_1 | 34248972 | yes | 255 | - | - | - |
| PMT2_1 | 29259203 | yes | 15 | yes | yes | yes |
| PMT2_2 | 31393946 | yes | 2 | yes | yes | yes |
| PMT2_2 | 34293069 | yes | 23 | yes | - | - |
| PMT2_3 | 34025660 | yes | - | - | - | - |
| PMT2_3 | 36459240 | yes | - | - | - | - |
| PMT2_4 | 37516747 | yes | - | - | - | - |
| PMT2_4 | 37291214 | yes | - | - | - | - |
| PMT2_5 | 35544666 | - | - | - | - | - |
| PMT2_5 | 40796244 | yes | 32 | - | - | - |
| PMT2_6 | 41066010 | yes | 11 | yes | - | - |
| PMT2_6 | 41379766 | yes | - | - | - | - |

of 11 gold articles in the corpus: initial top-30 4, candidate pool 4, writer evidence 2, cited 2

| q | action | new evidence spans | from articles new to the evidence | cited next answer | cited final answer |
|---|---|---|---|---|---|
| PMT2_1 | SEARCH_FACET:ibrutinib resistance mechanisms | 8 | 8 | 0 | 0 |
| PMT2_1 | SEARCH_FACET:molecular alterations | 3 | 2 | 1 | 1 |
| PMT2_2 | SEARCH_FACET:ApoE isoform-specific effects on HBV entry | 5 | 4 | 1 | 1 |
| PMT2_2 | SEARCH_FACET:ApoE-mediated viral assembly and secretion | 7 | 6 | 1 | 1 |
| PMT2_3 | READ_FULLTEXT:PMC11940796 | 1 | 0 | 0 | 0 |
| PMT2_3 | READ_FULLTEXT:PMC8003808 | 2 | 0 | 2 | 2 |
| PMT2_4 | SEARCH_FACET:developmental origins of lung macrophages | 6 | 5 | 3 | 3 |
| PMT2_4 | READ_FULLTEXT:PMC10341920 | 1 | 0 | 0 | 0 |
| PMT2_5 | READ_FULLTEXT:PMC11805692 | 1 | 1 | 0 | 0 |
| PMT2_5 | READ_FULLTEXT:PMC4589917 | 0 | 0 | 0 | 0 |
| PMT2_6 | READ_FULLTEXT:PMC6604485 | 0 | 0 | 0 | 0 |
| PMT2_6 | SEARCH_COUNTER:counterevidence | 7 | 6 | 2 | 2 |

12 actions: 10 changed the writer's evidence, 6 had new evidence cited in the next answer, 6 in the final answer
