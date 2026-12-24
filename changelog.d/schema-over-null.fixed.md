- **The scene schema takes `over: null` in a panel**, which `scenet check` and `scenet build` already
  read as no `over` at all: `null` takes a key away. An editor that validates against the schema
  no longer marks it.
