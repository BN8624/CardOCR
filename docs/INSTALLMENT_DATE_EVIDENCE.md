# Expected date completeness and financial accuracy


The core status `검산통과(할부연도 미확인)` (including combined status tags)
is a financial result with a deliberately blank transaction date. The
`installment_year_unknown_rows` counter records those rows. They are **not**
correct complete dates or complete transactions in any accuracy report.
The existing financial-only evaluation gate does not measure dates.
A 96% financial pass is not a 96% end-to-end statement conversion pass.
