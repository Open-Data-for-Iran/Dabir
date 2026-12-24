# Corpus

Test PDFs live here and are not in git. `corpus.csv` lists each
file with its size, SHA-256, source PDF, the pages taken from it (counted from 1), the address it
was published at, and what it is a test case for.

`budget-*.pdf` are pages of the budget laws of 1403 to 1405 and their annexes, published by the Plan
and Budget Organization (mporg.ir). They are cases for numbers with separators inside Persian text,
read by `tests/test_corpus_numbers.py`. ISBNs settle their own order (978 first, and a check digit).
Two short numbers do not: the 1405 law draws table 7-1 as `۱-۷` in its contents and as `۷-۱` over the
table itself.

Starting points for more:

- HIESIR-Codebook `data/pdf/questionnaire_*.pdf`: 1383–1403 text layers
  (1395, 1396, 1399, 1402 have broken ToUnicode), 1363–1381 scans with no text.
- Mostanad SCI yearbooks: the 1399 yearbook whose B Nazanin digits 4–7 all map to `1`,
  and the file `5db2d98c…` with the Courier New digits mapped to "7".
