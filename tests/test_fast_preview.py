"""CPU controls on fictional reports. A preview never counts as a selected result."""
from copy import deepcopy
from pathlib import Path
import unittest

from medharness import cli, export
from medharness.fast_preview import family, project, widths
from test_fast_core import REPORTS
from test_fast_whole import Keyed, Q, harness


def report(key, first, *rest, title='Materials and methods'):
    return dict(key=key, abstract='\n'.join([first,*rest]), passages={}, title=title)


def setup(*docs):
    mapping = {f'D{i}':d['key'] for i,d in enumerate(docs,1)}
    menu = {label:[2024,d['title'],'Group',family(d)[0][1]]
            for label,d in zip(mapping,docs,strict=True)}
    return {d['key']:d for d in docs}, menu, mapping


def change(d, *facets):
    return project(*setup(d),facets)['D1'][-1]


class PreviewTests(unittest.TestCase):
    def test_negative_result_is_an_eligible_whole_line(self):
        d = report('x','A survey of materials in the plant.','Noise did not affect yield.')
        self.assertEqual(change(d,'noise and yield'),'Noise did not affect yield.')

    def test_repeats_and_title_alone_do_not_add_information(self):
        d=report('x','Yield decreased during storage.','Yield yield yield!','Noise in storage.',
                 title='Noise in storage')
        self.assertEqual(change(d,'noise and yield in storage'), family(d)[0][1])

    def test_no_compensation_between_facets(self):
        d=report('x','Recovery took place in the quarry.','Heat pressure efficiency.')
        self.assertEqual(change(d,'recovery','heat pressure efficiency'),family(d)[0][1])

    def test_keep_old_on_equal_counts_and_numeric_only(self):
        d=report('x','Pressure increased.','Heat 28 93 100.')
        self.assertEqual(change(d,'pressure heat 28 93 100'),family(d)[0][1])

    def test_df_tie_and_first_best_in_source_order(self):
        d=report('x','Several sources were monitored.','Water pressure.','Zinc purity.','Purity zinc.')
        extra=report('y','Water pressure.')
        self.assertEqual(change(d,'water pressure zinc purity'),'Water pressure.')
        new=project(*setup(d,extra),['water pressure zinc purity'])
        self.assertEqual(new['D1'][-1],'Zinc purity.')

    def test_no_space_trading_or_filling_empty_slots(self):
        d=report('x','Cold.','Heat peak.')
        e=report('y','Many additional bytes available in this long cue.','Heat peak.')
        docs,menu,mapping=setup(d,e)
        menu['D2'][-1]=''
        self.assertEqual(project(docs,menu,mapping,['heat peak']),menu)

    def test_three_independent_byte_caps(self):
        for baseline,alt,level in [('Cold air.','Heat 風風.',0),
                                   ('Cold air.','"Heat" x.',1),
                                   ('Cold tones.', '"Heat" x.',2)]:
            with self.subTest(level=level):
                self.assertTrue(all(a<=b for a,b in zip(widths(alt)[:level],widths(baseline)[:level])))
                self.assertGreater(widths(alt)[level],widths(baseline)[level])
                self.assertEqual(change(report('x',baseline,alt),'heat'),baseline)

    def test_no_long_line_despite_available_bytes(self):
        d=report('x','風'*110+'.','Heat '+'z'*240+'.')
        self.assertEqual(change(d,'heat'),family(d)[0][1])

    def test_no_source_family_jump(self):
        d=report('x','Copper in a manufacturing plant.')
        d['passages']={'X:42':dict(text='Hot air moved.'),'X:43':dict(text='Heat decreased.')}
        self.assertEqual(change(d,'heat'),d['abstract'])
        d['abstract']=''
        d['passages']['X:42']['text']='Hot air in the manufacturing plant.'
        self.assertEqual(change(d,'heat'),'Heat decreased.')
        self.assertEqual(family(d)[1][0],'X:43')

    def test_order_metadata_and_report_isolation(self):
        a=report('r1','Several sites were studied.','Low yield.')
        b=report('r2','Study of metals.','Other conditions.')
        args=setup(a,b)
        before=deepcopy(args)
        new=project(*args,['low yield'])
        self.assertEqual(args,before)
        self.assertEqual(list(new),list(args[1]))
        self.assertEqual(new['D1'][:-1],args[1]['D1'][:-1])
        self.assertEqual(new['D2'],args[1]['D2'])
        self.assertEqual(new['D1'][-1],project(*setup(b,a),['low yield'])['D2'][-1])

    def test_lexical_gain_can_be_a_different_experiment_or_a_lost_condition(self):
        # Expected limitation: matching terms does not identify the study or its period.
        d=report('x','In the original test, loss fell at six months.',
                 'A separate test found heat loss.')
        self.assertEqual(change(d,'heat loss'),family(d)[1][1])

    def test_only_screen_changes_on_same_synthetic_selections(self):
        def trial(mode):
            h=harness()
            file='fast_preview.toml' if mode=='on' else 'fast_v3.toml'
            h.cfg['fast']=cli.load_config(Path(__file__).resolve().parents[1]/'configs'/file)['fast']
            if mode=='explicit':
                h.cfg['fast']['preview']='original'
            records=deepcopy(REPORTS)
            records[-1]['abstract']+='\nFailure rose in neither arm.'
            h.pubmed.search.side_effect=lambda *_: records
            b=Keyed(maximum=True)
            s=h.run('fixture',Q,fast_backend=b)
            self.assertEqual(s.events[-1]['status'],'delivered')
            self.assertEqual(s.events[-1]['reserved'],2944)
            return b,export.render(s,'test','dry')
        old,base=trial('off')
        same,control=trial('explicit')
        new,treated=trial('on')
        self.assertEqual(old.wires,same.wires)
        self.assertEqual(list(old.wires),list(new.wires))
        self.assertEqual([k for k in old.wires if old.wires[k]!=new.wires[k]],['screen'])
        self.assertEqual(base,control)
        self.assertEqual(base,treated)

    def test_unknown_option_before_backend(self):
        h,b=harness(),Keyed()
        h.cfg['fast']['preview']='bad'
        with self.assertRaisesRegex(ValueError,'preview'):
            h.run('fixture',Q,fast_backend=b)
        self.assertFalse(b.calls)


if __name__=='__main__':
    unittest.main()
