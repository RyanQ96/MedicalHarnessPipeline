# ES6 — One methods sentence: better design evidence, little net advantage in attribution

**The methods rule did not clear the preregistered gate.** It established random assignment and both arms for 8/11 anchors, but only 3/11 were also applicable to the requested experiment. Against question cues it gained two complete links and lost one. Only one of six questions improved on net. This does not establish an advantage over the historical system.

[Protocol](protocol.md), [rubric](rubric.md) and [frozen rules](pack.py) `736c9e4` · [masked packets](packets.json) and [source ledger](mapping.json) `4798bcf` · [Reader A](reader_a.json) `f3211ed` · [Reader B](reader_b.json) · [results and transitions](results.json).

## Denominator and intervention

Only hash-verified W11 D traces were used; no previous judgments, answer text or scores entered selection. Six of 24 retired development questions explicitly mention randomization. The pre-outcome `study_map` nominations gave 74 distinct structurally eligible numeric abstract anchors in 33 papers. The first such nomination per report was fixed before grading. None shared a PMID with ES4/5's six reports. This is a different report panel, **not** unseen questions or independent medical validation.

Seven papers were excluded for publication year, one for a linked cluster and 14 for the two-per-question limit. Q12 contributed only one paper: two 2018 reports have different NCT identifiers, but the 2020 report `32539440` lists both. It was itself excluded by year but the frozen graph over all structural reports linked the two. This may overmerge distinct trials. Four retained papers have no identified NCT (`29320646`, `10793162`, `15106222`, `18675689`); shared trials, aliases and review overlap may remain. In particular, similar ventilation interventions are not proof of separate experiments. Count these as 11 operational clusters, not 11 known independent trials.

**We stripped context.** 32/33 first nominations and all 11 selected anchors originally carried supporting lines (27 total in the selected panel). B is the result alone, not the W11 baseline. N adds the nearest line, Q uses the frozen ES4 question-token rule, M counts five equally weighted methods cue families with distance ties. Each draws one non-title line from the same already exposed abstract batch. No new retrieval. Equal line budgets are not equal character or computation budgets.

## Outcome

R = an actual measured result. D = explicit randomization and the relevant arms. L = same experiment and applicable local finding. Only R+D+L supported by **both** readers counts. S/U/C denote supported, unresolved and explicitly incompatible. The initial nine U anchors provide the gain denominator; the two C anchors are not year exclusions.

| Condition | R / D / L supported, of 11 | Joint S / U / C | Common U → S | Added characters | Added line in old context |
|---|---:|---:|---:|---:|---:|
| B · stripped | 11 / 1 / 0 | 0 / 9 / 2 | — | 0 | — |
| N · nearest | 11 / 3 / 0 | 0 / 9 / 2 | 0/9 | 2,115 | 5/11 |
| Q · question cues | 11 / 4 / 2 | 2 / 7 / 2 | 2/9 | 2,291 | 2/11 |
| M · methods cues | 11 / 8 / 3 | 3 / 6 / 2 | 3/9 | 2,476 | 6/11 |

| Question | PMID: joint signs in B / N / Q / M order | Net M vs N | Net M vs Q |
|---|---|---:|---:|
| 03 PCI | `29103656 UUSU`, `38015442 UUUS` | +1 | 0 |
| 10 meniscus | `24369076 UUUU`, `23506518 UUUU` | 0 | 0 |
| 12 latent TB | `30067931 UUSS` | +1 | 0 |
| 13 IVF | `27509101 UUUU`, `29320646 UUUU` | 0 | 0 |
| 15 intensive care | `10793162 UUUS`, `15106222 CCCC` | +1 | +1 |
| 16 gastric cancer | `18675689 CCCC`, `29800546 UUUU` | 0 | 0 |

M and N differed on all 11 choices. M and Q differed on ten, including eight initially U; on these eight, M resolved two and Q one. Both chose `30067931#a2` on Q12. Q and N coincided only on `10793162#a4`. Thus 44 slots reduced to 42 unique packets. The gate required ≥2 net gains and ≥2 questions improved against **each** comparator: M passed against N (+3, three questions), failed against Q (+1, one question). M cost 185 more characters than Q. Two of M's three supporting lines were already carried (`30067931#a2`, `10793162#a2`). No arm re-evaluated the original full context.

### Why the difference matters

* **Q03:** Q supplied the named randomized ORBITA methods (`29103656#a2`); M supplied allocation after medication optimization but not the trial name or stable-angina population. On `38015442` the opposite happened: M's `#a2` established randomized PCI vs placebo for stable angina, applicable to the anchor's 12-week symptom scores. A stronger design cue can lose a useful identifier.
* **Q15:** M supplied the ARDS population for the randomized volume trial's measured ventilator-free days. On the other report, a selection criterion about randomized trials could not turn day-28 protective-ventilation mortality into the requested discharge outcome. On Q16 a randomized eradication design likewise could not make a gastrointestinal adverse-event result answer gastric cancer risk. Both incompatibilities persisted under every arm. No originally U item became an agreed C. On IVF the missing cohort or embryo criteria still mattered.
* **Limits:** no reader S/C or S/U joint disagreement or cross-condition S↔C reversal. There was no baseline S to test preservation. The two agent reviewers agreed on R and D in 42/42 unique packets and L in 40/42. Both L disagreements (`6767b3e8e6`, `90dfb9db15`) concerned meniscus eligibility or endpoint specificity; D remained U. Joint agreement is not proof of correct binding, especially with no clinical gold. The structural marker happened to yield all R=S and provides no evidence on rejecting design-only anchors.

## Reproduce

```sh
D=research/methods_transfer
PY=/home/qiurui96/MedicalHarness/.venv/bin/python
CUDA_VISIBLE_DEVICES="" "$PY" -B "$D/pack.py" /home/qiurui96/MedicalHarness/data/w11 --check
CUDA_VISIBLE_DEVICES="" "$PY" -B "$D/score.py" --check
```

The packer streams only named D members into the analysis without extracting the archive to disk. It records event and finding order, unique within-abstract offsets, old context IDs and cluster decisions. Each reader sealed all codes before exchange. Both materials and tallies reproduced byte-for-byte. Zero model calls or training; no competition code or prior results changed.
