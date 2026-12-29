---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  GIT_CONFIG_GLOBAL: "/dev/null"
  GIT_CONFIG_NOSYSTEM: "1"
---
# Golden tests: GitHub URLs a user pastes

The built-in GitHub reducer claims `github.com` and `raw.githubusercontent.com` URLs
before the generic grammar runs.
It turns every spelling of one repository into the canonical
`https://github.com/<owner>/<repo>` source and refuses every other shape with a reason
and a message that names the shape and offers the repository URL.

This transcript shows what reaches the terminal when a URL is refused.
`tests/test_github_url_reducer.py` holds the full table of shapes, accepted and refused,
with the reason and message of each refusal.
Accepted spellings are opened end to end, with the canonical source and the selection
each resolves to, in `tests/golden/cli-github-url-open.txt`, which
`tests/test_cli_github_url_golden.py` writes with a local origin standing in for GitHub.

No command here reaches Git or the network: a refused URL stops at classification.
A refusal never repeats the argument, so a token in a refused URL does not reach the
terminal. The last test shows that no command created the application home.

## Test: pages that are not repository views are refused by shape

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/octo/demo/actions
Error: invalid target (unsupported_github_url): GitHub actions pages are not opened; open the repository at https://github.com/octo/demo
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/octo/demo/issues/0
Error: invalid target (invalid_issue): an issue URL names a positive number; open the repository at https://github.com/octo/demo
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/octo/demo/some-token-like-text
Error: invalid target (unsupported_github_url): this GitHub page is not opened; open the repository at https://github.com/octo/demo
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab show README.md -C https://github.com/octo/demo/blob/topic
Error: invalid target (unsupported_github_url): a blob URL names a ref and a file; open https://github.com/octo/demo
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/octo
Error: invalid target (unsupported_github_url): github.com/octo is an account page, not a repository
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/
Error: invalid target (unsupported_github_url): github.com itself is not a repository; open https://github.com/<owner>/<repository>
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/settings/profile
Error: invalid target (reserved_owner): github.com/settings is a GitHub page, not a repository
? 1
```

## Test: http, other ports, and SSH users

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch http://github.com/octo/demo
Error: invalid target (insecure_http): GitHub is opened over https; use https://github.com/octo/demo
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com:8443/octo/demo
Error: invalid target (unsupported_port): GitHub answers on its standard port; use https://github.com/octo/demo
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch deploy@github.com:octo/demo.git
Error: invalid target (invalid_user): GitHub's SSH address uses the user git
? 1
```

## Test: owners, repositories, pull requests, and commits that are not valid

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/o_o/demo
Error: invalid target (invalid_owner): the owner is not a GitHub account name
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch 'https://github.com/octo/de$mo'
Error: invalid target (invalid_repository): the repository name is not a GitHub repository name
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/octo/demo/pull/0
Error: invalid target (invalid_pull_request): a pull request URL names a positive number; open the repository at https://github.com/octo/demo
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/octo/demo/commit/not-hex
Error: invalid target (invalid_commit_id): a commit URL names a commit ID of 7 to 64 hexadecimal digits; open the repository at https://github.com/octo/demo
? 1
```

## Test: the generic checks still apply to a claimed URL

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://ghp_example@github.com/octo/demo
Error: invalid target (credentials_in_url): the URL carries credentials
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/octo/demo/tree/topic/%2e%2e/x
Error: invalid target (dot_segment): the URL path has a '.' or '..' segment
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch https://github.com/octo/demo/tree/topic%2Fx
Error: invalid target (encoded_delimiter): the URL path encodes a path separator
? 1
```

## Test: a character no one can see is refused by code point

People paste the address an address bar shows, such as `docs/雪.md` or `my file.md`. A
browser percent-encodes a space and any character outside ASCII in the path, query, and
fragment before it sends them, and the reducer does the same, so each opens the file its
encoded spelling opens.

A character no one can see, or cannot tell from a space, is refused by code point with
the spelling to use if it belongs in the address: whitespace other than a space, and
invisible characters such as the Hangul filler, which makes `README<U+3164>.md` read as
`README.md`. The unit table has the other classes: a right-to-left override, unassigned
and private-use code points, and control characters.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch "https://github.com/octo/demo/blob/topic/a$(printf '\302\240')b.md"
Error: invalid target (control_or_whitespace): the URL contains U+00A0, a whitespace character; if it belongs in the address, write it as %C2%A0
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch "https://github.com/octo/demo/blob/topic/README$(printf '\343\205\244').md"
Error: invalid target (non_ascii): the URL contains U+3164, an invisible character; if it belongs in the address, write it as %E3%85%A4
? 1
```

A trailing space, which a browser strips, is refused.
This is the one command here whose refusal depends on the argument reaching the reducer
byte for byte: a command line that trimmed it would open the file.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch 'https://github.com/octo/demo/blob/topic/a.md '
Error: invalid target (control_or_whitespace): the URL ends with a space; remove it
? 1
```

A `%` that starts no percent escape is refused: a browser sends it as it is and leaves
its meaning to the server, so a literal `%` is written `%25`.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch 'https://github.com/octo/demo/blob/topic/100%.md'
Error: invalid target (invalid_percent_encoding): the URL has a % not followed by two hexadecimal digits; write a literal % as %25
? 1
```

## Test: a GitHub URL typed without https://

An argument with no scheme that names nothing on disk, and whose first segment is a host
the GitHub reducer claims, is the URL with `https://` written before it, so the reducer
refuses or accepts it as it would the full URL.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab fetch github.com/octo/demo/actions
Error: invalid target (unsupported_github_url): GitHub actions pages are not opened; open the repository at https://github.com/octo/demo
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab walk WWW.GitHub.com/octo/demo
Error: `metab walk` runs the filesystem inventory walker, and a Git source has no filesystem to walk (https://github.com/octo/demo). Read a pinned tree with `metab api '/api/tree?depth=N' -C <url>`, or walk a local directory.
? 1
```

Another host, a host with a user name or a port, and `owner/repo` stay local paths.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab walk gitlab.com/octo/demo
Error: [CWD]/gitlab.com/octo/demo is not a directory
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab walk github.com:8443/octo/demo
Error: [CWD]/github.com:8443/octo/demo is not a directory
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab walk octo/demo
Error: [CWD]/octo/demo is not a directory
? 1
```

A folder of that name is that folder.

```console
$ mkdir -p github.com/octo/demo && printf 'a' > github.com/octo/demo/a.txt && METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab walk github.com/octo/demo
walk: demo
status: done
counts: files=1 dirs=1 symlinks=0
totals: total_files=1 total_size=1

entries:
  . [dir] files=1 size=1
  a.txt [file] size=1
? 0
```

## Test: no command created the application home

```console
$ test -e home || echo "no application home"
no application home
```
