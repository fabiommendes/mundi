---
type: issue
status: backlog
tags: [breaker, m1, wave1]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
---

# www.ibge.gov.br refusal bypassed by a trailing dot, the apex host and redirects

The check that rejects `www.ibge.gov.br` (C0012.1) compares `hostname.lower() == "www.ibge.gov.br"`, so it misses equivalent forms:

```python
toml("https://www.ibge.gov.br./x.csv")   # accepted (trailing dot, same host)
toml("https://ibge.gov.br/x.csv")        # accepted (apex; behaviour behind Cloudflare unverified)
```

Also, `_download_http` follows redirects to any host, so an allowed URL that redirects to `www.ibge.gov.br` gets the 403 at fetch time (loud, but late). Ran with a local server: a 302 is followed silently.

Expected: normalize the host (strip one trailing dot, lowercase) before comparing, and decide whether the apex is also refused. Optionally refuse redirects across hosts for `kind = "http"`, or record the final URL.
