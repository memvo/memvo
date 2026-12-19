# Wallet history

Memvo reads the history of a public address from the CSV files a
[Blockscout](https://github.com/blockscout/blockscout) explorer lets you
download. You fetch the file; Memvo reads it from disk and stays offline. It
never asks for a private key or a seed phrase, and has no use for one.

The explorer you download from can see which address you looked up.

## 1. Download the export

Open the address on the chain's Blockscout explorer, choose the CSV export,
and pick a date range. Two of its files can be imported:

| File | What it holds |
|---|---|
| Transactions | The chain's own coin (ETH and the like), with the fee you paid |
| Token transfers | Every token that moved in or out of the address |

Explorers cut long exports, often at 10,000 rows, without a warning in the
file. Memvo says so when a file is that long. Export shorter ranges that do
not overlap: the same transfer in two files counts twice, and `memvo audit`
lists it as a possible duplicate.

## 2. Import it

```text
$ memvo import wallet-transactions.csv --account eth --currency ETH
eth: 5 entries added from wallet-transactions.csv (wallet)
source sha256 9f318f9e4c421e5e…
note: 1 row moved nothing and left out
note: coins paid out by a contract (internal transactions) are not in this export
```

A token-transfers file holds every token anyone ever sent to the address,
and anyone can name a token "USDC". Memvo therefore never picks one by its
symbol. Without `--token` it lists what is in the file:

```text
$ memvo import wallet-tokens.csv --account usdx
memvo: a token-transfers export holds many tokens, and symbols can be faked; pass --token CONTRACT for the one you want:
  0x1111111111111111111111111111111111111111  USDX  (4)
  0x2222222222222222222222222222222222222222  USDX  (1)
  0x3333333333333333333333333333333333333333  PASS  (1)

$ memvo import wallet-tokens.csv --account usdx --token 0x1111111111111111111111111111111111111111
usdx: 3 entries added from wallet-tokens.csv (wallet)
source sha256 69a9b00256ba3abc…
note: 2 other tokens in this file left out
note: 1 row moved nothing and left out
```

Take the contract address from the token's own site, not from the list.

One account holds one asset of one address, so that its total means
something. Memvo refuses a file for a different address or token. The file
does not say which chain it came from, so keep a separate account per chain
yourself.

## 3. Check it against the balance

```text
$ memvo reconcile --account usdx --expect 1000.009999
as of latest: entries add up to 1,000.009999, expected 1,000.009999, difference 0.00
```

Read the balance off the explorer. For a stock token, use `balanceOf`: the
quantity on the address page includes a multiplier ([payouts.md](payouts.md)).
A difference means the files do not cover
the whole history. `1.234` is read as one thousand two hundred thirty-four,
as in a European statement; write `1.2340` for a balance with three decimals.

## How a row becomes an entry

- **Amounts are exact.** On-chain figures have up to 18 decimals, sometimes
  more. Every digit is kept, added up without rounding, and covered by seals.
- **A payment includes its fee.** For the chain's own coin the entry is the
  change in your balance: the value sent plus the fee. The description shows
  both.
- **A failed transaction costs its fee** and nothing else.
- **The receipt** adds `tx_hash` to the file, line and hashes. Search accepts
  a transaction hash or an address.
- **Dates** are UTC days.
- **Rows that moved nothing** are counted and left out. Zero-amount token
  transfers are a common trick to put a lookalike address in your history.

## What is not read

- **Internal transactions.** Coins a contract pays out to you, for example
  when you swap a token for ETH or withdraw from a bridge, are in a separate
  export that Memvo refuses for now. Without them the total of a coin account
  can be off, and `reconcile` will show it.
- **NFTs**, and any token for which the file gives no decimals.
- **Exports from other explorers.** Etherscan's CSV has different columns.
- **Prices.** The price columns stay in the raw text and are not used.

Tested with exports from the Blockscout explorer of OP Mainnet: 851
transactions and 10,000 token transfers of one public address. The 21 OP
transfers among them add up to the balance the explorer shows, to the last of
18 decimals. The fixtures in this repository are made up.
