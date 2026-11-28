# Corpus

Test PDFs live here and are not in git. `corpus.csv` (to come) will list each
file with its size, SHA-256, source project and what it is a test case for
(clean, broken ToUnicode, scanned, …).

Starting points:

- HIESIR-Codebook `data/pdf/questionnaire_*.pdf`: 1383–1403 text layers
  (1395, 1396, 1399, 1402 have broken ToUnicode), 1363–1381 scans with no text.
- Mostanad SCI yearbooks: the 1399 yearbook whose B Nazanin digits 4–7 all map to `1`,
  and the file `5db2d98c…` with the Courier New digits mapped to "7".
