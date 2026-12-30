# Changelog

## Unreleased

* Add customer, email consent and SMS consent counts
  by default address country to text reports and
  JSON's `summary.consent_by_country`. Missing
  countries use `(none)`; invalid consent flags do
  not count as yes. Existing findings and exit codes
  are unchanged.
* Matrixify alias set: a Matrixify customers export
  audits without renaming columns. Address columns
  prefixed with `Address:` (Company, Address1,
  Address2, City, Province Code, Country Code, Zip
  and Phone) map onto the default address columns,
  and the same columns without the colon are
  accepted too. `Email Marketing: Status` and
  `SMS Marketing: Status` columns are accepted in
  place of the Accepts columns, with `subscribed`
  counting as yes and the other named statuses
  counting as no.
* In a Matrixify file only the first address row
  per customer is audited, taken as the default
  address. Extra address rows are dropped at load
  time instead of being reported as duplicate
  customers, and the customer is counted once.
  Native exports are unchanged: the clean,
  warnings-only and sample files report as before.

## 1.0.0 - 2026-12-13

Initial release.

* Offline audit of one Shopify customers CSV export
  in the native shape: one customer per row. Header
  matching is case-insensitive. A file missing Email,
  Accepts Email Marketing, Total Spent or Total
  Orders is rejected with exit 2.
* Errors: duplicate email (case-insensitive),
  invalid email, no email and no phone, email
  marketing consent with no email, SMS consent with
  no phone, invalid marketing or tax exempt values,
  invalid phone or default address phone, invalid
  country or province code, invalid or negative
  Total Spent, invalid or negative Total Orders,
  rows with more cells than the header.
* Warnings: missing email with a phone present,
  missing name, name that looks like an email, SMS
  consent on a phone without a leading +, incomplete
  default address, lowercase country or province
  codes, unknown ISO country code, unknown US or CA
  province code, invalid ZIP or postal code shape,
  orders with no spend, spend with no orders, missing
  Total Spent or Total Orders, suspect duplicate
  customers (same name and phone, different emails),
  empty tag segments, duplicate tags, tags over 255
  characters, tax exempt with no company.
* Report: customers, health score (100 minus (100
  times errors plus 20 times warnings) divided by
  customers, floored at 0), email and SMS consent
  counts, tax exempt count, lifetime spend and order
  sums, default address country counts, top five fix
  codes, findings grouped by code with row, customer,
  message and fix hint.
* Flags: `--format text|json|csv`, `--json`,
  `--check`, `--strict`, `--fail-on
  error|warning|never`, `--verbose`,
  `--max-examples`, `--out`. Exit codes 0 clean at
  the fail level, 1 findings at or above it, 2 file
  or usage error.
* Samples: `samples/clean.csv` (3 customers, health
  100, exit 0), `samples/warnings-only.csv` (2
  customers, 0 errors, 6 warnings, health 40, exit 0
  by default and 1 with `--strict`),
  `samples/sample.csv` (10 customers, 15 errors, 18
  warnings, health 0, exit 1).
* Judgment calls: blank consent and tax fields count
  as no; missing email alone is a warning when a
  phone exists; spend and order contradictions are
  warnings because free orders and partial migrations
  can explain them; a fully empty default address is
  fine but a partly filled one warns; Zip is not
  required for AE, HK, QA, KW, BH or OM; Province
  Code is required only for US, CA and AU; suspect
  duplicates match phones on the last 10 digits and
  are never double-reported with duplicate email.
* Zero dependencies, Python 3.9 or newer. 103 tests.
