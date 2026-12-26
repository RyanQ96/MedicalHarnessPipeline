"""Only synthetic looms; no retrieval, scorer or network."""
from copy import deepcopy
import unittest

from .test_pairs import fixture, inputs, loom
from . import choices, report_routes as routes
from medharness import _writer_contract as wc


def dated(code='', **kw):
    s = fixture(code, **kw)
    s.question = 'Compare the reports from 2008 and 2022.'
    for key, year in zip(('spool', 'shuttle'), (2008, 2022)):
        s.docs[key].update(year=year, pub_types=['Randomized Controlled Trial'])
    return s


class Routes(unittest.TestCase):
    def unchanged(self, args):
        self.assertEqual(routes.render(*args), choices.render(*args))
        self.assertEqual(routes.audit(*args)['status'], 'no_op')

    def proposed(self, args, mode):
        before = deepcopy(args)
        new, old = routes.render(*args), choices.render(*args)
        index = new.data.pop('routes')
        self.assertEqual(index['mode'], mode)
        self.assertEqual(len(index['reports']), 2)
        self.assertEqual(new.data, old.data)
        self.assertEqual(new.schema, old.schema)
        self.assertEqual(new.system, old.system + routes._GUIDE)
        self.assertEqual(args, before)
        self.assertEqual(routes.audit(*args)['independence'], 'unknown')
        return index['reports']

    def test_contrast_and_missing_year(self):
        self.proposed(inputs(dated()), 'reports_only')
        for q in ('Compare two reports.', 'Compare 2008 to 2023.', 'Compare 2022 and 2022.',
                  'Compare the 2008, 2010 and 2022 reports.', 'Compare 2008ms and 2022ms.'):
            s = dated()
            s.question = q
            self.unchanged(inputs(s))

    def test_collision(self):
        for code in ('NCT00000001', 'NCT00000002 and NCT00000003'):
            self.unchanged(inputs(dated(code)))
        for key in ('title', 'doi', 'pmcid'):
            s = dated()
            s.docs['spool'][key] = 'Dawn'
            s.docs['shuttle'][key] = 'dawn'
            self.unchanged(inputs(s))
        self.unchanged(inputs(dated('NCT00000002', name='Spindle')))
        s = dated()
        maps = [e for e in s.events if e['stage'] == 'study_map']
        self.assertEqual([e['name'] for e in maps], ['Spindle', ''])
        maps[-1]['name'] = 'sPindLe'
        self.unchanged(inputs(s))
        self.unchanged(inputs(dated(second='Ribbon tilt was 19%.')))

    def test_missing_or_nonprimary(self):
        for t in ([], ['Review', 'Randomized Controlled Trial'], ['Meta-Analysis']):
            s = dated()
            s.docs['shuttle']['pub_types'] = t
            self.unchanged(inputs(s))
        self.unchanged(inputs(dated(supported=False)))
        s = dated()
        for ev in s.events:
            if ev['stage'] == 'study_map':
                ev['registrations'] = {}
        self.unchanged(inputs(s))

    def test_lead_is_not_a_route(self):
        s = fixture()
        s.answer.append(dict(text='Some sparkle.', spans=['shuttle#a0']))
        args = inputs(s)
        args[3]['decisions'].update(V4='U5', V3='skip')
        index = self.proposed(args, 'check_overlap')
        self.assertEqual(list(index['PMID: shuttle']), ['U4'])
        self.assertEqual(list(index['PMID: spool']), ['U1', 'U2', 'U3'])
        self.assertEqual(index['PMID: spool']['U1']['result'], index['PMID: spool']['U3']['context'])
        s = fixture(supported=False)
        s.answer.append(dict(text='Sparkle.', spans=['shuttle#a0']))
        self.unchanged(inputs(s))

    def test_no_choices_unauthorized_drift(self):
        args = inputs(fixture())
        self.unchanged((*args[:2], b'stale', args[3]))
        self.unchanged((*args[:3], {}))
        args[3]['decisions']['V4'] = 'skip'
        self.unchanged(args)
        args[3]['decisions']['V4'] = 'U1'
        self.unchanged(args)
        args = inputs(fixture())
        args[1][0]['cards'].reverse()
        self.unchanged(args)

    def test_more_than_two_and_budget(self):
        s = fixture()
        loom(s, 'sun', 'Sun sparkles at 11%.', 'NCT00000003')
        self.unchanged(inputs(s))
        s = fixture()
        size = len(routes.render(*inputs(s)).wire)
        limit = 32768 - 1024 - wc.CAP['write']
        s.question += 'x' * (limit-size)
        self.assertEqual(len(routes.render(*inputs(s)).wire), limit)
        s.question += 'x'
        self.unchanged(inputs(s))
        self.assertEqual(routes.audit(*inputs(s))['reason'], 'route_budget')
