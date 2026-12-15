---
type: issue
status: backlog
relatedTo: [spine-first-release-follow-ups-citations-curated-source-hash-licences-version-admin-levels-review]
kind: enhancement
priority: low
created: 2026-12-15
creator: Coordinator
---

# former_codes: add IN-DD and IN-DN, and record the OBP check of the six rows

The human read the change history of both OBP pages on 2026-12-15:

- ISO 3166-2:IN, 2023-11-23: "Change of subdivision code from IN-OR to IN-OD, from IN-CT to IN-CG, from IN-TG to IN-TS, from IN-UT to IN-UK; Deletion of the asterisk from IN-JH; Update Code Source". It matches our four rows. The text was pasted in the conversation.
- ISO 3166-2:ZA, 2020-03-02: the human reports that it matches our two rows (ZA-GT to ZA-GP, ZA-NL to ZA-KZN). The text was not pasted.

For the next version of `mundi-spine` (2026.11.0 is already tagged):

1. Replace the "not checked against the OBP text" notes in `former_codes.csv`. The wording in `source` is ours, not a quotation of ISO.
2. Add `IN-DD` and `IN-DN`, both to `IN-DH`. ISO 3166-2:IN, 2020-11-24: "Deletion of Union territory IN-DD, IN-DN; Addition of Union territory IN-DH". Today `code("IN-DD")` raises `UnknownRegion`. The ISO entry does not say that the two were merged into `IN-DH`: cite a source for that.

---
by: Coordinator

Text of the ZA entry, pasted by the human: 2020-03-02, "Change of subdivision code from ZA-GT to ZA-GP, ZA-NL to ZA-KZN; Update Code Source". It matches our two rows, so all six are checked.
