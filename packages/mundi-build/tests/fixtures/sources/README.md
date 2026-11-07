Tiny synthetic files that reproduce the encoding and separator variants seen in
real DATASUS releases. Raw DATASUS files never enter git.

- `iso8859_semicolon.csv`: ISO-8859-1, `;`, no quotes.
- `cp1252_quoted.csv`: cp1252 (curly quotes and dash), `,`, quoted fields.
- `utf8_plain.csv`: UTF-8, `,`, no quotes.
- `layout_mismatch.csv`: header `NOME_MUN` where the declared layout says `NOME`.
