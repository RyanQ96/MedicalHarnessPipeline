"""Alternative to the v0 bridge, not an additional search or fallback policy."""
from .gap import propose, replace, stop


def before_verify(state, config):
    if config.get('expansion',{}).get('r02_gap') is not True:
        return None
    try:
        if (config['policy'].get('max_rounds',0) or len(state.rounds)!=1 or
                [e['stage'] for e in state.events]!=['plan','retrieve','select','compose']):
            return stop('not_first_draft')
        ret,sel=state.events[1:3]
        docs={k:{'title':d.get('title') or '', 'abstract':d.get('abstract') or ''}
              for k,d in state.docs.items() if '0' in d['rounds']}
        return propose(dict(question=state.question,plan=state.plan,draft=state.answer,
            visible=list(sel['spans']),pool=list(sel['pool']),docs=docs,
            spans={i:{k:state.spans[i][k] for k in ('key','text','view')} for i in sel['spans']},
            complete=(ret['round']==0 and ret['tag']=='initial' and ret['total_docs']==len(docs)
                      and list(sel['spans'])==list(state.evidence))))
    except (KeyError,TypeError,IndexError,AttributeError):
        return stop('incomplete_prefix')


def after_expand(leads, proposal, expansion_cfg):
    return replace(leads,proposal,enabled=expansion_cfg.get('r02_gap') is True and proposal is not None,
                   limit=expansion_cfg.get('limit',6))
