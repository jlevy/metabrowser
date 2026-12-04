- **Startup stylesheet delivery:** Prepare the installed KPress token stylesheet before
  serving, so its first request does not repeat a file read or wait for compression
  alongside the inventory.
