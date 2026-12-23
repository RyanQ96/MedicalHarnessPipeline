"""Coordinate, collision, carry and deletion tests. No semantic classifier is tested."""
from audit import rebuild, fingerprint, load, case, HERE, json


def run():
    raw, output = rebuild()
    assert json.loads((HERE/'index.json').read_bytes()) == json.loads(json.dumps(output))
    cases = output['cases']
    assert sum(x['V']['n'] for x in cases.values()) == 216
    assert sum(x['C']['n'] for x in cases.values()) == 34
    assert sum(len(j['original_span_ids']) for x in cases.values() for j in x['draft'].values()) == 40
    for q, x in cases.items():
        for key, sl in x['slices'].items():
            sp=raw[q]['visible'][sl['E']]
            assert sp['id']==sl['id']
            assert fingerprint(sp['text'][sl['begin']:sl['end']])==sl['sha256']
        for row in list(x['readings'].values())+x['cost_views']:
            r=row['record_payload']
            assert r['n']==len(set(r['E']))
            assert r['chars']==sum(x['records'][i]['chars'] for i in r['E'])
            assert r['chars']>=row['pinpoint']['chars']
            assert row['missing_from_C']['E']==sorted(set(r['E'])-set(x['C']['E']))
            for j,missing in row['missing_from_J'].items():
                assert missing['E']==sorted(set(r['E'])-set(x['draft'][j]['original_citations']['E']))

    q='W12_EXT_01'
    x=cases[q]
    ids=set(x['C']['E'])
    pieces=x['slices']
    def remaining(keep, removed=()):
        visible={k for k,v in pieces.items() if v['E'] in keep and k not in removed}
        return {k for k,r in x['readings'].items() if set(r['parts'])<=visible}

    assert {'dpp_rates_full','dpp_main_rate','dpp_relative'} <= remaining({15,19,36})
    assert 'dpp_rates_review' not in remaining({15,19,36})
    assert 'dpp_rates_review' in remaining(ids-{15,19})
    assert 'dpp_relative' not in remaining(ids-{15})
    assert 'dpp_rates_short' in remaining(ids-{15}) and 'dpp_rates_full' not in remaining(ids-{15})
    assert {'dpp_rates_full','dpp_rates_review','dpp_rates_short','dpp_relative'}.isdisjoint(remaining({36}))
    assert 'dpp_main_rate' in remaining({36})
    assert 'fin_4y' not in remaining(ids,{'14b'}) and 'fin_4y_detached' in remaining(ids,{'14b'})
    assert 'fin_4y' in remaining(ids,{'14d'}) and 'dpp_rates_review' not in remaining(ids,{'14d'})
    assert x['readings']['fin_4y']['record_payload']['n']==1
    assert x['readings']['fin_4y']['pinpoint']['chars']==485
    assert x['readings']['dpp_rates_full']['record_payload']['chars']==461
    # Two valid coordinates from two reports must not become one witness.
    invalid=load('named.json')[q]
    invalid['rows'].append(['mixed',[2],'RETRO','NAMED_LINKED',[15,36],'Invalid source splice.'])
    try:
        case(raw[q],invalid,load('views.json')[q],load('contrasts.json'))
    except AssertionError as exc:
        assert exc.args and exc.args[0][0]=='mixed'
    else:
        raise AssertionError('mixed reports were accepted')
    other=cases['W16_EXT_03']
    assert other['records'][35]['report']==other['records'][36]['report']
    assert other['records'][35]['id']!=other['records'][36]['id']
    assert other['readings']['pooled_effect_anchor']['missing_from_J'][3]['E']==[2]
    assert other['readings']['pooled_effect_anchor']['missing_from_C']['E']==[]
    assert cases['W17_EXT_11']['readings']['offspring_full']['missing_from_C']['E']==[17]
    print('Coordinate round trip, carry deltas, fragment deletions and negative source splice: OK')


if __name__=='__main__':
    run()
