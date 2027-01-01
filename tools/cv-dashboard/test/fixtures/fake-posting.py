"""Stand-in for posting_check.py: no network. A URL with "gone" in it is a closed posting."""
import json, sys
print(json.dumps({"state": "closed", "why": "網頁不存在(404)"} if "gone" in sys.argv[1] else {"state": "open", "why": ""}))
