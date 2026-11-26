#!/usr/bin/env bash
# usage: gshot.sh <out.png> <loki|prometheus> '<query>' [from=now-15m] [height]
pane=$(python -c '
import json,sys,urllib.parse
ds,q,frm=sys.argv[1:4]
p={"a":{"datasource":ds,"queries":[{"refId":"A","datasource":{"type":ds,"uid":ds},"expr":q,"editorMode":"code"}],"range":{"from":frm,"to":"now"}}}
print(urllib.parse.quote(json.dumps(p)))' "$2" "$3" "${4:-now-15m}")
bash "$(dirname "$0")/shot.sh" "$1" "http://localhost:3000/explore?schemaVersion=1&orgId=1&timezone=utc&panes=$pane" 1700 "${5:-1100}" 15000
