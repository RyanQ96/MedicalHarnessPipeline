"""CPU lifecycle and reconstruction fixtures. Never initialize CUDA or a listener."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from scripts import full_writer_inputs as cfg, full_writer_service as s, preserve_upstream as run
from scripts.p5_blind import line, seal, signature


class Guard(unittest.TestCase):
    def test_limits(self):
        record = dict(uuid="card",pids=[42],free=s.AFTER_G)
        s.verify(record,"card",s.AFTER_G,{42})
        for args in (("other",s.AFTER_G,{42}),("card",s.AFTER_Q,{42}),("card",s.AFTER_G,set())):
            with self.assertRaises(ValueError):
                s.verify(record,*args)

    def test_oom_and_ready(self):
        ready,fail = Event(),Event()
        s.watch(io.BytesIO(b"Server is ready to serve\n"),ready,fail)
        self.assertTrue(ready.is_set())
        self.assertFalse(fail.is_set())
        s.watch(io.BytesIO(b"CUDA out of memory\n"),ready,fail)
        self.assertTrue(fail.is_set())

    def test_server_limits_and_paths(self):
        with TemporaryDirectory() as d:
            models = set()
            for m,port in s.PORTS.items():
                with patch.object(s.base, "_launch_args",return_value=(
                        ["sglang","--mem-fraction-static","0.68"], {})):
                    args,env = s.allocation(m,Path(d),"card")
                self.assertIn(s.FRACTION[m],args)
                self.assertEqual(args[args.index("--max-total-tokens")+1],"98304")
                self.assertEqual("--max-mamba-cache-size" in args,m==s.QWEN)
                models.update([port,port+100])
            self.assertEqual(len(models),4)
            env=s.client_env("card",d)
            self.assertEqual(env["CUDA_VISIBLE_DEVICES"],"card")
            self.assertEqual(env["PYTHONPATH"].split(":")[0],str(cfg.MAIN))
            self.assertEqual(env["HF_HUB_OFFLINE"],"1")

    def test_error_attempts_and_dangling_start_count(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            seal(root/"attempts/requests/00001.request",dict(request="synthetic"))
            row=dict(index=1,qid="q",ordinal=1,request=cfg.digest(root/"attempts/requests/00001.request"),
                     model="example",status=None)
            seal(root/"attempts/starts/00001.json",row)
            seal(root/"attempts/00001.json",dict(row,error="Timeout",finish=None,prompt=None,completion=None))
            seal(root/"attempts/receipts/00001.json",dict(row,error="Timeout",finish=None,prompt=None,completion=None))
            seal(root/"attempts/starts/00002.json",dict(index=2,qid="q",ordinal=2))
            stats=run.usage(root,["q"])
            self.assertEqual(stats["attempts"],2)
            self.assertEqual(stats["failures"],{"Timeout":1,"unfinished":1})
            with self.assertRaises(ValueError):
                run.usage(root,["different"])

    def test_raw_cli_roundtrip(self):
        from medharness.pipeline import State
        from medharness import export
        questions=[dict(info_need_id=str(i),info_need="Example"+str(i)) for i in range(6)]
        config=dict(team_id="team",submission_id="sample",export=dict(citation_field="record_id"))
        with TemporaryDirectory() as d:
            root=Path(d)
            pub=root/"paper"
            folder=root/"run"
            seal(pub/"assets.json",dict(runtime=signature(config)))
            seal(folder/"manifest.json",dict(git=dict(commit=cfg.BASELINE),n=6,errors=1,config=config,plans_from=None))
            seal(root/"closed.json",dict(elapsed=0))
            answers=[]
            for i,q in enumerate(questions):
                if i==5:
                    answers.append(export.empty_row(str(i),q["info_need"],"team","sample"))
                    continue
                state=State(str(i),q["info_need"])
                state.log("plan",1)
                state.log("reconsider_action",1)
                seal(folder/"traces"/(str(i)+".json"),dict(state.to_json(),verbatim_issues=[]))
                answers.append(export.render(state,"team","sample"))
            (folder/"answers.jsonl").write_text("".join(line(a)+"\n" for a in answers))
            (folder/"errors.jsonl").write_text(line(dict(qid="5",error="example"))+"\n")
            with patch.object(cfg,"questions",return_value=questions),patch.object(cfg,"DATA",pub):
                report=run.inspect(root)
                self.assertEqual(len(report["states"]),5)
                self.assertEqual(report["errors"],["5"])
                answers[0]["response_str"]="tainted"
                (folder/"answers.jsonl").write_text("".join(line(a)+"\n" for a in answers))
                with self.assertRaises(ValueError):
                    run.inspect(root)

    def test_reject_unsafe_or_extra_fields(self):
        q=dict(info_need_id="id_1",info_need="Synthetic prompt")
        for row in (dict(q,answer="hidden"),dict(q,info_need_id="../attack"),dict(q,info_need="   ")):
            with self.assertRaises(ValueError):
                cfg.questions(line(row).encode())
        with self.assertRaises(ValueError):
            cfg.questions((line(q)+"\n"+line(q)).encode())

    def test_shard_lengths(self):
        for n in [1,6,110,116,117]:
            raw="".join(line(dict(info_need_id=str(i),info_need="Synthetic"+str(i)))+"\n" for i in range(n)).encode()
            if n==117:
                with self.assertRaises(ValueError):
                    cfg.questions(raw)
            else:
                self.assertEqual(len(cfg.questions(raw)),n)
