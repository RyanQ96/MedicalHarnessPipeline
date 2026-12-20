"""Post-lock consistency checks; candidate support, not new ranks or a second control."""
import json

from diagnose import functions, document_lines
from replay import HERE, inputs, w


if __name__=='__main__':
    pools=json.loads(w.checked((HERE/'pools.json').read_bytes(),
                    '92588f77f67036fe92cfc426597421dc835d8221ba54b58228524741ddaca1d4'))
    audit=json.loads(w.checked((HERE/'audit.json').read_bytes(),
                    '443faf0d50884c6c6f007702ffbfb5952592213a89a42683e77835a8ebfa9f47'))
    stems=functions()['stems']
    windows=[]
    for q,s in inputs():
        row=audit['cases'][q]
        pool=pools[q]
        window=row['window']
        windows.append(window)
        target=row['primary']
        assert window['priority_slots'][0]==window['priority_slots'][1]
        assert len(s['chosen'])==window['priority_slots'][0]+window['fill_slots'][0]
        assert len(pool['added'])==len(pool['removed'])==30-len(set(pool['pool'])&set(pool['control']))
        assert set(row['removed_visible'])==set(window['selected_by_paper'])-set(pool['control'])
        if target not in s['pool']:
            continue
        # IDF and document weight are strictly positive. This eligibility test needs no later
        # passages, historical corpus DF, relative score ordering or guesses about winners.
        terms=set()
        for term in [s['question'],*s['plan']['queries'],*s['plan']['facets']]:
            terms.update(stems(term))
        positive={v['text'] for v in document_lines(target,s['docs'][target])
                  if v['view']=='abstract' and terms.intersection(stems(v['text']))}
        spots=[i for i,sp in enumerate(s['visible'].values(),1) if sp['key']==target]
        print(q,'positive unique abstract lines',len(positive),'visible positions',spots)
        if not spots:
            assert positive and target not in window['blocks'] and window['fill_slots'][0]>0
    print('Total capacity consumed by priority / lexical / lexical outside priority reports:',
          sum(v['priority_slots'][0] for v in windows),sum(v['fill_slots'][0] for v in windows),
          sum(v['lines_outside_blocks'] for v in windows))
