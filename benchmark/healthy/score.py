import glob
import json
import os
import sys

from ctxcache.diagnosis import diagnose
from ctxcache.usertest import read_requests

ix={r["id"]:r for r in json.load(open(sys.argv[1]+"/index.json"))}
bad=0; rows=[]
for f in sorted(glob.glob(sys.argv[1]+"/sessions/*.jsonl")):
    i=os.path.basename(f)[:-6]
    rs=diagnose(read_requests(f))
    v=[(r.model,r.verdict,round(r.cost_index or 0),round(r.waste),[(x.cause,x.minor) for x in r.findings]) for r in rs]
    b=any(r.verdict=="broken" for r in rs); bad+=b
    rows.append({"id":i,"false_alarm":b,"models":v})
    if b or any(r.waste>=0.1*(r.cost_index or 1e9) for r in rs): print("ALARM" if b else "waste",i,ix.get(i,{}).get("trick","")[:90],v,[(p.reason,round(p.cost,1)) for r in rs for p in r.parts if p.avoidable and p.cost>1])
print(bad,"false alarms of",len(rows))
json.dump(rows,open(sys.argv[2],"w"),indent=1)
