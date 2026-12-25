"""Separate CPU prereq, local tokenizer + xgrammar; no model loaders, service or actual replies."""
from pathlib import Path as P
import sys,os,json,hashlib
assert not os.environ['CUDA_VISIBLE_DEVICES'] and sys.flags.isolated and sys.dont_write_bytecode and __debug__ and os.environ['HF_HUB_OFFLINE']=='1';sys.path.insert(0,str(P.cwd()));import intake as t
t.roots()
def fence(e,a):
 if e in ('socket.connect','socket.sendto','socket.getaddrinfo','os.system','os.exec')or e=='open' and str(a[0]).endswith(('.safetensors','.bin','.pt')):raise PermissionError(e)
sys.addaudithook(fence)
from transformers import AutoTokenizer
import xgrammar as x
from jinja2.sandbox import ImmutableSandboxedEnvironment as Env
from tokenizers import Tokenizer
import torch
assert not torch.cuda.is_initialized();root=t.D/'a100-models/qwen';assert t.H((root/'tokenizer.json').read_bytes())=='5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42';cfg=t.J((root/'config.json').read_bytes());tok=AutoTokenizer.from_pretrained(str(root),local_files_only=True,trust_remote_code=False);info=x.TokenizerInfo.from_huggingface(tok,vocab_size=cfg['text_config']['vocab_size'],stop_token_ids=[tok.eos_token_id]);compiler=x.GrammarCompiler(info,max_threads=2);tpl=Env(trim_blocks=True,lstrip_blocks=True,extensions=['jinja2.ext.loopcontrols']).from_string(t.read(root/'chat_template.jinja','a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715').decode());enc=Tokenizer.from_file(str(root/'tokenizer.json'));t.setup();p=t.paired;old=t.D/'cmp25-pair-G-00';last=t.J(t.read(old/'freeze.lock','0dd61679ef970b88baa1059fc62449b75cc50cc8fdcd9e0aeca50aeebdf82871'));out={}
for slot,prior in zip(t.slots+[('B4','W16_EXT_06','d013ddf205e321a54020c1cbcbac2841da6c1ed22eba3233c5850665fa091424')],last['rows'],strict=True):
 rel,s,cf,row=t.inspect(*slot);assert all(row[k]==prior[k]for k in ('control','input','events','pair','source','slot'));state=p._state(t.api,s);control,proposal,sch,target=p._w1(t.api,state,cf['full_writer'],'pair_structure');base=t.A if slot[0].startswith('A') else t.B;f=base/'r2-first'/slot[1]/'public';z=t.J(t.read(f/'settled.lock',slot[2]));calls=t.J(t.read(f/'bill.json',z['bill']))['calls'];tr=t.J(t.read(f/'trace.json',z['trace']));check=t.pg.verify_delivery(state,dict(tr,events=state.events+tr['events'][-5:]),structured=False);assert list(check['request_sha256'].values())==[calls['W'+str(j)]['request']for j in range(1,5)];print(slot[0],row['delta'],list(check['request_sha256']),check['pair_positions']);
 if not row['pair']:assert control==proposal;continue
 pair=row['pair'];a,b=map(t.J,(control,proposal));assert a['messages'][1]==b['messages'][1]and sch==b['response_format']['json_schema']['schema'];t.api.validator.check_schema(sch);n=len(enc.encode(tpl.render(messages=b['messages'],add_generation_prompt=True,enable_thinking=False),add_special_tokens=False).ids);direct=tok.apply_chat_template(b['messages'],tokenize=True,add_generation_prompt=True,enable_thinking=False,return_dict=False);assert n==len(direct);g=compiler.compile_json_schema(json.dumps(sch),any_whitespace=True);used=0
 for choice in [dict(decision='skip'),dict(decision='describe',uses=pair,text='Two warehouses reported different counts.')]:
  value=dict(relation=choice,sentences=[dict(uses=[pair[0]],text='The first depot reported more tiles.')]);t.api.validator(sch).validate(value);line=json.dumps(value,separators=(',',':'));m=x.GrammarMatcher(g);assert m.accept_string(line)and m.is_completed();m=x.GrammarMatcher(g);assert all(m.accept_token(v)for v in tok.encode(line,add_special_tokens=False)) and m.is_completed();assert m.accept_token(tok.eos_token_id) and m.is_terminated();used+=1
 assert not x.GrammarMatcher(g).accept_string('{"relation":{"decision":"force"}');out[slot[0]]=dict(sha=row['guided'],pair=pair,tokens=n,paths=used,schema=t.H(p._encode(sch)))
assert not torch.cuda.is_initialized() and list(out)==['A4','B1'];b=(json.dumps(out,sort_keys=True,separators=(',',':'))+'\n').encode();print(out,t.H(b));dest=P('offline.json');assert not dest.exists()or dest.read_bytes()==b
if not dest.exists():dest.open('xb').write(b)
