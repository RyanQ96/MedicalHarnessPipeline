"""One portable, private decision record, assembled only from seven already published HTML snapshots."""
import re
from markdown_it import MarkdownIt
from scripts.q1_report import CSS, END, QA, esc, detail, pretty
from scripts.benchmark_registry import check, ROOT, file_hash
from medharness import benchmark_metrics as bm

BASE = ROOT/'data/assessment'
DOCS = ROOT/'docs/benchmark'
OUTPUT = BASE/'B1-Decision-Book.html'
# No graph traversals, ballot directories, system outputs or hidden panels.
CHAPTERS = (
    ('dev', 'Development A · original submissions and the serial-reader failure', 'devA/B1-DevA-Audit.html', '2372811143512393', '00392dae07bf9457d69901f6a64ad90dbc9568353fc6723a97824db30dca4fbf'),
    ('synthetic', 'Q1 · controlled judgments and rubrics', 'qualification/Q1-Measurement-Audit.html', '1715822500168533', '9afe32a8eef32cbb1b68a77d76bf2def55bd82f1c54c5a5984b40dffce1c3521'),
    ('real', 'R1 · real-text consistency and source disputes', 'R1/R1-Real-Text-Audit.html', '2283661223031347', '05336cce39276470ee3e9a607dfe682c0964241ca2dd1a6734bbd5aaa43aa669'),
    ('s3', 'S3 · the overinclusive precision key and conflict trade-off', 'Q2/S3/S3-Precision-Audit.html', '1954737299022045', '6a5c52d02dda702f57b40802eb7e352a347109595696231300e3af5377ab93c2'),
    ('s4', 'S4 · original answers, all readings and scientific stop', 'Q2/S4/S4-Qualification-Audit.html', '1693021399040469', 'd060058b2986ccada04ae2318d8a89fa914983ff60092c95c7d299596ff76b10'),
    ('counter', 'E-05 · why choosing the shortest proof fails', 'E05-Counting-Contract.html', '1164405219567474', 'ec50c1fcad9e41ade279395c521bafa4caeb2531aa9d98ae5573572ae480712a'),
    ('cost', 'Execution · per-query times, cost, interruption and limits', 'B1-Execution-Decision.html', '29991011523845077', 'ebd5452ab116c851e597f7c4bf1a419cee1de94ef5afef6a8bdc31a75b09b206'),
)
NOTES = ('B1-gate.md','R1-transfer.md','B1-recovery.md','Q2b-dispute-review.md','E06-accounting.md')
URL = 'https://artifacts.internalmeta.com/a/'
MAP = {URL+aid:'#'+slug for slug,_,_,aid,_ in CHAPTERS}
MAP.update({n:'#policy-'+n[:-3] for n in NOTES})


def localize(text, prefix):
    def tag(found):
        def attr(match):
            key, value = match.groups()
            if key=='id':
                value=prefix+'-'+value
            elif value.startswith('#'):
                value='#'+prefix+'-'+value[1:]
            else:
                value=MAP.get(value,value)
            return key+'="'+value+'"'
        return re.sub(r'\b(id|href)="([^"]*)"',attr,found.group())
    return re.sub(r'<[A-Za-z][^>]*>',tag,text)


def snapshot(slug,path,digest):
    f=BASE/path
    check(not f.is_symlink() and f.resolve()==f and BASE in f.parents,'snapshot path drift')
    data=f.read_bytes();check(bm._sha(data)==digest,'changed snapshot: '+slug)
    h=data.decode()
    if slug=='dev':
        check(h.count('</style>')==h.count('</html>')==1,'different Dev A shell')
        frag=h.split('</style>',1)[1].split('</html>',1)[0]
    else:
        check(h.endswith(END) and h.count('<main>')==1,'different chapter shell')
        frag=h[:-len(END)].split('<main>',1)[1]
    check(not re.search(r'<(?:style|script|iframe|object|embed|link|form)\b',frag,re.I),'active embedded document')
    return localize(frag,slug)


def markdown(name):
    renderer=MarkdownIt('commonmark',{'html':False}).enable('table')
    text=renderer.render((DOCS/name).read_text())
    return localize(text.replace('<table>','<div class="scroll"><table>').replace('</table>','</table></div>'),'note')


STYLE='''<style>
:root{color-scheme:light;--color-background-body:#f6f7f3;--color-background-card:#fff;--color-text-primary:#16323c;--color-text-secondary:#435d64;--color-text-accent:#00665d;--color-border:#cddcd7}
html{scroll-padding-top:4rem}main{padding-top:0}h1{max-width:850px}h3{margin-top:1.8em}a:focus-visible,summary:focus-visible{outline:3px solid #bc550a;outline-offset:4px}
#jump{position:sticky;top:0;z-index:2;background:#133f41;color:#fff;padding:10px 14px;gap:8px 18px;flex-wrap:nowrap;overflow-x:auto;white-space:nowrap;font-size:14px}#jump a{color:#fff;text-decoration:none}#jump a:hover{text-decoration:underline}
#lead{font-size:12px;letter-spacing:.08em;margin:27px 0 0;color:#496560}#call{border-left:4px solid #b34b1f;background:#fff3e9;padding:14px 16px;font-size:18px;font-weight:600}#brief td,#brief th{white-space:normal;vertical-align:top}#brief td:first-child{min-width:9em;font-weight:600}#brief table{background:#fff}#brief tr:nth-child(even){background:#edf3f1}
.chapter>summary{font-size:17px}.chapter{border-left:4px solid #317970}.topic{border-bottom:1px solid #c2d2cc;padding:10px 0 16px;margin-bottom:25px}summary{overflow-wrap:anywhere}p,li,.prose{overflow-wrap:anywhere}section{min-width:0}.chapter h1{font-size:28px}code{font-size:.91em}details details{margin:8px 0;padding:10px}
@media(max-width:650px){details,details details{padding:9px 7px}#brief td:first-child{min-width:7em}#brief table{min-width:620px}}
</style>'''


def build():
    parts=[CSS.replace('MedHarness • Measurement audit','MedHarness • B1 decision book').replace('<main>',STYLE+'<main>'),
        '''<nav id="jump"><a href="#brief">Decision</a><a href="#real-repeat">Real answers</a><a href="#s4-endpoint">Missing endpoint</a><a href="#counter">Counting proof</a><a href="#cost-clocks">Latency</a><a href="#chapters">All evidence</a></nav>
<div id="brief"><p id="lead">MEDHARNESS &nbsp; / &nbsp; COMPETITION &nbsp; / &nbsp; DEC 20–21, 2026 &nbsp; · &nbsp; PRIVATE</p>''',
        markdown('B1-decision-brief.md').replace('<p><strong>No. Keep','<p id="call"><strong>No. Keep',1),
        '''</div><h2 id="chapters">Evidence library</h2><p>Seven verified snapshots are included below, with their original judgments and historical conclusions. Older proposed next steps are not current authorizations. Click a chapter to expand it; links in the brief open the relevant chapter. The direction register, raw timing download and interactive timing page are optional online resources. No connection is needed to read the results or per-question table.</p>''']
    for slug,title,path,_,digest in CHAPTERS:
        frag=snapshot(slug,path,digest)
        parts.append('<details class="chapter" id="'+slug+'"><summary>'+esc(title)+'</summary><nav class="topic"><a href="#brief">Decision</a><a href="#chapters">Chapters</a></nav>'+frag+'</details>')
    parts.append('<h2>Policy and reproducibility</h2>')
    for name in NOTES:
        parts.append(detail(name,markdown(name),'policy-'+name[:-3]))
    parts.append(detail('Snapshot fingerprints before layout changes • SHA256',pretty({path:pin for _,_,path,_,pin in CHAPTERS})+pretty({k:file_hash(DOCS/k) for k in ('B1-decision-brief.md',*NOTES)})))
    parts.append('<footer>Admin record only. No reserved development B judgments, held-out reviews or hidden results. No official competition grade. <a href="#brief">Back to the decision</a></footer>'+END)
    return ''.join(parts)


def validate(h):
    parser=QA();counts=parser.check(h)
    check(counts['script']==1 and h.endswith(END),'unexpected active code')
    check({'dev','synthetic','real','s3','s4','counter','cost'}<=parser.ids,'missing chapter')
    allowed={URL+k for k in ('1221364123912937','2369691390498080','1939371507059190')}
    check({k for k in parser.links if not k.startswith('#')}<=allowed,'unresolved document link')
    check(all(not counts.get(k) for k in ('iframe','object','img','link','form','embed')),'external dependency')
    check(counts['details']==3228 and h.count('Independent source check ')==14,'lost evidence')
    for key in ('s3','s4'):
        part=h.split('<details class="chapter" id="'+key+'">',1)[1].split('<details class="chapter"',1)[0]
        check(part.count('vs locked ')==96,'incomplete four-reading matrix')
    check(not any(text in h for text in ('file://','/home/','/data/assessment/devB/')),'unintended path')
    return dict(details=counts['details'], anchors=len(parser.ids),links=len(parser.links),size=len(h.encode()))


if __name__=='__main__':
    html=build();print(validate(html));bm._publish(OUTPUT,html.encode());print(file_hash(OUTPUT))
