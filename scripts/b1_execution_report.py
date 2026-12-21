"""Private offline execution record. Never open or infer a sealed judgment."""
from scripts.b1_execution_close import verify, check, bm, ROOT, file_hash
from scripts.q1_report import CSS, END, QA, table, detail, pretty
from scripts.q2b_report import STOP, verify_stop

LOCK = '5b36509b99227783162714540d4c839d5f2c8f90e30d591549dc4181c8ad641f'
HOME = ROOT/'data/assessment'


def render(data):
    check(bm._digest(data)==LOCK,'execution drift')
    verify_stop(STOP)
    source=data['upstream'];writers=data['additional_runs'];totals=data['dev_logical_tokens']
    out=[CSS,'''<header><small>MEDHARNESS • B1 • EXECUTION AND COST</small><h1>What ran, what it cost and what cannot be claimed</h1><p><strong>No promotion.</strong> The scoring protocol did not qualify, the confirmation run is incomplete and there is no sample comparison. Earlier development receipts are enough to audit cost, not to conclude that P1 won or lost.</p><nav><a href="#clocks">Per question</a><a href="#tokens">Deployment tokens</a><a href="#paid">Physical work</a><a href="#recovery">Recovery gaps</a></nav></header>
<h2>Context</h2><p>B1 uses 12 development questions (48 targets), 110 non-tuning confirmation questions (451 targets) and all six samples (27 sourced targets; 13 items retained but excluded). The parts remain separate. This is a post-run audit of generator receipts as of the S4 decision. It does not read the reserved answers’ reviews or present any outcome score for P1. No model inference was performed by this audit.</p>
<h2>Q&amp;A &amp; References</h2><h3 id="clocks">How long did one real question take?</h3><p>From the first model request start to the last metered request end, the 12 original runs have a <b>median lower bound of 373.76 s</b> and a nearest-rank p90 of <b>394.86 s</b>. The range is 363.47–402.93 s. This excludes work before and after those calls and assumes a stable host clock. Timings are not sums of overlapping event durations or the end-to-end cost of a separate P1 service.</p>''']
    details=[];arows=[]
    for b,name in [('devA','A:P1'),('devB','B:P1')]:
        orig=source[b];w=writers[name]
        for x,y in zip(orig['per_query'],w['per_query'],strict=True):
            check(x['slot']==y['slot'],'different slot')
            add=y['incremental_tokens'];details.append([b[-1]+str(x['slot']),x['attempts'],f"{x['first_to_last_s']:.2f}",f"{x['tokens']:,}",*[f"{add[k]:,}" for k in ('B0','B2','P')],f"{add['P']-add['B2']:+,}"])
        arows.append([b, f"{orig['tokens']:,}",*[f"{w['standalone_including_upstream'][k]:,}" for k in ('B0','B2','P')],f"{100*w['increment_over_original']:+.2f}%"])
    out.append(table(['Slot','O calls','O span ≥ s','O tokens','+ B0','+ B2','+ P1','P1 − B2'],details))
    out.append('''<p>“+” columns are incremental logical tokens, not seconds. Each includes the shared draft. The original six-worker CLI took 406.7 s (A) and 379.6 s (B), corresponding to 67.78 and 63.27 s per question in amortized throughput, not latency. Service-inclusive runs took 788.07 and 673.01 s. Each upstream run and each additional Writer run was a separate batch; no standalone P1 latency was measured. <a href="https://artifacts.internalmeta.com/a/2369691390498080">Clock definitions and component timing</a> · <a href="https://artifacts.internalmeta.com/a/1939371507059190">Timing archive</a></p>
<h3 id="tokens">Would the revised Writer be more expensive?</h3><p>For these 12 questions, P1 adds <b>111,672 tokens (+6.92%)</b> over the original. Compared with B2 it adds only <b>2,442 (+0.14%)</b>. The counts are derived from actual prompts and completions on the common input. They do not determine wall time, dollars or the 110-question cost gate.</p>''')
    arows.append(['All 12',*[f'{totals[k]:,}' for k in ('O','B0','B2','P')],f"{100*(totals['P']/totals['O']-1):+.2f}%"])
    out.append(table(['Cohort','O original','B0 draft','B2 revision','P1 preservation','P1 vs O'],arows))
    out.append('''<p>O is the full original. Each alternative adds a full shared draft and its own verification calls to that upstream work. B2 and P1 include a revision. The aggregates are alternative deployment estimates: never add all four columns together. P1 is the second preservation treatment, not the earlier P answer from the public development audit. Seven per-question deltas in the last column of the first table are negative and five positive; no constant token markup is assumed.</p>
<h3 id="paid">What physical work was counted?</h3><p>The following covers this B1 execution only, excluding external evaluation agents, offline checks, indexing and earlier research runs. Generator counters were reconciled to signed receipts; they are not an independent service invoice. Dev A P1 reuses 36 earlier calls, so only 18 new requests are charged in its row. Shared physical work is counted once.</p>''')
    actual=[]
    for name,x in [('Original A',source['devA']),('Original B',source['devB']),('Writer A • first P',writers['A:P']),('Writer A • P1 only',writers['A:P1']),('Writer B • P1 panel',writers['B:P1']),('Interrupted 36 • O only',source['part1']),('Total',data['physical'])]:
        actual.append([name,*[f'{x[k]:,}' for k in ('attempts','prompt','completion','tokens','length')],f"{x['elapsed_s']:.2f}" if 'elapsed_s'in x else '—'])
    out.append(table(['Run','Requests','Prompt','Completion','Tokens','Length stops','Batch s'],actual))
    out.append('''<p>All 4,902 requests have a completed receipt. Four reached the length limit. A batch can still fail after all earlier POSTs have returned. The interrupted batch consumed 3,617,000 tokens: 3,277,771 in cleanly saved slots and 339,229 in incomplete slots. There is no complete 36-answer export or comparison to score.</p>
<h3 id="recovery">Does an offline recovery check restore the benchmark?</h3><p>No. The original prefix has 28 cleanly saved states (3,062 calls), six partially usable request histories (109, 116, 35, 17, 12 and 3 calls) and two unstarted questions. Two post-failure trace files are not additional completed questions. The 36/36/38 split and six samples were checked against the public shards. Neither remaining confirmation shard nor the sample batch has an actual run. The preselected independent 12-question confirmation audit and the full cost, coverage, conflict and preference checks have no paired outputs.</p>
<p><b>What was verified:</b> 49 isolated recovery tests, the pinned 14-file code manifest, a CPU configuration check against the original 13,457-member archive and the original client’s transport check. Each prefix must match its own billed request bytes; the proposed controller allows within-question ordering changes for distinct request bytes. This is not a demonstration that the full pipeline reproduces all dependencies or that the live supervisor will remain healthy. The 292-response barrier must hold before any new request. Up to 1,308 new starts and 12,222 s including 240 s for shutdown are limits, not an authorization.</p>
<p><b>Unresolved integration:</b> the composite builder writes <code>original/provenance.json</code> and <code>bundle.lock</code>, but not the separately pinned <code>original_summary.json</code> required by <code>b1_release._shard</code>. The recovery root is not a drop-in release batch. Before any later release, independently reconcile old + new physical usage and finish bins, exclude replayed calls from duplicate billing, preserve both ledger identities and regression-test a versioned interface. Do not edit a sealed archive or treat this as an uninterrupted run.</p>
<p><b>Decision:</b> the <a href="https://artifacts.internalmeta.com/a/1693021399040469">S4 scientific audit</a> already blocks the real transfer. Even independently of that decision the full submission and acceptance evidence are absent. No recovery dispatch, no scoring of a partial intersection, no default change. <a href="https://artifacts.internalmeta.com/a/1221364123912937">Direction register</a></p>''')
    out.append(detail('Frozen release and interruption rules',pretty((ROOT/'docs/benchmark/B1-gate.md').read_text())+pretty((ROOT/'docs/benchmark/B1-recovery.md').read_text())))
    out.append(detail('Audit fingerprints', pretty(dict(execution=LOCK,review=STOP,source={k:x['lock'] for k,x in source.items()},writers={k:x['lock'] for k,x in writers.items()},continuation='90b7be08c23fcfb717925ff2ed8b5af73658ffa8ff1b5dc064a604a6138726f8'))))
    return ''.join(out)+'<footer>Development and offline integration evidence only • no official score.</footer>'+END


if __name__=='__main__':
    data=verify();html=render(data); print(QA().check(html));file=HOME/'B1-Execution-Decision.html'
    bm._seal(HOME/'execution-close.lock',data);bm._publish(file,html.encode());print(file_hash(file),file.stat().st_size)
