- **Plugin SDK:** a projection handle’s `refreshRun(options)` refreshes as
  `refresh(options)` does and answers how that run ended: `applied` with the answer the
  projection took, `failed` with the error, `superseded` when another refresh overtook
  it, or `aborted` when its request was aborted with nothing in its place or the handle
  had been released
  ([Browser Object Store](docs/project/architecture/arch-object-model.md#browser-object-store-mbobjects)).
  It never rejects, and it tells a failed request from an overtaken one, which
  `refresh()` does not.
  The method is additive, so `PLUGIN_SDK_VERSION` is unchanged.
