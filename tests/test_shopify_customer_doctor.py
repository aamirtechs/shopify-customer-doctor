import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import shopify_customer_doctor as doc

HEADER = ["First Name", "Last Name", "Email",
          "Accepts Email Marketing", "Default Address Company",
          "Default Address Address1", "Default Address Address2",
          "Default Address City", "Default Address Province Code",
          "Default Address Country Code", "Default Address Zip",
          "Default Address Phone", "Phone",
          "Accepts SMS Marketing", "Total Spent", "Total Orders",
          "Note", "Tax Exempt", "Tags"]


def base_row(**over):
    row = {h: "" for h in HEADER}
    row.update({
        "First Name": "Jane", "Last Name": "Doe",
        "Email": "jane@example.com",
        "Accepts Email Marketing": "yes",
        "Default Address Address1": "1 Main St",
        "Default Address City": "Austin",
        "Default Address Province Code": "TX",
        "Default Address Country Code": "US",
        "Default Address Zip": "78701",
        "Phone": "+15125550100",
        "Accepts SMS Marketing": "yes",
        "Total Spent": "149.99", "Total Orders": "3",
        "Tax Exempt": "no", "Tags": "vip",
    })
    row.update(over)
    return row


def write_csv(rows, header=HEADER):
    fd, path = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for r in rows:
            if isinstance(r, dict):
                writer.writerow([r.get(h, "") for h in header])
            else:
                writer.writerow(r)
    return path


def audit_rows(rows):
    path = write_csv(rows)
    try:
        loaded, _ = doc.load_rows(path)
    finally:
        os.unlink(path)
    findings = doc.audit(loaded)
    return loaded, findings


def codes(findings):
    return [f.code for f in findings]


class TestCleanAndLoading(unittest.TestCase):
    def test_clean_row_no_findings(self):
        _, findings = audit_rows([base_row()])
        self.assertEqual(findings, [])

    def test_missing_required_column(self):
        path = write_csv([base_row()],
                         header=[h for h in HEADER
                                 if h != "Total Spent"])
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_missing_file(self):
        with self.assertRaises(doc.UsageError):
            doc.load_rows("/nonexistent/customers.csv")

    def test_empty_file(self):
        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_header_case_insensitive(self):
        path = write_csv([[base_row()[h] for h in HEADER]],
                         header=[h.lower() for h in HEADER])
        try:
            rows, _ = doc.load_rows(path)
        finally:
            os.unlink(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(doc.audit(rows), [])

    def test_blank_rows_skipped(self):
        path = write_csv([base_row(), [""] * len(HEADER)])
        try:
            rows, _ = doc.load_rows(path)
        finally:
            os.unlink(path)
        self.assertEqual(len(rows), 1)

    def test_extra_cells_bad_row(self):
        row = [base_row()[h] for h in HEADER] + ["stray"]
        _, findings = audit_rows([row])
        self.assertIn("bad_row", codes(findings))

    def test_bom_header(self):
        fd, path = tempfile.mkstemp(suffix=".csv")
        with os.fdopen(fd, "wb") as fh:
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(HEADER)
            writer.writerow([base_row()[h] for h in HEADER])
            fh.write(b"\xef\xbb\xbf" + buf.getvalue().encode())
        try:
            rows, _ = doc.load_rows(path)
        finally:
            os.unlink(path)
        self.assertEqual(doc.audit(rows), [])


class TestEmailAndContact(unittest.TestCase):
    def test_duplicate_email(self):
        _, f = audit_rows([base_row(),
                           base_row(**{"First Name": "Janet"})])
        self.assertEqual(codes(f).count("duplicate_email"), 1)

    def test_duplicate_email_case_insensitive(self):
        _, f = audit_rows([base_row(),
                           base_row(Email="JANE@EXAMPLE.COM")])
        self.assertIn("duplicate_email", codes(f))

    def test_duplicate_email_third_row_also_flagged(self):
        _, f = audit_rows([base_row(), base_row(), base_row()])
        self.assertEqual(codes(f).count("duplicate_email"), 2)

    def test_distinct_emails_no_duplicate(self):
        _, f = audit_rows([base_row(),
                           base_row(Email="other@example.com",
                                    Phone="+15125550199")])
        self.assertNotIn("duplicate_email", codes(f))

    def test_invalid_email_no_at(self):
        _, f = audit_rows([base_row(Email="jane-example.com")])
        self.assertIn("invalid_email", codes(f))

    def test_invalid_email_no_domain_dot(self):
        _, f = audit_rows([base_row(Email="jane@example")])
        self.assertIn("invalid_email", codes(f))

    def test_invalid_email_double_dot(self):
        _, f = audit_rows([base_row(Email="ja..ne@example.com")])
        self.assertIn("invalid_email", codes(f))

    def test_invalid_email_space(self):
        _, f = audit_rows([base_row(Email="jane doe@example.com")])
        self.assertIn("invalid_email", codes(f))

    def test_missing_email_with_phone_is_warning(self):
        _, f = audit_rows([base_row(
            Email="", **{"Accepts Email Marketing": "no"})])
        self.assertIn("missing_email", codes(f))
        self.assertNotIn("missing_contact", codes(f))

    def test_missing_contact_is_error(self):
        _, f = audit_rows([base_row(
            Email="", Phone="",
            **{"Accepts Email Marketing": "no",
               "Accepts SMS Marketing": "no"})])
        self.assertIn("missing_contact", codes(f))
        sev = [x.severity for x in f if x.code == "missing_contact"]
        self.assertEqual(sev, ["error"])

    def test_missing_name(self):
        _, f = audit_rows([base_row(**{"First Name": "",
                                       "Last Name": ""})])
        self.assertIn("missing_name", codes(f))

    def test_first_name_only_ok(self):
        _, f = audit_rows([base_row(**{"Last Name": ""})])
        self.assertNotIn("missing_name", codes(f))

    def test_name_looks_like_email(self):
        _, f = audit_rows([base_row(**{"First Name": "x@example.com"})])
        self.assertIn("name_looks_like_email", codes(f))


class TestEmailWarnings(unittest.TestCase):
    def test_role_email_warnings(self):
        for local in ("admin", "contact", "info", "sales", "support"):
            with self.subTest(local=local):
                email = local + "@example.com"
                _, findings = audit_rows([base_row(Email=email)])
                self.assertEqual(codes(findings), ["role_email"])
                self.assertEqual(findings[0].severity, "warning")
                self.assertEqual(findings[0].row, 2)
                self.assertEqual(findings[0].customer, email)

    def test_disposable_email_warnings(self):
        for domain in ("mailinator.com", "sharklasers.com", "yopmail.com"):
            with self.subTest(domain=domain):
                _, findings = audit_rows([base_row(
                    Email="jane@" + domain)])
                self.assertEqual(codes(findings), ["disposable_email"])
                self.assertEqual(findings[0].severity, "warning")

    def test_email_warnings_case_and_whitespace(self):
        _, findings = audit_rows([base_row(
            Email="  InFo@MAILINATOR.COM\t")])
        self.assertEqual(codes(findings), ["role_email", "disposable_email"])
        self.assertTrue(all(f.severity == "warning" for f in findings))
        self.assertTrue(all(f.customer == "InFo@MAILINATOR.COM"
                            for f in findings))

    def test_email_warnings_do_not_match_similar_addresses(self):
        for email in ("jane@example.com", "information@example.com",
                      "salesperson@example.com", "supportive@example.com",
                      "info+orders@example.com", "jane@sales.example.com",
                      "jane@notmailinator.com", "jane@sub.mailinator.com",
                      "jane@mailinator.com.example.org"):
            with self.subTest(email=email):
                _, findings = audit_rows([base_row(Email=email)])
                self.assertEqual(findings, [])

    def test_email_warnings_skip_invalid_addresses(self):
        for email in ("info@@mailinator.com", "info@mailinator..com",
                      "info@ mailinator.com", "info@"):
            with self.subTest(email=email):
                _, findings = audit_rows([base_row(Email=email)])
                self.assertEqual(codes(findings), ["invalid_email"])


class TestConsentAndPhone(unittest.TestCase):
    def test_email_marketing_no_email(self):
        _, f = audit_rows([base_row(Email="")])
        self.assertIn("email_marketing_no_email", codes(f))

    def test_email_marketing_no_with_no_email_ok(self):
        _, f = audit_rows([base_row(
            Email="", **{"Accepts Email Marketing": "no"})])
        self.assertNotIn("email_marketing_no_email", codes(f))

    def test_sms_marketing_no_phone(self):
        _, f = audit_rows([base_row(Phone="")])
        self.assertIn("sms_marketing_no_phone", codes(f))

    def test_invalid_marketing_value(self):
        _, f = audit_rows([base_row(
            **{"Accepts Email Marketing": "subscribed"})])
        self.assertIn("invalid_marketing_value", codes(f))

    def test_invalid_sms_value(self):
        _, f = audit_rows([base_row(
            **{"Accepts SMS Marketing": "maybe"})])
        self.assertIn("invalid_marketing_value", codes(f))

    def test_blank_marketing_counts_as_no(self):
        _, f = audit_rows([base_row(
            Email="", Phone="",
            **{"Accepts Email Marketing": "",
               "Accepts SMS Marketing": ""})])
        self.assertNotIn("invalid_marketing_value", codes(f))
        self.assertNotIn("email_marketing_no_email", codes(f))

    def test_true_false_marketing_accepted(self):
        _, f = audit_rows([base_row(
            **{"Accepts Email Marketing": "true",
               "Accepts SMS Marketing": "false"})])
        self.assertEqual(f, [])

    def test_sms_phone_not_e164(self):
        _, f = audit_rows([base_row(Phone="5125550100")])
        self.assertIn("sms_phone_not_e164", codes(f))

    def test_sms_phone_e164_ok(self):
        _, f = audit_rows([base_row(Phone="+442071234567")])
        self.assertNotIn("sms_phone_not_e164", codes(f))

    def test_invalid_phone_letters(self):
        _, f = audit_rows([base_row(Phone="call-me-maybe")])
        self.assertIn("invalid_phone", codes(f))

    def test_invalid_phone_too_short(self):
        _, f = audit_rows([base_row(Phone="12345")])
        self.assertIn("invalid_phone", codes(f))

    def test_invalid_phone_too_long(self):
        _, f = audit_rows([base_row(Phone="+1234567890123456")])
        self.assertIn("invalid_phone", codes(f))

    def test_phone_with_punctuation_ok(self):
        _, f = audit_rows([base_row(
            Phone="+1 (512) 555-0100",
            **{"Accepts SMS Marketing": "no"})])
        self.assertNotIn("invalid_phone", codes(f))

    def test_invalid_address_phone(self):
        _, f = audit_rows([base_row(
            **{"Default Address Phone": "ext 44"})])
        self.assertIn("invalid_address_phone", codes(f))

    def test_valid_address_phone_ok(self):
        _, f = audit_rows([base_row(
            **{"Default Address Phone": "+15125550101"})])
        self.assertEqual(f, [])


class TestAddress(unittest.TestCase):
    def test_incomplete_address_city_only(self):
        _, f = audit_rows([base_row(**{
            "Default Address Address1": "",
            "Default Address Province Code": "",
            "Default Address Country Code": "",
            "Default Address Zip": ""})])
        self.assertIn("incomplete_default_address", codes(f))

    def test_no_address_at_all_ok(self):
        _, f = audit_rows([base_row(**{
            "Default Address Address1": "",
            "Default Address City": "",
            "Default Address Province Code": "",
            "Default Address Country Code": "",
            "Default Address Zip": ""})])
        self.assertNotIn("incomplete_default_address", codes(f))

    def test_incomplete_lists_missing_fields(self):
        _, f = audit_rows([base_row(**{
            "Default Address City": "",
            "Default Address Zip": ""})])
        msg = [x.message for x in f
               if x.code == "incomplete_default_address"][0]
        self.assertIn("Default Address City", msg)
        self.assertIn("Default Address Zip", msg)

    def test_us_address_missing_province_incomplete(self):
        _, f = audit_rows([base_row(
            **{"Default Address Province Code": ""})])
        self.assertIn("incomplete_default_address", codes(f))

    def test_pk_address_missing_province_ok(self):
        _, f = audit_rows([base_row(**{
            "Default Address City": "Lahore",
            "Default Address Province Code": "",
            "Default Address Country Code": "PK",
            "Default Address Zip": "54000"})])
        self.assertNotIn("incomplete_default_address", codes(f))

    def test_no_zip_country_missing_zip_ok(self):
        _, f = audit_rows([base_row(**{
            "Default Address City": "Dubai",
            "Default Address Province Code": "",
            "Default Address Country Code": "AE",
            "Default Address Zip": ""})])
        self.assertNotIn("incomplete_default_address", codes(f))

    def test_invalid_country_name(self):
        _, f = audit_rows([base_row(
            **{"Default Address Country Code": "United States"})])
        self.assertIn("invalid_country_code", codes(f))

    def test_country_code_lowercase_warning(self):
        _, f = audit_rows([base_row(
            **{"Default Address Country Code": "us"})])
        self.assertIn("country_code_case", codes(f))
        self.assertNotIn("invalid_country_code", codes(f))

    def test_unknown_country_code(self):
        _, f = audit_rows([base_row(
            **{"Default Address Country Code": "XX"})])
        self.assertIn("unknown_country_code", codes(f))

    def test_known_country_code_ok(self):
        _, f = audit_rows([base_row(
            **{"Default Address Country Code": "GB",
               "Default Address Province Code": "",
               "Default Address City": "London",
               "Default Address Zip": "SW1A 1AA"})])
        self.assertEqual(f, [])

    def test_invalid_province_name(self):
        _, f = audit_rows([base_row(
            **{"Default Address Province Code": "Texas"})])
        self.assertIn("invalid_province_code", codes(f))

    def test_province_lowercase_warning(self):
        _, f = audit_rows([base_row(
            **{"Default Address Province Code": "tx"})])
        self.assertIn("province_code_case", codes(f))

    def test_unknown_us_province(self):
        _, f = audit_rows([base_row(
            **{"Default Address Province Code": "ZZ"})])
        self.assertIn("unknown_province_code", codes(f))

    def test_unknown_ca_province(self):
        _, f = audit_rows([base_row(**{
            "Default Address City": "Toronto",
            "Default Address Province Code": "ZZ",
            "Default Address Country Code": "CA",
            "Default Address Zip": "M4B 1B3"})])
        self.assertIn("unknown_province_code", codes(f))

    def test_valid_ca_address_ok(self):
        _, f = audit_rows([base_row(**{
            "Default Address City": "Toronto",
            "Default Address Province Code": "ON",
            "Default Address Country Code": "CA",
            "Default Address Zip": "M4B 1B3"})])
        self.assertEqual(f, [])

    def test_us_zip_too_short(self):
        _, f = audit_rows([base_row(
            **{"Default Address Zip": "7870"})])
        self.assertIn("invalid_zip", codes(f))

    def test_us_zip_plus_four_ok(self):
        _, f = audit_rows([base_row(
            **{"Default Address Zip": "78701-1234"})])
        self.assertNotIn("invalid_zip", codes(f))

    def test_ca_zip_numeric_bad(self):
        _, f = audit_rows([base_row(**{
            "Default Address City": "Toronto",
            "Default Address Province Code": "ON",
            "Default Address Country Code": "CA",
            "Default Address Zip": "12345"})])
        self.assertIn("invalid_zip", codes(f))

    def test_generic_zip_weird_chars(self):
        _, f = audit_rows([base_row(**{
            "Default Address Country Code": "PK",
            "Default Address Province Code": "",
            "Default Address City": "Lahore",
            "Default Address Zip": "54000!"})])
        self.assertIn("invalid_zip", codes(f))


class TestTotals(unittest.TestCase):
    def test_orders_without_spent(self):
        _, f = audit_rows([base_row(**{"Total Spent": "0.00"})])
        self.assertIn("orders_without_spent", codes(f))

    def test_spent_without_orders(self):
        _, f = audit_rows([base_row(**{"Total Orders": "0"})])
        self.assertIn("spent_without_orders", codes(f))

    def test_zero_zero_ok(self):
        _, f = audit_rows([base_row(**{"Total Spent": "0.00",
                                       "Total Orders": "0"})])
        self.assertEqual(f, [])

    def test_invalid_total_spent_symbol(self):
        _, f = audit_rows([base_row(**{"Total Spent": "$149.99"})])
        self.assertIn("invalid_total_spent", codes(f))

    def test_invalid_total_spent_thousands(self):
        _, f = audit_rows([base_row(**{"Total Spent": "1,200.00"})])
        self.assertIn("invalid_total_spent", codes(f))

    def test_invalid_total_spent_comma_decimal(self):
        _, f = audit_rows([base_row(**{"Total Spent": "149,99"})])
        self.assertIn("invalid_total_spent", codes(f))

    def test_invalid_total_spent_text(self):
        _, f = audit_rows([base_row(**{"Total Spent": "lots"})])
        self.assertIn("invalid_total_spent", codes(f))

    def test_negative_total_spent(self):
        _, f = audit_rows([base_row(**{"Total Spent": "-5.00"})])
        self.assertIn("negative_total_spent", codes(f))

    def test_invalid_total_orders_decimal(self):
        _, f = audit_rows([base_row(**{"Total Orders": "3.00"})])
        self.assertIn("invalid_total_orders", codes(f))

    def test_invalid_total_orders_text(self):
        _, f = audit_rows([base_row(**{"Total Orders": "three"})])
        self.assertIn("invalid_total_orders", codes(f))

    def test_negative_total_orders(self):
        _, f = audit_rows([base_row(**{"Total Orders": "-1"})])
        self.assertIn("negative_total_orders", codes(f))

    def test_missing_total_spent(self):
        _, f = audit_rows([base_row(**{"Total Spent": ""})])
        self.assertIn("missing_total_spent", codes(f))

    def test_missing_total_orders(self):
        _, f = audit_rows([base_row(**{"Total Orders": ""})])
        self.assertIn("missing_total_orders", codes(f))

    def test_missing_both_totals_two_warnings(self):
        _, f = audit_rows([base_row(**{"Total Spent": "",
                                       "Total Orders": ""})])
        self.assertIn("missing_total_spent", codes(f))
        self.assertIn("missing_total_orders", codes(f))


class TestTagsAndTax(unittest.TestCase):
    def test_empty_tag_segment(self):
        _, f = audit_rows([base_row(Tags="vip,,repeat")])
        self.assertIn("empty_tag_segment", codes(f))

    def test_trailing_comma_tag(self):
        _, f = audit_rows([base_row(Tags="vip,")])
        self.assertIn("empty_tag_segment", codes(f))

    def test_duplicate_tags_case_insensitive(self):
        _, f = audit_rows([base_row(Tags="vip, VIP")])
        self.assertIn("duplicate_tags", codes(f))

    def test_distinct_tags_ok(self):
        _, f = audit_rows([base_row(Tags="vip, repeat, wholesale")])
        self.assertEqual(f, [])

    def test_blank_tags_ok(self):
        _, f = audit_rows([base_row(Tags="")])
        self.assertEqual(f, [])

    def test_long_tag(self):
        _, f = audit_rows([base_row(Tags="x" * 300)])
        self.assertIn("long_tag", codes(f))

    def test_invalid_tax_exempt(self):
        _, f = audit_rows([base_row(**{"Tax Exempt": "maybe"})])
        self.assertIn("invalid_tax_exempt", codes(f))

    def test_tax_exempt_without_company(self):
        _, f = audit_rows([base_row(**{"Tax Exempt": "yes"})])
        self.assertIn("tax_exempt_without_company", codes(f))

    def test_tax_exempt_with_company_ok(self):
        _, f = audit_rows([base_row(**{
            "Tax Exempt": "yes",
            "Default Address Company": "Doe Traders"})])
        self.assertEqual(f, [])


class TestSuspectDuplicates(unittest.TestCase):
    def test_same_phone_and_name_suspect(self):
        _, f = audit_rows([
            base_row(),
            base_row(Email="jane.doe@example.com",
                     Phone="5125550100",
                     **{"Accepts SMS Marketing": "no"})])
        self.assertIn("suspect_duplicate_customer", codes(f))

    def test_same_phone_different_name_ok(self):
        _, f = audit_rows([
            base_row(),
            base_row(Email="john@example.com",
                     **{"First Name": "John"})])
        self.assertNotIn("suspect_duplicate_customer", codes(f))

    def test_same_name_different_phone_ok(self):
        _, f = audit_rows([
            base_row(),
            base_row(Email="jane2@example.com",
                     Phone="+15125550199")])
        self.assertNotIn("suspect_duplicate_customer", codes(f))

    def test_same_email_not_double_reported_as_suspect(self):
        _, f = audit_rows([base_row(), base_row()])
        self.assertIn("duplicate_email", codes(f))
        self.assertNotIn("suspect_duplicate_customer", codes(f))

    def test_suspect_via_address_phone(self):
        _, f = audit_rows([
            base_row(Phone="", **{"Accepts SMS Marketing": "no",
                                  "Default Address Phone":
                                  "+15125550100"}),
            base_row(Email="jane.doe@example.com",
                     Phone="5125550100",
                     **{"Accepts SMS Marketing": "no"})])
        self.assertIn("suspect_duplicate_customer", codes(f))


class TestSummaryAndCli(unittest.TestCase):
    def run_cli(self, rows, *args):
        path = write_csv(rows)
        out, err = io.StringIO(), io.StringIO()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                code = doc.main([path] + list(args))
        finally:
            os.unlink(path)
        return code, out.getvalue(), err.getvalue()

    def test_customer_diff(self):
        old = write_csv([base_row(), base_row(Email="gone@example.com"),
                         base_row(Email="same@example.com")])
        self.addCleanup(os.unlink, old)
        rows = [base_row(Email="JANE@example.com", Tags="repeat",
                         **{"Accepts Email Marketing": "no",
                            "Accepts SMS Marketing": "no", "Total Orders": "5"}),
                base_row(Email="new@example.com"),
                base_row(Email="same@example.com", Note="ignore")]
        code, out, _ = self.run_cli(rows, "--diff", old, "--json")
        baseline, plain, _ = self.run_cli(rows, "--json")
        self.assertEqual(code, baseline)
        data = json.loads(out)
        diff = data.pop("diff")
        self.assertEqual(data, json.loads(plain))
        self.assertEqual(diff["added"], ["new@example.com"])
        self.assertEqual(diff["removed"], ["gone@example.com"])
        self.assertEqual(list(diff["changed"]), ["jane@example.com"])
        fields = diff["changed"]["jane@example.com"]
        self.assertEqual(fields["accepts_email"], {"old": "yes", "new": "no"})
        self.assertEqual(fields["accepts_sms"]["new"], "no")
        self.assertEqual(fields["tags"]["new"], "repeat")
        self.assertEqual(fields["total_orders"]["new"], "5")
        _, text, _ = self.run_cli(rows, "--diff", old)
        self.assertIn("jane@example.com: Accepts Email Marketing: yes -> no", text)
        _, csv_out, _ = self.run_cli(rows, "--diff", old, "--format", "csv")
        self.assertIn("diff_removed,,gone@example.com", csv_out)

    def test_diff_skips_blank_and_flags_duplicate_emails(self):
        old, _ = audit_rows([base_row(), base_row(Email="JANE@example.com")])
        new, _ = audit_rows([base_row(), base_row(Email="")])
        diff = doc.diff_customers(old, new)
        self.assertEqual(diff["ambiguous"], ["jane@example.com"])
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["changed"], {})

    def test_health_clean_100(self):
        rows, findings = audit_rows([base_row()])
        summary = doc.summarize(rows, findings)
        self.assertEqual(summary["health_score"], 100)

    def test_health_one_error_one_customer_zero(self):
        rows, findings = audit_rows([base_row(Email="bad")])
        summary = doc.summarize(rows, findings)
        self.assertEqual(summary["health_score"], 0)

    def test_health_warnings_formula(self):
        # 2 customers, 1 warning: 100 - 20//2 = 90.
        rows, findings = audit_rows([
            base_row(),
            base_row(Email="a@example.com", Phone="+15125550199",
                     Tags="vip, VIP")])
        summary = doc.summarize(rows, findings)
        self.assertEqual(summary["warnings"], 1)
        self.assertEqual(summary["health_score"], 90)

    def test_summary_counts(self):
        rows, findings = audit_rows([base_row(), base_row()])
        summary = doc.summarize(rows, findings)
        self.assertEqual(summary["customers"], 2)
        self.assertEqual(summary["accepts_email_marketing"], 2)
        self.assertEqual(summary["duplicate_email_customers"], 1)
        self.assertEqual(summary["total_orders_sum"], 6)
        self.assertEqual(summary["total_spent_sum"], "299.98")
        self.assertEqual(summary["countries"], {"US": 2})

    def test_cli_clean_exit_0(self):
        code, out, _ = self.run_cli([base_row()])
        self.assertEqual(code, 0)
        self.assertIn("Health score: 100/100", out)

    def test_cli_error_exit_1(self):
        code, _, _ = self.run_cli([base_row(Email="bad")])
        self.assertEqual(code, 1)

    def test_cli_warnings_exit_0_default(self):
        code, _, _ = self.run_cli([base_row(Tags="vip, VIP")])
        self.assertEqual(code, 0)

    def test_cli_strict_warnings_exit_1(self):
        code, _, _ = self.run_cli([base_row(Tags="vip, VIP")],
                                  "--strict")
        self.assertEqual(code, 1)

    def test_cli_check_error_exit_1(self):
        code, _, _ = self.run_cli([base_row(Email="bad")], "--check")
        self.assertEqual(code, 1)

    def test_cli_fail_on_never(self):
        code, _, _ = self.run_cli([base_row(Email="bad")],
                                  "--fail-on", "never")
        self.assertEqual(code, 0)

    def test_cli_fail_on_warning(self):
        code, _, _ = self.run_cli([base_row(Tags="vip, VIP")],
                                  "--fail-on", "warning")
        self.assertEqual(code, 1)

    def test_cli_missing_file_exit_2(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = doc.main(["/nonexistent/customers.csv"])
        self.assertEqual(code, 2)

    def test_cli_json(self):
        code, out, _ = self.run_cli([base_row(Email="bad")], "--json")
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(data["tool"], "shopify-customer-doctor")
        self.assertEqual(data["summary"]["errors"], 1)
        self.assertEqual(data["findings"][0]["code"], "invalid_email")

    def test_cli_email_warnings_exit_codes(self):
        for args, expected in (([], 0), (["--check"], 0),
                               (["--strict"], 1),
                               (["--fail-on", "warning"], 1),
                               (["--fail-on", "never"], 0)):
            with self.subTest(args=args):
                code, out, err = self.run_cli(
                    [base_row(Email="info@mailinator.com")], *args)
                self.assertEqual(code, expected)
                self.assertEqual(err, "")
                self.assertIn("[WARNING] role_email", out)
                self.assertIn("[WARNING] disposable_email", out)

    def test_cli_email_warnings_json(self):
        code, out, _ = self.run_cli(
            [base_row(Email="info@mailinator.com")], "--json")
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["summary"]["errors"], 0)
        self.assertEqual(report["summary"]["warnings"], 2)
        self.assertEqual(report["summary"]["health_score"], 60)
        self.assertEqual([f["code"] for f in report["findings"]],
                         ["role_email", "disposable_email"])
        self.assertTrue(all(f["severity"] == "warning"
                            for f in report["findings"]))

    def test_cli_email_warnings_csv(self):
        code, out, _ = self.run_cli(
            [base_row(Email="info@mailinator.com")], "--format", "csv")
        self.assertEqual(code, 0)
        findings = list(csv.DictReader(io.StringIO(out)))
        self.assertEqual([f["code"] for f in findings],
                         ["role_email", "disposable_email"])
        self.assertEqual([f["severity"] for f in findings],
                         ["warning", "warning"])

    def test_cli_csv_format(self):
        code, out, _ = self.run_cli([base_row(Email="bad")],
                                    "--format", "csv")
        self.assertEqual(code, 1)
        self.assertIn("severity,code,row,customer,message,fix", out)
        self.assertIn("invalid_email", out)

    def test_cli_out_file(self):
        path = write_csv([base_row()])
        fd, out_path = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            code = doc.main([path, "--out", out_path])
            self.assertEqual(code, 0)
            with open(out_path, encoding="utf-8") as fh:
                self.assertIn("shopify-customer-doctor", fh.read())
        finally:
            os.unlink(path)
            os.unlink(out_path)

    def test_cli_max_examples(self):
        rows = [base_row(Email="bad%d" % i,
                         Phone="+151255501%02d" % i)
                for i in range(5)]
        code, out, _ = self.run_cli(rows, "--max-examples", "2")
        self.assertEqual(code, 1)
        self.assertIn("and 3 more", out)

    def test_cli_verbose_shows_all(self):
        rows = [base_row(Email="bad%d" % i,
                         Phone="+151255501%02d" % i)
                for i in range(5)]
        code, out, _ = self.run_cli(rows, "--verbose")
        self.assertEqual(code, 1)
        self.assertNotIn("more (use --verbose)", out)


MX_HEADER = ["Email", "First Name", "Last Name", "Phone",
             "Accepts Email Marketing", "Accepts SMS Marketing",
             "Total Spent", "Total Orders", "Tax Exempt", "Tags",
             "Note",
             "Address: Company", "Address: Address1",
             "Address: Address2", "Address: City",
             "Address: Province Code", "Address: Country Code",
             "Address: Zip", "Address: Phone"]


def mx_row(**over):
    row = {h: "" for h in MX_HEADER}
    row.update({
        "Email": "jane@example.com", "First Name": "Jane",
        "Last Name": "Doe", "Phone": "+15125550100",
        "Accepts Email Marketing": "yes",
        "Accepts SMS Marketing": "yes",
        "Total Spent": "149.99", "Total Orders": "3",
        "Tax Exempt": "no", "Tags": "vip",
        "Address: Address1": "1 Main St", "Address: City": "Austin",
        "Address: Province Code": "TX",
        "Address: Country Code": "US", "Address: Zip": "78701",
    })
    row.update(over)
    return row


def audit_mx_rows(rows, header=MX_HEADER):
    path = write_csv(rows, header=header)
    try:
        loaded, _ = doc.load_rows(path)
    finally:
        os.unlink(path)
    return loaded, doc.audit(loaded)


def blank_mx_address(row):
    for h in MX_HEADER:
        if h.startswith("Address:"):
            row[h] = ""
    return row


class TestMatrixify(unittest.TestCase):
    def test_matrixify_fixture_audits_clean(self):
        rows, findings = audit_mx_rows([mx_row()])
        self.assertEqual(findings, [])
        self.assertEqual(rows[0]["addr_city"], "Austin")
        self.assertEqual(rows[0]["addr_country"], "US")
        summary = doc.summarize(rows, findings)
        self.assertEqual(summary["customers"], 1)
        self.assertEqual(summary["countries"], {"US": 1})
        self.assertEqual(summary["total_spent_sum"], "149.99")

    def test_matrixify_cli_exit_0(self):
        path = write_csv([mx_row()], header=MX_HEADER)
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = doc.main([path])
        finally:
            os.unlink(path)
        self.assertEqual(code, 0)
        self.assertIn("Customers: 1", out.getvalue())

    def test_matrixify_second_address_row_not_duplicate(self):
        # The second row carries a broken second address; only the
        # first address row is audited, so it stays silent.
        rows, findings = audit_mx_rows([
            mx_row(),
            mx_row(**{"Address: Address1": "",
                     "Address: City": "Denver",
                     "Address: Zip": "bad!zip"})])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["addr_city"], "Austin")
        self.assertNotIn("duplicate_email", codes(findings))
        self.assertEqual(findings, [])

    def test_matrixify_address_checks_use_first_address(self):
        _, findings = audit_mx_rows([mx_row(**{
            "Address: Address1": "", "Address: Zip": ""})])
        self.assertIn("incomplete_default_address", codes(findings))

    def test_matrixify_no_colon_address_headers(self):
        header = ["Address Company" if h == "Address: Company"
                  else "Address Line 1" if h == "Address: Address1"
                  else "Address Line 2" if h == "Address: Address2"
                  else h.replace("Address: ", "Address ")
                  for h in MX_HEADER]
        row = mx_row()
        renamed = {new: row[old]
                   for old, new in zip(MX_HEADER, header)}
        rows, findings = audit_mx_rows([renamed], header=header)
        self.assertEqual(findings, [])
        self.assertEqual(rows[0]["addr_address1"], "1 Main St")

    def test_matrixify_marketing_status_columns(self):
        header = ["Email Marketing: Status"
                  if h == "Accepts Email Marketing"
                  else "SMS Marketing: Status"
                  if h == "Accepts SMS Marketing" else h
                  for h in MX_HEADER]
        row = mx_row(**{"Email Marketing: Status": "subscribed",
                        "SMS Marketing: Status": "not_subscribed"})
        # mx_row only knows the Accepts spellings; fill by position.
        values = [row.get(h, "") for h in MX_HEADER]
        renamed = dict(zip(header, values))
        renamed["Email Marketing: Status"] = "subscribed"
        renamed["SMS Marketing: Status"] = "not_subscribed"
        rows, findings = audit_mx_rows([renamed], header=header)
        self.assertEqual(findings, [])
        self.assertEqual(rows[0]["accepts_email"], "yes")
        self.assertEqual(rows[0]["accepts_sms"], "no")

    def test_matrixify_no_address_repeat_still_duplicate(self):
        rows, findings = audit_mx_rows([
            blank_mx_address(mx_row()),
            blank_mx_address(mx_row())])
        self.assertEqual(len(rows), 2)
        self.assertEqual(codes(findings).count("duplicate_email"), 1)


class TestSamples(unittest.TestCase):
    def sample(self, name):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "samples", name)
        rows, _ = doc.load_rows(path)
        findings = doc.audit(rows)
        return rows, findings, doc.summarize(rows, findings)

    def test_clean_sample(self):
        rows, findings, summary = self.sample("clean.csv")
        self.assertEqual(len(rows), 3)
        self.assertEqual(findings, [])
        self.assertEqual(summary["health_score"], 100)

    def test_warnings_only_sample(self):
        rows, findings, summary = self.sample("warnings-only.csv")
        self.assertEqual(summary["errors"], 0)
        self.assertEqual(summary["warnings"], 6)
        self.assertEqual(summary["health_score"], 40)

    def test_messy_sample(self):
        rows, findings, summary = self.sample("sample.csv")
        self.assertEqual(len(rows), 10)
        self.assertEqual(summary["errors"], 15)
        self.assertEqual(summary["warnings"], 18)
        self.assertEqual(summary["health_score"], 0)


if __name__ == "__main__":
    unittest.main()
