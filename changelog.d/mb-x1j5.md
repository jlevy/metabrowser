- Data-hook responses now carry `X-Content-Type-Options: nosniff`. A plugin that serves
  a script or stylesheet through a data hook needs to send the matching media type.
  See [Python Data Hooks](docs/plugin-sdk-reference.md#http-headers).
