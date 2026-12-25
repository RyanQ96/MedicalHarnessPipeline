"""00 authorizer. Distinct from the inference process. Verify two sealed closures; no scores go into the handoff."""
from pathlib import Path as P
import sys,os,hashlib,json,subprocess as sp,time
Q=P(__file__).resolve().parent;D=Q.parent;A=D/'cmp25-r2-00';B=D/'cmp25-r2b-00';H=lambda b:hashlib.sha256(b).hexdigest();J=json.loads
os.umask(0o077);assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and P.cwd()==Q and not (Q/'assigned').exists();assert os.environ['AGENTCLOUD_SESSION_ID']=='97478af1-fe0a-4419-ba38-8c635991fbe8'
def read(f,h):
 assert f.resolve()==f;b=f.read_bytes();assert H(b)==h,f;return b
closure=A/'closure00.py';read(closure,'60d9766b7a82e2bbb5ca331904107211cba45de851f92f91abcb861f1aaed1ce');out={}
for g,d,pin,post_h in [('A',A,'c780d33b6ee726161bd65dee0da796d2e6b23c5037fa93093211e59cb00b63cc','1b407f2e1cf64ca4ec3665eaa5b2060d54ed741144db685628d5802c2ed3cd3c'),('B',B,'abb8c77a042ecff21b6e3fb891ea4186d36b7cefc325e248a114d499944c6d16','3ba4052cf685172ba7d17553cf830e168764bb67b08e98e292a14f439ed86e34')]:
 raw=read(d/('R2'+g+'-final.json'),pin);z=J(raw);assert z['group']==g and z['internal_release'] and z['all_valid']==4 and not z['usage']['unknown'];assert z['base']=='105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d';post=J(read(d/'post-r2-after-exit.json',post_h));assert post['settlement']==z['settlement'];hw=post['hardware'];assert (hw['ports'],hw['locks'],hw['weights'],hw['assets'])==(4,2,38,161)
 args=[];pins={}
 for i in '1234':
  u=z['slots'][i];assert u['shared'] is None and len(u['reads'])==2 and not u['writer_fallback'] and not u['scope_fallback'];args.extend([u['admission'],u['counts_sha']]);pins[u['qid']]=u['seal']
 assert sp.check_output([sys.executable,'-IBS',str(closure),g,z['entry'],z['settlement'],*args],cwd=d,timeout=60)==raw
 out[g]=dict(closure=pin,post=post_h,entry=z['entry'],settlement=z['settlement'],pins=pins)
b=(json.dumps(dict(arms=out,source_audit=H(P(__file__).read_bytes()),design=H(read(Q/'DESIGN.md','6d592c84982dbeaaa8b1945f2f27f8fb7c2030f509f40adfebf5f2d1aec51d58')),at=time.time()),sort_keys=True,allow_nan=False,separators=(',',':'))+'\n').encode()
with (Q/'sources.lock').open('xb') as f:f.write(b);f.flush();os.fsync(f.fileno())
print('A and B exactly reconciled; hidden labels not exported. SHA',H(b))
