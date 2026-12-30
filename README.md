# shopify-customer-doctor

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/aamirtechs/shopify-customer-doctor/blob/main/LICENSE) [![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/aamirtechs/shopify-customer-doctor/issues)

A zero-dependency Python CLI that audits a Shopify
customers CSV export offline. It catches the problems
that hurt after the export leaves Shopify: duplicate
emails that fail or overwrite on re-import, marketing
consent that points at nobody, half-filled default
addresses, and lifetime spend that contradicts the
order count.

Shopify's admin shows customers one screen at a time.
It does not tell you that the same email appears twice
in different cases, that Accepts SMS Marketing is yes
on a record with no phone, that a tax-exempt customer
has no company on file, or that Total Spent says
149.99 while Total Orders says 0. Those are the
records that bounce in Klaviyo, break a CRM import,
or quietly poison a repeat-buyer segment.
Spreadsheet checks can find them, but somebody has to
rebuild them every migration. This tool runs on your
own machine, in CI, or inside an agency script, with
no account, no API key and no network. Customer
emails, phones and addresses never leave the file.

Pair it with shopify-order-doctor (audit what
happened after the sale) and shopify-product-doctor
(fix the catalog before import). This one audits the
customer list itself.

## Install

Requires Python 3.9 or newer. No dependencies
beyond the standard library.

```bash
pip install shopify-customer-doctor
```

Or run it straight from the source checkout:

```bash
python3 shopify_customer_doctor.py samples/sample.csv
```

## Usage

```bash
# Audit a customers export (exit 1 if any error is found)
python3 shopify_customer_doctor.py customers.csv

# CI gate: fail on warnings too
python3 shopify_customer_doctor.py customers.csv --strict

# Machine-readable findings for a fixing spreadsheet
python3 shopify_customer_doctor.py customers.csv --format csv --out findings.csv
python3 shopify_customer_doctor.py customers.csv --json
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `csv_file` | required | Shopify customers CSV path |
| `--format text\|json\|csv` | `text` | Report format; csv is one finding per row |
| `--json` | off | Shortcut for `--format json` |
| `--check` | off | CI gate: exit 1 when any error is found |
| `--strict` | off | Exit 1 on warnings as well as errors |
| `--fail-on error\|warning\|never` | `error` | Fail level; `--strict` and `--check` override it |
| `--verbose` | off | Show every finding, not just examples |
| `--max-examples N` | `3` | Example findings per check code in text mode |
| `--out FILE` | stdout | Write the report to a file |

Exit codes: 0 clean at the fail level, 1 findings at
or above the fail level, 2 file or usage error
(missing file, or missing Email, Accepts Email
Marketing, Total Spent or Total Orders columns, so
the file is not a Shopify customers export).

Matrixify exports audit without renaming columns
first. The Matrixify alias set maps the address
columns prefixed with `Address:` (for example
`Address: Address1`, `Address: City`,
`Address: Province Code`, `Address: Country Code`
and `Address: Zip`) onto the default address
columns, and the same columns without the colon
are accepted too. In a Matrixify file a customer
with several addresses spans several rows; only
the first address row per customer is audited,
taken as the default address, and the extra rows
are not reported as duplicate customers. The
customer is counted once.

## Compare two exports

`python3 shopify_customer_doctor.py samples/sample.csv --diff samples/clean.csv`

The report lists added and removed emails and shows
old and new values for email and SMS consent, total
orders and tags. Matching ignores email case and blank
emails. Shared duplicates are marked ambiguous.
Only columns present in both files are compared,
using trimmed values. JSON adds a `diff` object and CSV
adds informational `diff_` rows. Only the new file's
audit determines the score and exit status.

## Example

Real output from the bundled messy sample
(`samples/sample.csv`, 10 customers):

```text
shopify-customer-doctor 1.0.0
Customers: 10
Health score: 0/100
Errors: 15  Warnings: 18

Accepts email marketing: 6  Accepts SMS marketing: 3  Tax exempt: 1
Lifetime spend in file: 361.99 across 10 orders
Default address countries:
  (none)   4
  US       3
  UNITED STATES 1
  XX       1
  CA       1

Top fixes:
  invalid_zip x2
  duplicate_email x1
  invalid_email x1
  sms_marketing_no_phone x1
  invalid_total_spent x1
```

Every finding then prints with its row, the customer
(email, or name when there is no email), what is
wrong, and a fix hint. The sample exits 1.

The other bundled samples:

* `samples/clean.csv`: 3 customers, 0 errors,
  0 warnings, health 100/100, exit 0. Lifetime spend
  209.49 across 4 orders.
* `samples/warnings-only.csv`: 2 customers, 0 errors,
  6 warnings, health 40/100, exit 0 by default and
  exit 1 with `--strict`.

## What it checks

Errors:

* `duplicate_email`: the same email appears again,
  compared case-insensitively, so `JANE@example.com`
  duplicates `jane@example.com`. Shopify keys
  customers by email, so one record fails or
  overwrites on import.
* `invalid_email`: no `@`, no dot in the domain,
  doubled dots, spaces.
* `missing_contact`: neither Email nor Phone. The
  record is unreachable.
* `email_marketing_no_email`,
  `sms_marketing_no_phone`: consent is yes but the
  channel it belongs to is empty.
* `invalid_marketing_value`, `invalid_tax_exempt`:
  values other than yes or no (true, false, 1 and 0
  are accepted; blank counts as no). A guessed
  consent or tax value is a compliance risk.
* `invalid_phone`, `invalid_address_phone`: letters,
  extensions, or a digit count outside 7 to 15.
* `invalid_country_code`: not a two letter code, for
  example the full name `United States`.
* `invalid_province_code`: not a two or three
  character code, for example `Illinois`.
* `invalid_total_spent`, `negative_total_spent`:
  currency symbols, thousands commas, comma
  decimals, negative lifetime spend.
* `invalid_total_orders`, `negative_total_orders`:
  spreadsheet decimals like `3.00`, negative counts.
* `bad_row`: more cells than the header, the sign of
  an unquoted comma shifting the columns.

Warnings:

* `role_email`: an exact local part of `admin`,
  `contact`, `info`, `sales` or `support`. Review
  whether a shared inbox is the intended contact;
  it can be valid for a B2B customer.
* `disposable_email`: an exact domain of
  `mailinator.com`, `sharklasers.com` or `yopmail.com`.
  Confirm the address is suitable for future messages.
* `missing_email`: a phone but no email, so no
  confirmations or receipts.
* `missing_name`, `name_looks_like_email`: no name at
  all, or a name field holding an email address
  (columns swapped on an earlier import).
* `sms_phone_not_e164`: SMS consent is yes but the
  phone has no leading `+`, so SMS sends fail.
* `incomplete_default_address`: the address is partly
  filled but Address1, City, Country Code or Zip is
  missing (Zip is not required for AE, HK, QA, KW,
  BH or OM; Province Code is required for US, CA
  and AU).
* `country_code_case`, `province_code_case`:
  lowercase codes like `us` or `tx`.
* `unknown_country_code`: two letters that are not
  an ISO country code, for example `XX`.
* `unknown_province_code`: a US or CA province code
  that is not a real state or province, for example
  `ZZ`.
* `invalid_zip`: a US ZIP that is not 5 digits
  (optionally `-4`), a Canadian postal code that is
  not `A1A 1A1` shaped, or characters no postal code
  uses.
* `orders_without_spent`: Total Orders above 0 with
  Total Spent 0.00.
* `spent_without_orders`: Total Spent above 0 with
  Total Orders 0.
* `missing_total_spent`, `missing_total_orders`:
  empty lifetime fields, so value segments treat the
  customer as unknown.
* `suspect_duplicate_customer`: two rows share a
  name and a phone (matched on the last 10 digits,
  so `+1 720-555-0180` matches `7205550180`) under
  different emails.
* `empty_tag_segment`: a doubled or trailing comma
  in Tags.
* `duplicate_tags`: the same tag twice,
  case-insensitive.
* `long_tag`: a tag over the 255 character Shopify
  cap.
* `tax_exempt_without_company`: Tax Exempt is yes
  but Default Address Company is empty.

## Health score

```text
health = max(0, 100 - (100 * errors + 20 * warnings) // customers)
```

One error per customer scores 0. A clean file
scores 100. The score is a triage number for
comparing exports over time, not a grade.

## Judgment calls

* Blank Accepts Email Marketing, Accepts SMS
  Marketing and Tax Exempt count as no, because that
  is how the export writes a customer who never
  opted in. `true`, `false`, `1`, `0`, `y` and `n`
  are accepted alongside `yes` and `no`.
* Missing email alone is a warning when a phone
  exists; missing both is an error.
* Role and disposable email checks are warnings,
  never errors, so they do not fail a default run.
  With `--strict` they change the exit code from 0
  to 1. They apply only to otherwise valid
  email addresses and match case-insensitively.
  The lists are deliberately short, not exhaustive.
  Role matches do not strip plus tags, and domain
  matches do not include subdomains or suffixes.
  No network lookup is made.
* Orders without spend and spend without orders are
  warnings, not errors: free orders, deleted orders
  and partial migrations can all explain them, but
  neither number should be trusted until checked.
* A completely empty default address is fine (many
  customers never saved one). A partly filled one is
  a warning.
* Zip is not required for AE, HK, QA, KW, BH or OM,
  where a postal code is not part of a normal
  address. Province Code is required only for US,
  CA and AU addresses.
* Suspect duplicates need name and phone to match,
  and a group where every row shares one email is
  reported only as `duplicate_email`, never twice.
* Phone validity is a shape check (allowed
  characters, 7 to 15 digits), not a carrier lookup.
  The tool is offline on purpose.
* Header matching is case-insensitive, and
  `Default Address Province` and
  `Default Address Country` are accepted as aliases
  for the Code columns.
* The Matrixify alias set listed under Usage is
  accepted alongside the native headers. In a
  Matrixify file only the first address row per
  customer is audited, as the default address;
  extra address rows are dropped at load time and
  never reported as duplicate customers, while a
  repeat row with no address fields still is. The
  native one-row-per-customer layout is unchanged.
* Matrixify `Email Marketing: Status` and
  `SMS Marketing: Status` columns are accepted in
  place of the Accepts columns: `subscribed`
  counts as yes and the other named statuses
  count as no.

## Development

```bash
python3 -m unittest discover -s tests
```

120 tests, zero dependencies. Samples live in
`samples/` and are covered by the test suite, so
the numbers in this README cannot drift silently.

The two email-warning lists live together near the
top of `shopify_customer_doctor.py`. Extend them with
lowercase exact entries and a regression test. The
disposable entries are documented by
[Mailinator](https://www.mailinator.com/documentation/docs/core/publicmailbox/),
[Guerrilla Mail](https://www.guerrillamail.com/) and
[YOPmail](https://yopmail.com/en/).

## License

MIT. Copyright (c) 2026 Amir Hussain.
