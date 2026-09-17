# System map schema

The closed card types are `object` and `process`.

Every verified card declares `type`, `universe`, `status`, `verified`, and `branch`. Object cards contain: one-sentence identity, why this shape, shape, connections, change impact, surfaces, and source links. Process cards contain: input, numbered movement, output, connections, change impact, and source links.

Allowed universes: `live`, `leftover`, `ghost`. Allowed statuses: `stub`, `verified`, `stale`.

`Hits` and `Does not hit` are first-order only. A source citation is a repository-relative `path:line`, and source always wins over a card.
