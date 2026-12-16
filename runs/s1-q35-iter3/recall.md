# s1-q35-iter3: recall diagnostics

Gold articles are the demo answers' example PMIDs; other articles can be valid support.

| q | PMID | in corpus | initial-round rank | candidate pool | writer evidence | cited |
|---|---|---|---|---|---|---|
| PMT2_1 | 34248972 | yes | 130 | - | - | - |
| PMT2_1 | 29259203 | yes | 6 | yes | yes | yes |
| PMT2_2 | 31393946 | yes | 2 | yes | yes | yes |
| PMT2_2 | 34293069 | yes | 7 | yes | yes | - |
| PMT2_3 | 34025660 | yes | - | - | - | - |
| PMT2_3 | 36459240 | yes | - | - | - | - |
| PMT2_4 | 37516747 | yes | - | - | - | - |
| PMT2_4 | 37291214 | yes | - | - | - | - |
| PMT2_5 | 35544666 | - | - | - | - | - |
| PMT2_5 | 40796244 | yes | 10 | yes | yes | yes |
| PMT2_6 | 41066010 | yes | 18 | yes | - | - |
| PMT2_6 | 41379766 | yes | - | - | - | - |

of 11 gold articles in the corpus: initial top-30 5, candidate pool 5, writer evidence 4, cited 3

| q | action | new evidence spans | from articles new to the evidence | cited next answer | cited final answer |
|---|---|---|---|---|---|
| PMT2_1 | SEARCH_FACET:molecular alterations | 8 | 8 | 3 | 0 |
| PMT2_1 | READ_FULLTEXT:PMC8409022 | 0 | 0 | 0 | 0 |
| PMT2_2 | SEARCH_FACET:ApoE isoform-specific effects on HBV entry | 4 | 4 | 2 | 1 |
| PMT2_2 | SEARCH_FACET:HBV receptor interactions involving ApoE | 2 | 1 | 1 | 1 |
| PMT2_3 | SEARCH_FACET:VEGF in tumor microenvironment | 5 | 5 | 0 | 0 |
| PMT2_3 | READ_FULLTEXT:PMC11940796 | 2 | 1 | 0 | 0 |
| PMT2_4 | SEARCH_FACET:developmental origins of lung macrophages | 3 | 2 | 2 | 2 |
| PMT2_4 | READ_FULLTEXT:PMC10341920 | 1 | 0 | 1 | 1 |
| PMT2_5 | SEARCH_FACET:Guidelines for clinical decision-making | 4 | 4 | 1 | 1 |
| PMT2_5 | READ_FULLTEXT:PMC11805692 | 0 | 0 | 0 | 0 |
| PMT2_6 | READ_FULLTEXT:PMC6604485 | 1 | 0 | 1 | 0 |
| PMT2_6 | READ_FULLTEXT:PMC10453147 | 1 | 0 | 1 | 1 |

12 actions: 10 changed the writer's evidence, 8 had new evidence cited in the next answer, 6 in the final answer
