"""Reproduce an interrupted launch on synthetic states only, with both network and GPU denied."""
import sys
import unittest
from unittest.mock import patch
from scripts import writer_admission_continuation as recovery
from scripts import writer_delivery_run as run
import test_writer_staged as staged


class GPTOnly(unittest.TestCase):
    def setUp(self):
        fake = staged.StagedExecution()
        fake.setUp()
        self.addCleanup(fake.doCleanups)
        self.fake = fake
        self.root = fake.root
        self.args = ['continuation','check','--source',str(self.root),'--supplement-sha',run.digest(self.root/'execution.sha256')]
        (self.root/'continuation.sha256').write_bytes(b'')
        self.args[-1] = run.digest(self.root/'continuation.sha256')
        run.seal(self.root/'plan.json',run.stamp('synthetic',fake.items))
        def stop_at_gpt(model, stage, job):
            if stage == 2:
                raise RuntimeError('EADDRINUSE')
            return fake.stub(model,stage,job)
        with patch.object(run,'serve',stop_at_gpt), self.assertRaisesRegex(RuntimeError,'EADDRINUSE'):
            run.execute(fake.items,fake.cfg,True)
        self.assertEqual(len(fake.sent),12)
        self.first=recovery.continuation_guard(self.root)
        prior={name:run.digest(self.root/name) for name in ('writers.lock','plan.json','start.lock')}
        for ctx in [patch.multiple(recovery, BASE=self.root, RECOVERY=self.root/'admission_continuation',
                    EXECUTION=run.digest(self.root/'execution.sha256'), PRIOR=prior, WRITERS=prior['writers.lock']),
                    patch.object(recovery,'empty_ports'),patch.object(run,'plan',return_value=(fake.items,fake.cfg)),
                    patch.object(sys,'argv',self.args)]:
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_continue_only_untouched_roles(self):
        recovery.main()
        self.assertEqual(len(self.fake.sent),12)
        self.args[1]='dispatch'
        def only_gpt(model,stage,job):
            self.assertEqual((model,stage,run.PORTS[model]),(run.GPT,2,31162))
            self.assertEqual(run.OUT,self.root/'admission_continuation')
            return self.fake.stub(model,stage,job)
        with patch.object(run,'serve',only_gpt):
            recovery.main()
        self.assertEqual(len(self.fake.sent),36)
        self.assertTrue(all(not name.endswith('.write') for name in self.fake.sent[12:]))
        self.assertEqual(self.first,recovery.original_files(self.root))
        self.assertEqual(run.load(self.root/'results.lock')['order'],self.fake.sent)
        with self.assertRaises(ValueError):
            recovery.main()
        self.args[1]='replay'
        with patch.object(run,'serve',side_effect=AssertionError('No live replay')):
            recovery.main()
        self.assertEqual(len(self.fake.sent),36)

    def test_partial_prior_attempt_aborts(self):
        (self.root/'calls/1.B1.local.start').touch()
        with self.assertRaises(ValueError):
            recovery.main()
        self.assertEqual(len(self.fake.sent),12)

    def test_corrupt_response_aborts(self):
        (self.root/'calls/1.B1.write.json').write_bytes(b'{}')
        with self.assertRaises(ValueError):
            recovery.main()
        self.assertEqual(len(self.fake.sent),12)

    def test_failed_local_is_not_retried(self):
        self.fake.failures={'1.B1.local'}
        self.args[1]='dispatch'
        recovery.main()
        self.assertEqual(len(self.fake.sent),35)
        self.assertNotIn('1.B1.whole',self.fake.sent)
        self.assertTrue(run.load(self.root/'outputs/1.json')['candidates']['B1']['outcome']['fallback'])
