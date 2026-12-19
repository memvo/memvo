# Payouts in stock tokens

Some apps on Robinhood Chain pay people in stock tokens: many small transfers,
several tokens at a time. This guide puts them in your vault, so you can look
up what you were paid, when, by which address, with the transaction hash as
the receipt.

You download one file from the explorer. Memvo reads it from disk, stays
offline, and never asks for a private key or a seed phrase. The explorer can
see which address you looked up.

## 1. Download your transfers

1. Open your address on the
   [Robinhood Chain explorer](https://robinhoodchain.blockscout.com).
2. Open the **Token transfers** tab and choose **Download CSV**.
3. Pick a date range that ends on a day that is over, and note it. Your next
   export starts the day after.

## 2. See what is in the file

```text
$ memvo import payouts.csv --account aapl
memvo: a token-transfers export holds many tokens, and symbols can be faked; pass --token CONTRACT for the one you want:
  0x4444444444444444444444444444444444444444  AAPL  (2)
  0x5555555555555555555555555555555555555555  NVDA  (2)
  0x3333333333333333333333333333333333333333  PASS  (1)
```

Anyone can make a token called AAPL and send it to you. Look up the real
address on Robinhood's
[Token Contracts](https://docs.robinhood.com/chain/contracts) page, and use
that one.

## 3. Import each token into its own account

One account holds one token, so that its total means something. The same file
can be imported once per token:

```text
$ memvo import payouts.csv --account aapl --token 0x4444444444444444444444444444444444444444
aapl: 2 entries added from payouts.csv (wallet)
source sha256 3d7b773efafd496b…
note: 2 other tokens in this file left out
note: this token has a display multiplier; amounts are token units before it

$ memvo import payouts.csv --account nvda --token 0x5555555555555555555555555555555555555555
nvda: 2 entries added from payouts.csv (wallet)
source sha256 3d7b773efafd496b…
note: 2 other tokens in this file left out
```

Keep the file. `memvo audit` compares your entries with it.

## 4. Look things up

Search for the address that pays you to see its payouts in every token:

```text
$ memvo search 0xd4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4
2026-11-21  0.000098220015300002  nvda         0xd4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4
    e_952e4ee4df378558  payouts.csv:6
2026-11-07  0.000141084736499169  nvda         0xd4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4
    e_31ba6d2d543a3066  payouts.csv:3
2026-11-21    0.0005231184  aapl         0xd4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4
    e_c5164209db173deb  payouts.csv:5
2026-11-07  0.001034084206857437  aapl         0xd4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4
    e_7be25e5abde15c02  payouts.csv:2
```

`memvo show` with one of those ids prints the receipt, including the
transaction hash to open on the explorer. `memvo periods` adds each token up
per month. Connected to an [agent](mcp.md), the same vault answers "what was I
paid in AAPL this month?" with the lines behind it.

## 5. Check it against your balance

**The quantity the explorer shows for a stock token can differ from the number
of tokens you hold.** Stock tokens carry a multiplier for dividends and
splits: shares = tokens × multiplier. The explorer shows the result, with the
multiplier next to it (`1.001091x`). Transfers move tokens, so Memvo counts
tokens.

To get the number of tokens:

1. Open the token's page on the explorer, then **Read/Write proxy**.
2. Run `balanceOf` with your address. Not `balanceOfUI`, which has the
   multiplier in it.
3. The answer is a whole number with 18 decimals: `1557202606857437` is
   `0.001557202606857437`.

```text
$ memvo reconcile --account aapl --expect 0.001557202606857437
as of latest: entries add up to 0.001557202606857437, expected 0.001557202606857437, difference 0.00
```

A difference means a transfer is missing: the dates do not cover your whole
history, or two exports overlap and count the same transfer twice.

## Next month

Export the new dates only, give the file a new name, and import it into the
same accounts with the same `--token`. Run `memvo audit` after it: it lists
possible duplicates if two exports overlap.

## What Memvo does not tell you

- **What a payout was worth.** It stores tokens, not prices, so it has no
  dollar total and no cost basis.
- **What a payout was for.** The chain records who sent how much, not why.
- **What tax you owe.** It is a record you can check, not advice.

Tested on 19 December 2026 with the explorer's export for one public address
that had received eight stock tokens from an app: each matched its on-chain
`balanceOf` to the last of 18 decimals. The addresses and amounts on this page
are made up. Memvo is not affiliated with Robinhood. How rows become entries,
and other limits: [wallet.md](wallet.md).
