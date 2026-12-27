import json
import subprocess
from pathlib import Path

from expiry_options.selection import choose


def test_premium_selection_matches_browser():
    cases = [
        ([98,79,48],[76,48],["C1","P0"]),
        ([76,48],[98,79,48],["C0","P1"]),
        ([98,90,84],[90,84],["C1","P0"]),
        ([70.1,70.3],[70.2],["C1","P0"]),
        ([99],[11],["C0","P0"]),
        ([100,10],[80],[]),
        ([75],[],[]),
    ]
    inputs=[]
    for calls,puts,expected in cases:
        quotes={"F":{"price":100}}
        group={"underlying":"F","options":[["atm","C",100],["itm","P",110]]}
        quotes.update(atm={"price":96},itm={"price":99})
        for kind,prices in (("C",calls),("P",puts)):
            for i,price in enumerate(prices):
                symbol=kind+str(i)
                group["options"].append([symbol,kind,110+i if kind=="C" else 90-i])
                quotes[symbol]={"price":price}
        assert choose(group,quotes)==expected
        inputs.append([group,quotes,expected])
    subprocess.run(["node","-e", """
const fs=require('fs'), assert=require('assert/strict');
const source=fs.readFileSync('frontend/home/expiry.js','utf8');
const choose=Function(source.slice(source.indexOf('function balancedLegs'),source.indexOf('async function legacyPreview'))+';return balancedLegs')();
for(const [g,q,want] of JSON.parse(fs.readFileSync(0,'utf8')))assert.deepEqual(choose(g,q),want);
"""],input=json.dumps(inputs),text=True,check=True,cwd=Path(__file__).resolve().parents[1])
