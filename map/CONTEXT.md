# System map contract

One job: let a cold agent answer “what is this?” and “what else moves if I change it?” without crawling the repository.

## Universes

- `live` — active source and contracts; implement against these.
- `leftover` — retained compatibility or historical paths; touch only when explicitly in scope.
- `ghost` — plans or generated artifacts that do not define runtime behavior.

## Reading protocol

1. Open `CLAUDE.md` and choose one noun or process.
2. Read only that card and its cited source.
3. Before editing, open `effects/CONTEXT.md` for the first-order change set.
4. Re-verify line citations when source changes; update the affected card in the same change.

Cards summarize shape and impact. They never replace code, tests, or contracts in the subject tree.
