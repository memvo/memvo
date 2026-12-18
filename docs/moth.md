# Moth models with Memvo's tools

[Moth](https://docs.runmoth.ai) serves chat models from many makers behind
one OpenAI-compatible API, and signs a receipt for every call with ML-DSA-65.
Memvo's MCP server can give those models read access to your vault:

```text
your question  →  Moth model  →  memvo_search (on your machine)  →  answer with receipt
```

Moth is a separate, paid service. It is not part of Memvo, and Memvo does not
depend on it. You need a Moth API key with credit on it (see Moth's
[quickstart](https://docs.runmoth.ai/quickstart)).

Tested on 18 December 2026 with Memvo 0.2.3a1, `deepseek-v4.1-flash` and the
`memvo demo` vault, using the script below.

## What leaves your machine

Memvo runs on your computer and the vault stays there. The rows a tool call
returns do not: they go into the conversation, and the conversation goes to
Moth and the model's host.

Through the API every model runs in Moth's Anonymized mode. Moth's docs say
the model's host can read the prompt and the reply under its own policy, and
receives them from Moth with no way to tell who sent them. That includes any
statement rows the model looked up. Moth's Sealed mode, where the host cannot
read the prompt, is offered in Moth Chat and Moth Console, not through this
API route. See
[Anonymized and Sealed](https://docs.runmoth.ai/protocol/anonymized-and-sealed).

So: anonymized, not private. If a statement must not be read by a model host,
use a model on your own machine instead ([LM Studio](mcp.md#lm-studio)).

## 1. Store the key

Keep the key out of your shell history and out of the repository:

```bash
mkdir -p ~/.config/moth && chmod 700 ~/.config/moth
printf 'Paste Moth API key: ' && read -rs K && echo \
  && printf 'MOTH_API_KEY=%s\n' "$K" > ~/.config/moth/.env \
  && chmod 600 ~/.config/moth/.env && unset K
```

## 2. Ask a question

This script starts `memvo mcp`, hands its tools to a Moth model, runs the
tool calls the model asks for, and prints the answer. It uses only the Python
standard library.

```python
# moth_memvo.py — usage: python moth_memvo.py "question" [model]
import json, subprocess, sys, urllib.request
from pathlib import Path

question = sys.argv[1]
model = sys.argv[2] if len(sys.argv) > 2 else "deepseek-v4.1-flash"
env = (Path.home() / ".config/moth/.env").read_text()
key = next(l.split("=", 1)[1].strip() for l in env.splitlines() if l.startswith("MOTH_API_KEY="))

mcp = subprocess.Popen(["memvo", "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
seq = 0

def rpc(method, params=None, notify=False):
    global seq
    msg = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}
    if not notify:
        seq += 1
        msg["id"] = seq
    mcp.stdin.write(json.dumps(msg) + "\n")
    mcp.stdin.flush()
    return None if notify else json.loads(mcp.stdout.readline())["result"]

init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                          "clientInfo": {"name": "moth_memvo", "version": "1"}})
rpc("notifications/initialized", notify=True)
tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                           "parameters": t["inputSchema"]}}
         for t in rpc("tools/list")["tools"]]

messages = [{"role": "system", "content": init["instructions"]},
            {"role": "user", "content": question}]
for _ in range(5):
    req = urllib.request.Request(
        "https://api.runmoth.ai/v1/chat/completions",
        json.dumps({"model": model, "messages": messages, "tools": tools}).encode(),
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        request_id = r.headers.get("moth-request-id")
        reply = json.load(r)["choices"][0]["message"]
    messages.append(reply)
    if not reply.get("tool_calls"):
        break
    for call in reply["tool_calls"]:
        out = rpc("tools/call", {"name": call["function"]["name"],
                                 "arguments": json.loads(call["function"]["arguments"] or "{}")})
        messages.append({"role": "tool", "tool_call_id": call["id"],
                         "content": "".join(p.get("text", "") for p in out["content"])})

print(reply["content"])
print("moth request id:", request_id)
mcp.terminate()
```

On the demo vault, asked for October rent, the model called `memvo_search`
and answered (trimmed):

```text
You paid 1,450.00 for rent in October 2026.

- 2026-10-20, "RENT OCTOBER", -1,450.00, checking, balance after: 4,149.81
  - Source: checking.csv, line 6 (raw line: 2026-10-20,RENT OCTOBER,-1450.00,4149.81)

That is the only rent-related entry in October 2026 in your records.
```

The receipt is Memvo's: you can open `checking.csv` at line 6, and
`memvo audit` checks that the file still matches. Treat an answer without a
source line as unchecked.

## 3. Check Moth's receipt

Moth signs a receipt for each call (model, privacy mode, tokens, cost). Fetch
it with the request id the script printed and check the signature against
Moth's published key. Node 24.7 or later verifies ML-DSA-65 itself:

```js
// moth_receipt.mjs — usage: node moth_receipt.mjs <request id>
import { readFileSync } from "node:fs";
import crypto from "node:crypto";
import os from "node:os";

const key = readFileSync(os.homedir() + "/.config/moth/.env", "utf8").match(/^MOTH_API_KEY=(.+)$/m)[1].trim();
const r = await (await fetch(`https://api.runmoth.ai/v1/receipts/${process.argv[2]}`,
  { headers: { Authorization: `Bearer ${key}` } })).json();
const { keys } = await (await fetch("https://api.runmoth.ai/.well-known/moth-receipt-keys")).json();
const pub = keys.find((k) => k.key_id === r.key_id);
const valid = crypto.verify(null, Buffer.from(r.receipt), crypto.createPublicKey(pub.spki),
  Buffer.from(r.signature, "base64"));
console.log(JSON.parse(r.receipt), { alg: r.alg, valid });
```

For the last call of the run above it printed `privacy: "anonymized"`, 3,779
input and 240 output tokens, `cost_usd: "0.000607"` and `valid: true`. Each
call has its own receipt; the script prints the id of the last one.

Moth's receipt proves which model ran, in which mode, and what it cost. It
says nothing about your statements; Memvo's receipt and `memvo audit` cover
those.

## Other clients

Moth has setup pages for Cline, Continue, Zed, Aider, Open WebUI and
LibreChat ([tutorials](https://docs.runmoth.ai)). Any of them that also runs
stdio MCP servers can take the Memvo entry from the README. Those
combinations have not been tested with Memvo.
