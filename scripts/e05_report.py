"""Standalone E-05 explanation; checks the counts in the human-readable note against the code."""
from markdown_it import MarkdownIt
from scripts.e05_counter_properties import ROOT, bm, require, run
from scripts.q1_report import CSS, END, detail, pretty, QA, file_hash

OUT = ROOT/'data/assessment/E05-Counting-Contract.html'


def build():
    data = run()
    folder = ROOT/'docs/benchmark'
    body = (folder/'E05-counting-results.md').read_text()
    require(bm._digest(data) in body, 'changed output')
    fields = ('graphs','states','id_sensitive','support_edges','gain','forced_gain')
    for label,row in [*data['by_units_x_targets'].items(), ('Total',data['totals'])]:
        expected = [label.replace('x',' × '),*[format(row[k],',') for k in fields]]
        require('| '+' | '.join(expected)+' |' in body.replace('**',''), 'inconsistent table')
    md = MarkdownIt('commonmark',{'html':False}).enable('table')
    text = md.render(body.replace('../rules.md','#rules'))
    text = text.replace('<table>', '<div class="scroll"><table>').replace('</table>','</table></div>')
    scope = (ROOT/'docs/rules.md').read_text().split('## Scoring',1)[1].split('## Timeline',1)[0]
    html = CSS + text + detail('Project rules digest · Scoring (not an official algorithm)',md.render(scope),'rules')
    html += detail('Frozen contract',md.render((folder/'E05-counting-contract.md').read_text()))
    html += detail('Machine-readable result',pretty(data))
    for path in ('scripts/e05_counter_properties.py','tests/test_e05_counter_properties.py'):
        html += detail(path,pretty((ROOT/path).read_text()))
    html += END
    tags=QA().check(html)
    require(tags['table']==2 and tags['tr']==11 and 'file://' not in html and '/home/' not in html, 'bad report')
    return html.encode()


if __name__=='__main__':
    raw=build();bm._publish(OUT,raw);print(file_hash(OUT),len(raw))
