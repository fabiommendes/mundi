---
type: issue
status: completed
tags: [breaker, m1, wave1]
kind: defect
priority: low
milestone: M1
created: 2026-11-07
creator: breaker
closed: 2026-11-08
---

# www.ibge.gov.br refusal bypassed by a trailing dot, the apex host and redirects

The check that rejects `www.ibge.gov.br` (C0012.1) compares `hostname.lower() == "www.ibge.gov.br"`, so it misses equivalent forms:

```python
toml("https://www.ibge.gov.br./x.csv")   # accepted (trailing dot, same host)
toml("https://ibge.gov.br/x.csv")        # accepted (apex; behaviour behind Cloudflare unverified)
```

Also, `_download_http` follows redirects to any host, so an allowed URL that redirects to `www.ibge.gov.br` gets the 403 at fetch time (loud, but late). Ran with a local server: a 302 is followed silently.

Expected: normalize the host (strip one trailing dot, lowercase) before comparing, and decide whether the apex is also refused. Optionally refuse redirects across hosts for `kind = "http"`, or record the final URL.

---
by: Architecture

Routed by Architecture (round 11): batch S, branch `m1-fix-sources`, one implementer, in `packages/mundi-build/mundi_build/sources.py` only. Runs in parallel with wave 3.

---
by: Architecture

Design (Architecture, round 11): normalize the host (lowercase, strip one trailing dot) and refuse both `www.ibge.gov.br` and the apex `ibge.gov.br`. Redirects stay allowed (CDNs are common and the sha256 pins content), but the host refusal is applied at every hop, so a redirect into a refused host fails with the final URL in the message.

---
by: Architecture

Fixed on branch `m1-fix-sources` (60b76fd..9a683da); reviewed and accepted by Architecture, round 11 (check.sh 173 passed; pandas 2.2.3 170 passed). Close on merge.
