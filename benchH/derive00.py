"""Generate a new, narrowly changed G2 meter without touching the original G experiment."""
from pathlib import Path as P
import hashlib,os,sys
Q=P.cwd();D=Q.parent;G=D/'cmp25-pair-G-00';I=D/'cmp25-w1-paired-offline';os.umask(0o077);assert Q==P.home()/'MedHarnessCompute/cmp25-pair-structure-00' and not (Q/'assigned').exists() and not (Q/'freeze.lock').exists() and __debug__
H=lambda b:hashlib.sha256(b).hexdigest()
def read(f,h):
 b=f.read_bytes();assert H(b)==h and f.resolve()==f;return b.decode()
def save(name,s):
 f=Q/name;b=s.encode();compile(s,name,'exec');assert not f.exists()or f.read_bytes()==b
 if not f.exists():f.open('xb').write(b)
 print(name,H(b));return H(b)
def one(s,x,y):assert s.count(x)==1,x;return s.replace(x,y)
pin='de4b85a0dcc75b03a66edca74f8e628f6315c3da54bbcb38c8b335cff74daf16';src=read(I/'paired.py',pin)
src=one(src,'OPTIONS = ("pair_guide@cf55a72", "clinical_measure@55f7cfd")','OPTIONS = ("pair_structure@a3c164e",)')
src=one(src,'optional = {"pair_guide",','optional = {"pair_structure", "pair_guide",')
src=one(src,'api.science.instruction if flag == "pair_guide" else api.science.request,','api.science.request, api.science.lower, api.science.verify_delivery, api.science.pair_guide.instruction,')
src=src[:src.index('    if flag == "pair_guide":')]+'''    _check(flag == "pair_structure", "structural mode only")
    text, spec, pair, reason = api.science.request(state, payload, aliases, excluded)
    selected = p.wire("write", text, payload, spec)
    _check(bool(pair) == (selected != control), "structure treatment")
    target = dict(pair=pair)
'''+src[src.index('    _check(before == _encode([payload, aliases, excluded, schema])'):]
src=one(src,'return control, selected, schema, target','return control, selected, spec, target')
src=one(src,'    summary = dict(original=state.answer, prior_evidence=state.evidence, order="uses_first",','''    # Independently bind the native optional relation; never auto-attach any card.
    expected = api.science.reconstruct(state)
    pair = expected["pair"]
    _check(expected["eligible"] and expected["structured_w1_sha256"] == _sha(selected)
           and len(pair) == 2 and pair[0] != pair[1], "ineligible")
    choice = draft["relation"]
    _check(list(draft) == ["relation", "sentences"], "decision order")
    rest = draft["sentences"]
    _check(all(set(row["uses"]) != set(pair) for row in rest), "duplicate position")
    if choice["decision"] == "skip":
        _check(list(choice) == ["decision"], "skip")
        lowered = rest
        position = None
    else:
        _check(list(choice) == ["decision", "uses", "text"] and choice["decision"] == "describe"
               and choice["uses"] == pair and choice["text"].strip(), "choice")
        lowered = [dict(uses=choice["uses"], text=choice["text"])] + rest
        position = 1
    _check(1 <= len(lowered) <= 10, "combined length")
    draft = dict(sentences=lowered)
    decision = dict(offered=pair, decision=choice["decision"], position=position, selected=choice.get("uses", []))
    summary = dict(pair_structure=decision, original=state.answer, prior_evidence=state.evidence, order="uses_first",''')
src=one(src,'    targets = dict(targets)','    targets = dict(targets, choice=verdict["pair_structure"])')
src=one(src,'    _terminal(state.events[size:], attempts, verdict)','''    _terminal(state.events[size:], attempts, verdict)
    audit = api.science.verify_delivery(snapshot, state, structured=True)
    _check(audit["request_sha256"] == {r["step"]:r["request"] for r in attempts}
           and audit["decision"] == verdict["pair_structure"]["decision"]
           and audit["selected"] == verdict["pair_structure"]["selected"]
           and audit["final_indices"] == verdict["final_indices"], "audit drift")''')
new=save('paired.py',src)
s=read(G/'intake.py','71c7b434b54b2dddb0f52f3f815d721f36196864995fa6ad74142a4496843330')
for a,b in [('clinical-pair-guide-25','clinical-pair-structure-25'),('cmp25-pair-G-00','cmp25-pair-structure-00'),("I=D/'cmp25-w1-paired-offline'","I=Q"),('cf55a72b7d6ec27dfb02774d2e64004c1c66cc87','a3c164ee1fee8d7af7ced112ce45df6970367da7'),('6d592c84982dbeaaa8b1945f2f27f8fb7c2030f509f40adfebf5f2d1aec51d58','8438255d646cc347f1d71ff15c3e7e469e55ab688be1ea0e88d3f2a6ac21eacd'),(pin,new),('fe230af20f9bd99977d13692d978b42a766cbd4021b6f33ca8358727c90d8fee','8cd73c6460e33ccc9a2153f2b83bf4d1ced21f3dfd5a3698381e8c9db2155f09'),("['CLINICAL_PAIR_GUIDE.md','medharness/full_writer.py','medharness/pair_guide.py','tests/clinical_pair_guide_cpu.py']","['CLINICAL_PAIR_GUIDE.md','CLINICAL_PAIR_STRUCTURE.md','medharness/full_writer.py','medharness/pair_guide.py','medharness/pair_structure.py','tests/clinical_pair_guide_cpu.py','tests/clinical_pair_structure_cpu.py']"),('def setup():'," read(R/'medharness/pair_structure.py','722599c472aba44a90cde0bd51ede1fd2ea176f5bfee9c71e7fb46fff3879764')\ndef setup():"),('pair_guide as pg','pair_structure as pg'),("d['guided_w1_sha256']","d['structured_w1_sha256']"),('len(proposal)-len(control)<=1024','len(proposal)-len(control)<=3072')]:s=one(s,a,b)
s=s.replace("'pair_guide'","'pair_structure'");ip=save('intake.py',s)
if len(sys.argv)==1:sys.exit(0)
assert len(sys.argv)==2 and sys.argv[1]=='derive';import json
checks=json.loads((Q/'offline.json').read_bytes());assert list(checks)==['A4','B1']
s=read(G/'runner.py','82bc3e31d04d0356f26195830851b4d3d68bb63d929114b1e047f73ad90a9d7a');s=s.replace('cmp25-pair-G-00','cmp25-pair-structure-00').replace('71c7b434b54b2dddb0f52f3f815d721f36196864995fa6ad74142a4496843330',ip).replace('1a9382b0039ea3cc7248de9fbb84e67c5687bb2079a5c8f7f28b195daf934979','ee8b8141db0ca527134164f7609877433b6983632739bce05c3950f549079f79').replace("'pair_guide'","'pair_structure'").replace('CMP25-G-prefix-only','CMP25-G2-prefix-only').replace('1798200100<=time.time()<1798218000','1798203300<=time.time()<1798235000')
s=s[:s.index('TARGET=')]+"TARGET="+repr({k:(z['sha'],z['pair'],z['tokens'])for k,z in checks.items()})+"\n"+s[s.index('ASSETS='):]
s=one(s,"read(Q/'DESIGN.md',source['design']);", "read(Q/'DESIGN.md',source['design']);read(Q/'offline.json','"+H((Q/'offline.json').read_bytes())+"');read(D/'cmp25-pair-G-00/assigned/release.json','f3462741c4458364888cfbae3b10d52d84e5ada0e2b4d972a1ae3755d2099896');read(D/'cmp25-pair-G-00/post-G.json','b5d2d335ce7c99f8e883bd451591fa33c77f64c3d8c03ea6a444b89483841082');")
s=one(s,"assert a==b and post.startswith(pre);", "a_fmt=a.pop('response_format');b_fmt=b.pop('response_format');assert a==b and (key not in TARGET and post==pre and a_fmt==b_fmt or key in TARGET and post.startswith(pre.partition('\\n\\nReturn only a JSON object')[0])and list(b_fmt['json_schema']['schema']['properties'])==['relation','sentences'] and b_fmt['json_schema']['schema']==sch);")
s=one(s,"row['delta']==764","0<row['delta']<=3072");save('runner.py',s)
s=read(G/'trial00.py','b141ce8fc43028e78dc366662875d3264bb6ac417450abf0d276ca4d64ee9acb');s=s.replace("g.t.I/'test_cpu.py'","g.D/'cmp25-w1-paired-offline/test_cpu.py'").replace("'pair_guide'","'pair_structure'");s=one(s,'  if mode==\'timeout\'', '''  if self.step=='write':
   old=self.reply['value']['sentences'];joint=old.pop();choice=dict(decision='describe',uses=joint['uses'],text=joint['text'])
   if mode=='skip':choice={'decision':'skip'}
   if mode=='repeat':choice['uses']=['U1','U1']
   if mode=='backwards':choice['uses']=['U2','U1']
   if mode=='extra':old.append(joint)
   self.reply['value']=dict(relation=choice,sentences=old)
  if mode=='timeout\'''' );s=s.replace("[('valid',4)","[('skip',4),('repeat',1),('backwards',1),('extra',1),('valid',4)").replace("in('valid','empty')","in('valid','empty','skip')");save('trial00.py',s)
