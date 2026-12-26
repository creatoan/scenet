- **`meta:` takes five keys and no other** ([#453](https://github.com/creatoan/scenet/issues/453)):
  `title`, `rights`, `identifier`, `creators` (a list of `{name, role}`) and `date` (`2024`,
  `2024-05` or `2024-05-31`). Until now it took anything, so a document that keeps keys of its
  own there is now refused as `unknown-key`; start each such key with `x-`, as in
  `meta: {x-tool: draft}`, and Scenet ignores it as before. Puppet files and artwork contracts
  too. The five keys reach no output yet.
