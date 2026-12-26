"""Offline, invented warehouse data only. The registry line is context, never a verdict."""
import copy
import unittest
from unittest.mock import patch
from medharness import study_binding as sb


class RegistrationTest(unittest.TestCase):
    trial = '(Supported by Warehouse Partners; ORBIT 41 Study ClinicalTrials.gov number, NCT00000011 .).'

    def lines(self, last=None, title='Rack labels'):
        return [dict(id='s#'+str(i), key='s', view='abstract' if i else 'title', text=t)
                for i,t in enumerate((title, 'Blue had 12 items and red had 9 items.', last or self.trial))]

    def proposed(self, **kw):
        return dict(findings=[dict(text='In the ORBIT 41 trial, blue had 12 items.', result=[2], context=[])], **kw)

    def test_new_name_is_verbatim_non_mutating_and_not_a_result(self):
        lines=self.lines();node=sb.graph(lines,self.proposed());before=copy.deepcopy(node)
        m=sb._registration_hint(lines,node)
        self.assertEqual(before,node);self.assertEqual(m['name'],'ORBIT 41')
        self.assertEqual(m['edges']['identity'],['s#2']);self.assertEqual(m['findings'],node['findings'])
        results,ctx,flags=sb.witness(m,m['findings'][0],{x['id']:x for x in lines})
        self.assertEqual(results,[lines[1]]);self.assertEqual(ctx,[lines[2]]);self.assertEqual(flags,[])
        with patch.object(sb,'ask',return_value=({'supported':False},None,None))as verify:
            verdict=sb.check(None,m,m['findings'][0],{x['id']:x for x in lines},'x')
            self.assertFalse(verdict['accepted']);verify.assert_called_once()
        self.assertIs(sb._registration_hint(lines,m),m)

    def test_opting_out_or_decode_error_never_populates_a_label(self):
        lines=self.lines()
        for q,err,expect in [(None,None,''),('What about an invented label?',None,'ORBIT 41'),('What about another name?','error','')]:
            with patch.object(sb,'ask',return_value=(self.proposed(),None,err)):
                self.assertEqual(sb.map_report(None,lines,question=q)['name'],expect)

    def test_denies_ambiguous_or_unattested_names(self):
        values=(self.trial.replace('ORBIT 41 Study ',''),self.trial.replace('ORBIT 41','ORBIT 41 and JET'),
                self.trial.replace('Warehouse Partners','A previous trial'),self.trial.replace('ORBIT 41','NCT00000020'),
                self.trial.replace('ORBIT 41','Trial'), 'Background: '+self.trial,self.trial+' NCT00000011',
                self.trial+' NCT00000012',self.trial.replace('ORBIT 41 Study','ORBIT 41 vs ORBIT 42'))
        for last in values:
            with self.subTest(last=last):
                lines=self.lines(last);node=sb.graph(lines,self.proposed());self.assertIs(sb._registration_hint(lines,node),node)
        for title in ('ORBIT 42 trial results','Pooled comparison','Systematic review of shelves','Two trials'):
            lines=self.lines(title=title);node=sb.graph(lines,self.proposed());self.assertIs(sb._registration_hint(lines,node),node)

    def test_do_not_override_existing_label_or_use_registration_as_result(self):
        lines=self.lines();node=sb.graph(lines,self.proposed(name='Rack labels',identity=1));self.assertIs(sb._registration_hint(lines,node),node)
        o=self.proposed();o['findings'][0]['result']=[3];node=sb.graph(lines,o);self.assertIs(sb._registration_hint(lines,node),node)
        o=self.proposed();o['findings'][0]['context']=[3];node=sb.graph(lines,o);m=sb._registration_hint(lines,node)
        self.assertEqual(m['findings'][0]['bindings']['identity'],['s#2']);self.assertNotIn('identity',node['findings'][0]['bindings'])

    def test_other_name_does_not_borrow_context(self):
        lines=self.lines();o=self.proposed();o['findings'][0]['text']='In the MOON 41 trial, blue had 12 items.'
        node=sb._registration_hint(lines,sb.graph(lines,o));_,c,flags=sb.witness(node,node['findings'][0],{x['id']:x for x in lines})
        self.assertFalse(c);self.assertIn('unanchored_study',flags)

    def test_never_borrow_a_prefix(self):
        for label in ('ORBIT 410', 'ORBIT 41-B', 'HIGHORBIT 41', 'ORBIT 41 II'):
            lines=self.lines();o=self.proposed();o['findings'][0]['text']=f'In the {label} trial, blue had 12 items.'
            node=sb.graph(lines,o);self.assertIs(sb._registration_hint(lines,node),node)

    def test_non_numeric_label_no_sponsor(self):
        lines=self.lines('(ORBIT ClinicalTrials.gov identifier: NCT00000011.)');m=sb._registration_hint(lines,sb.graph(lines,{}));self.assertEqual(m['name'],'ORBIT')


class CarryTest(unittest.TestCase):
    label = 'ORBIT 41'
    text = 'In the ORBIT 41 trial, blue had 12 items.'
    result = 'Blue had 12 items.'
    trial = RegistrationTest.trial

    def setUp(self):
        from medharness.pipeline import Harness, State
        self.state = s = State('rack', 'Warehouse colors')
        doc = s.docs['s'] = dict(key='s', pmid='s', title='Rack labels', year=2023,
                                 abstract=' '.join([self.result, 'Red had 9 items.', self.trial]))
        lines = Harness.spans_of(None, doc)
        s.spans = {sp['id']: sp for sp in lines}
        findings = [dict(text=lines[i]['text'], result=[i+1], context=[]) for i in (1, 2)]
        node = sb._registration_hint(lines, sb.graph(lines, dict(findings=findings)))
        self.node = dict(node, stage='study_map', error=None)
        s.events.append(self.node)
        s.answer = [dict(text=self.result, spans=['s#a0', 's#t']),
                    dict(text=lines[2]['text'], spans=['s#a1', 's#a2'])]
        s.evidence = list(s.spans)

    def proposal(self, text=None, uses=('U1',), change=None):
        from medharness import full_writer, registration_carry
        payload, aliases, _ = full_writer.project(self.state)
        sentence = dict(uses=list(uses), text=text or self.text)
        rows = full_writer.expand(payload, dict(sentences=[sentence]))
        if change:
            change(payload, aliases)
        args = self.state, payload, aliases, [sentence['uses']], rows
        before = copy.deepcopy(args)
        out, added = registration_carry.apply(*args)
        self.assertEqual(args, before)
        if not added:
            self.assertEqual(out, rows)
        else:
            self.assertEqual(out[0]['text'], sentence['text'])
            self.assertEqual(out[0]['source_ids'][:-1], rows[0]['source_ids'])
            self.assertEqual(aliases[out[0]['source_ids'][-1]], 's#a2')
        return added

    def test_exact_label_and_order(self):
        self.assertEqual(self.proposal(), [dict(position=1, original=['s#a0', 's#t'], added='s#a2')])
        self.assertTrue(self.proposal('ORBIT 41 reported 12 blue items.'))
        self.assertFalse(self.proposal(uses=('U1', 'U2')))  # already cited
        self.assertFalse(self.proposal(self.result))  # clean

    def test_abstain_on_collision_quantity_or_time(self):
        for label in ('ORBIT', 'orbit 41', 'ORBIT-41', 'ORBIT 41A', 'ORBIT 410', 'ORBIT 41-B',
                      'HIGHORBIT 41', 'ORBIT 41 II', 'ORBIT 41 extension', 'ORBIT 41/42'):
            with self.subTest(label=label):
                self.assertFalse(self.proposal(self.text.replace(self.label, label)))
        for tail in ('41 items.', '41.0 items.', '４１ items.', '12 items at week 41.',
                     '12 items in year 41.', '12 items in the JET study.', '12 items in ORBIT 41.',
                     '12 items in a pooled analysis.', '13 items.'):
            with self.subTest(tail=tail):
                self.assertFalse(self.proposal(self.text.replace('12 items.', tail)))
        self.assertFalse(self.proposal('In ORBIT 41, were there 12 items?'))
        self.assertFalse(self.proposal('In ORBIT 41 days passed.'))
        self.assertFalse(self.proposal('In ORBIT 41 trial participants moved 12 items.'))
        self.trial = self.trial.replace('Warehouse Partners', 'Warehouse 37')
        self.setUp()
        self.assertFalse(self.proposal(self.text.replace('12', '37')))

    def test_year_is_never_supplied_by_label(self):
        self.trial = self.trial.replace('41', '2021')
        self.setUp()
        self.assertTrue(self.proposal(self.text.replace('41', '2021')))
        self.assertFalse(self.proposal('In ORBIT 2021, blue had 12 items in 2021.'))

    def test_replay_and_addresses(self):
        for mutate in (
            lambda n: n.update(error='failed'),
            lambda n: n.update(name='JET 41'),
            lambda n: n.update(registrations={'NCT00000012': ['s#a2']}),
            lambda n: n['edges'].update(identity=['s#a1']),
            lambda n: n['edges'].update(conditions=['s#a2']),
            lambda n: n['sources'].pop(),
            lambda n: n['findings'][0].update(result=['s#a2']),
            lambda n: n['findings'].pop(0),
            lambda n: n['findings'][1].update(text='The MOON trial found 9 red items.'),
            lambda n: self.state.events.insert(0, dict(stage='scope_pool')),
            lambda n: self.state.events.insert(0, dict(stage='report_read', key='s', sources=[])),
            lambda n: self.state.events.append(n),
            lambda n: self.state.events.append(dict(n, key='b')),
            lambda n: self.state.docs['s'].update(abstract=self.trial + ' ' + self.result),
            lambda n: self.state.evidence.remove('s#a2'),
            lambda n: self.state.answer[1]['spans'].pop(),
        ):
            with self.subTest(mutate=mutate):
                self.setUp()
                mutate(self.node)
                self.assertFalse(self.proposal())

    def test_foreign_paper_and_stale_projection(self):
        self.assertFalse(self.proposal(change=lambda p, a: a.update(S1='s#a2', S2='s#a2')))
        self.assertFalse(self.proposal(change=lambda p, a: p['sources']['S1'].update(text='Other')))
        s = self.state
        s.spans['s#a9'] = dict(s.spans.pop('s#a2'), id='s#a9')
        s.answer[1]['spans'][-1] = s.evidence[-1] = self.node['sources'][-1] = 's#a9'
        self.node['edges']['identity'] = self.node['registrations']['NCT00000011'] = ['s#a9']
        self.assertFalse(self.proposal())
        self.setUp()
        s = self.state
        s.docs['b'] = dict(s.docs['s'], key='b', pmid='b')
        s.spans['b#a0'] = dict(s.spans['s#a0'], id='b#a0', key='b')
        s.answer[0]['spans'] = ['b#a0']
        self.assertFalse(self.proposal())
        self.assertFalse(self.proposal(uses=('U1', 'U2')))

    def test_mixed_positions(self):
        from medharness import full_writer, registration_carry
        payload, aliases, _ = full_writer.project(self.state)
        sentences = [dict(uses=['U1'], text=t) for t in (self.result, self.text, 'Blue had 41 items.')]
        rows = full_writer.expand(payload, dict(sentences=sentences))
        out, added = registration_carry.apply(self.state, payload, aliases, [['U1']] * 3, rows)
        self.assertEqual(added, [dict(position=2, original=['s#a0', 's#t'], added='s#a2')])
        self.assertEqual(out[::2], rows[::2])

    def test_writer_gates_and_export(self):
        from types import SimpleNamespace
        from medharness import export, full_writer

        def deliver(carry=True, conditioned=True, local=True, reject=False, relation=True):
            s = copy.deepcopy(self.state)
            option = dict(enabled=True, order='uses_first', revision='preserve_explicit',
                          relation_completion=relation, carry_registration=carry)
            h = SimpleNamespace(cfg=dict(full_writer=option, study_binding=dict(question_conditioned=conditioned)))
            calls = {}
            replies = dict(write=dict(sentences=[dict(uses=['U1'], text=self.result)]),
                           complete=dict(sentence1=self.text),
                           local=dict(sentences=[dict(index=1, supported=local, defect='')]),
                           whole=dict(reject=[1] if reject else [], residual_safe=True, defect=''))

            def backend(tag, raw):
                calls[tag] = raw
                return dict(value=replies[tag], finish='stop', prompt=1, completion=1)

            full_writer.deliver(h, s, backend=backend)
            return s, s.events[-1], calls

        s, log, calls = deliver()
        self.assertEqual(list(calls), ['write', 'complete', 'local', 'whole'])
        self.assertEqual(log['carry_registration'], self.proposal())
        self.assertEqual(log['final_indices'], [1])
        self.assertEqual(s.answer, [dict(text=self.text, spans=['s#a0', 's#t', 's#a2'])])
        self.assertFalse(export.verbatim_issues(s))
        row = export.render(s, 'warehouse', 'inventory')
        self.assertIn(self.trial, row['references'][0]['ref_excerpt'])
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1'])
        for kw in (dict(carry=False), dict(carry=1), dict(conditioned=False), dict(relation=False)):
            _, off, requests = deliver(**kw)
            self.assertEqual(requests, {k: calls[k] for k in ('write', 'complete')})
            self.assertEqual(off['flags'], [['unlocated_number']])
            self.assertNotIn('carry_registration', off)
        for kw in (dict(local=False), dict(reject=True)):
            s, veto, _ = deliver(**kw)
            self.assertTrue(veto['fallback'])
            self.assertEqual(veto['final_indices'], [])
            self.assertEqual(s.answer, self.state.answer)


if __name__=='__main__':unittest.main()
