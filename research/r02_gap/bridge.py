"""Optional glue for ced3a33. No I/O, model imports, global hooks or default changes."""
from .gap import propose, replace


def before_verify(state, config):
    """Call at entry to Harness.from_draft. Do not move this past verification."""
    if config.get('expansion',{}).get('r02_gap') is not True:
        return None
    if config['policy'].get('max_rounds',0) or len(state.rounds)!=1:
        return dict(status='STOP',reason='not_first_round',frames=[])
    try:
        if [e['stage'] for e in state.events] != ['plan','retrieve','select','compose']:
            return dict(status='STOP',reason='not_first_draft',frames=[])
        ret,sel=state.events[1:3]
        docs={k:{'title':d.get('title') or '', 'abstract':d.get('abstract') or ''}
              for k,d in state.docs.items() if '0' in d['rounds']}
        return propose(dict(question=state.question,plan=state.plan,draft=state.answer,
            visible=list(sel['spans']),pool=list(sel['pool']),docs=docs,
            spans={i:{k:state.spans[i][k] for k in ('key','text','view')} for i in sel['spans']},
            complete=(ret['round']==0 and ret['tag']=='initial' and ret['total_docs']==len(docs)
                      and list(sel['spans'])==list(state.evidence))))
    except (KeyError,TypeError,AttributeError,IndexError):
        return dict(status='STOP',reason='incomplete_prefix',frames=[])


def after_expand(leads, proposal, expansion_cfg):
    """Run exactly once after the host cleans generated leads; no proposal means no change."""
    return replace(leads,proposal,enabled=expansion_cfg.get('r02_gap') is True and proposal is not None,
                   limit=expansion_cfg.get('limit',6))
