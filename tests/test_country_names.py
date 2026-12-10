import unittest
import re
from itertools import cycle
from unittest.mock import Mock

from faker import Faker
import phonenumbers
import pycountry

from random_data_bot.country_names import (
    ADDRESS_DETAILS_BY_COUNTRY,
    EU_IBAN_SPECS,
    LOCALE_BY_COUNTRY,
    NAME_GENERATION_ATTEMPTS,
    NameCandidate,
    NamePartGenerator,
    RECENT_NAME_LIMIT,
    RECENT_NAME_PART_LIMIT,
    RECENT_NAMES_BY_COUNTRY,
    SRI_LANKAN_FIRST_NAMES,
    SRI_LANKAN_LAST_NAMES,
    SRI_LANKAN_CITY_DETAILS,
    STREET_NAMES_BY_COUNTRY_AND_CITY,
    calculate_iban_check_digits,
    format_fake_address,
    format_fake_iban,
    generate_fake_address,
    generate_fake_iban,
    generate_distinct_name,
    generate_name,
    get_calling_code,
    resolve_country,
)


class NameVarietyTests(unittest.TestCase):
    def setUp(self):
        RECENT_NAMES_BY_COUNTRY.clear()

    def tearDown(self):
        RECENT_NAMES_BY_COUNTRY.clear()

    @staticmethod
    def candidate(first, last):
        return NameCandidate(f"{first} {last}", (("given", first), ("family", last)))

    def test_avoids_reusing_either_given_name_or_surname(self):
        generate_distinct_name("LK", lambda: self.candidate("Kasun", "Perera"))
        source = Mock(side_effect=[
            self.candidate("Kasun", "Silva"),
            self.candidate("Nethmi", "Perera"),
            self.candidate("Hiruni", "Fernando"),
        ])

        self.assertEqual(generate_distinct_name("LK", source), "Hiruni Fernando")

    def test_compound_given_names_share_component_history(self):
        generate_distinct_name("MX", lambda: self.candidate("Juan Carlos", "García"))
        source = Mock(side_effect=[
            self.candidate("Juan Pablo", "López"),
            self.candidate("Luis Miguel", "Martínez"),
        ])

        self.assertEqual(generate_distinct_name("MX", source), "Luis Miguel Martínez")

    def test_title_case_and_unicode_changes_do_not_bypass_history(self):
        generate_distinct_name("FR", lambda: self.candidate("José", "Martin"))
        source = Mock(side_effect=[
            NameCandidate("Dr. JOSE\u0301 MARTIN", (("given", "JOSE\u0301"), ("family", "MARTIN"))),
            self.candidate("Alice", "Bernard"),
        ])

        self.assertEqual(generate_distinct_name("FR", source), "Alice Bernard")

    def test_small_pool_prefers_new_full_name_to_exact_repeat(self):
        original = self.candidate("Ana", "Silva")
        alternative = self.candidate("Ana", "Costa")
        generate_distinct_name("PT", lambda: original)
        source = Mock(side_effect=cycle([original, alternative, original]))

        self.assertEqual(generate_distinct_name("PT", source), alternative.text)
        self.assertEqual(source.call_count, NAME_GENERATION_ATTEMPTS)

    def test_small_pool_prefers_older_component_when_reuse_is_needed(self):
        generate_distinct_name("PT", lambda: self.candidate("Ana", "Silva"))
        generate_distinct_name("PT", lambda: self.candidate("Beatriz", "Costa"))
        source = Mock(side_effect=cycle([
            self.candidate("Clara", "Costa"),
            self.candidate("Diana", "Silva"),
        ]))

        self.assertEqual(generate_distinct_name("PT", source), "Diana Silva")

    def test_exhausted_pool_still_returns_without_unbounded_retries(self):
        source = Mock(return_value=self.candidate("Ana", "Silva"))
        generate_distinct_name("PT", source)
        source.reset_mock()

        self.assertEqual(generate_distinct_name("PT", source), "Ana Silva")
        self.assertEqual(source.call_count, NAME_GENERATION_ATTEMPTS)

    def test_country_histories_are_independent(self):
        source = Mock(return_value=self.candidate("Alex", "Smith"))
        generate_distinct_name("US", source)
        source.reset_mock()

        self.assertEqual(generate_distinct_name("GB", source), "Alex Smith")
        self.assertEqual(source.call_count, 1)

    def test_history_is_bounded(self):
        for index in range(RECENT_NAME_LIMIT + 5):
            generate_distinct_name("US", lambda: self.candidate(f"First{index}", f"Last{index}"))

        history = RECENT_NAMES_BY_COUNTRY["US"]
        self.assertEqual(len(history), RECENT_NAME_LIMIT)
        self.assertEqual(history[0].text, "First5 Last5")

    def test_faker_formats_are_preserved_and_parts_are_recorded(self):
        locales = {resolve_country(code).locale for code in LOCALE_BY_COUNTRY}
        for locale in sorted(locales):
            with self.subTest(locale=locale):
                generator = NamePartGenerator()
                tracked = Faker(locale, generator=generator)
                original = Faker(locale)
                tracked.seed_instance(42)
                original.seed_instance(42)
                for _ in range(5):
                    candidate = generator.name_candidate()
                    self.assertEqual(candidate.text, original.name())
                    self.assertEqual({kind for kind, _ in candidate.parts}, {"given", "family"})
                    for _, part in candidate.parts:
                        self.assertIn(part, candidate.text)

    def test_sri_lankan_addresses_and_names_share_component_history(self):
        # A fixed random stream makes this an integration regression, not a
        # probabilistic assertion. Restore it for the rest of the test suite.
        random = Faker().random
        previous_state = random.getstate()
        self.addCleanup(random.setstate, previous_state)
        Faker.seed(2026)
        recent = []
        for index in range(60):
            name = generate_name("lk")[0] if index % 2 else generate_fake_address("lk").name
            first, last = name.split(" ", 1)
            self.assertNotIn(first, [parts[0] for parts in recent])
            self.assertNotIn(last, [parts[1] for parts in recent])
            recent.append((first, last))
            recent = recent[-RECENT_NAME_PART_LIMIT:]


class CountryNameTests(unittest.TestCase):
    def test_resolves_standard_country_code(self):
        country = resolve_country("us")

        self.assertEqual(country.code, "US")
        self.assertEqual(country.locale, "en_US")

    def test_resolves_alias(self):
        country = resolve_country("uk")

        self.assertEqual(country.code, "GB")
        self.assertEqual(country.locale, "en_GB")

    def test_rejects_invalid_country_code(self):
        with self.assertRaises(ValueError):
            resolve_country("xx")

    def test_generates_sri_lankan_name(self):
        name, country = generate_name("lk")

        self.assertEqual(country.code, "LK")
        self.assertIn(" ", name)

    def test_sri_lankan_name_pool_has_variety(self):
        self.assertGreaterEqual(len(SRI_LANKAN_FIRST_NAMES), 50)
        self.assertGreaterEqual(len(SRI_LANKAN_LAST_NAMES), 30)

    def test_generated_names_avoid_recent_repeats(self):
        RECENT_NAMES_BY_COUNTRY.clear()

        names = [generate_name("lk")[0] for _ in range(20)]

        self.assertEqual(len(names), len(set(names)))

    def test_generates_fake_address(self):
        address = generate_fake_address("gb")

        self.assertEqual(address.country.code, "GB")
        self.assertTrue(address.name)
        self.assertTrue(address.street)
        self.assertTrue(address.city)
        self.assertTrue(address.postal_code)
        self.assertTrue(address.phone)

    def test_generates_address_for_requested_city(self):
        address = generate_fake_address("mx", "Puebla")

        self.assertEqual(address.country.code, "MX")
        self.assertEqual(address.city, "Puebla")
        self.assertEqual(address.state, "Puebla")
        self.assertEqual(address.postal_code, "72000")

    def test_requested_city_matching_ignores_accents(self):
        address = generate_fake_address("mx", "Cuauhtemoc")

        self.assertEqual(address.city, "Cuauhtémoc")

    def test_rejects_unknown_requested_city(self):
        with self.assertRaises(ValueError):
            generate_fake_address("mx", "Atlantis")

    def test_formats_fake_address(self):
        address = generate_fake_address("lk")
        formatted = format_fake_address(address)

        self.assertIn("Sri Lanka Address", formatted)
        self.assertIn("- Name:", formatted)
        self.assertIn("- Street:", formatted)
        self.assertIn("- Postal Code:", formatted)
        self.assertIn("- Phone:", formatted)

    def test_sri_lankan_city_matches_postal_code(self):
        postal_code_by_city = {
            details["city"]: details["postal_code"] for details in SRI_LANKAN_CITY_DETAILS
        }

        for _ in range(100):
            address = generate_fake_address("lk")
            self.assertEqual(address.postal_code, postal_code_by_city[address.city])

    def test_curated_country_city_matches_postal_code(self):
        curated_country_codes = (
            "ae",
            "ar",
            "au",
            "br",
            "ca",
            "cn",
            "de",
            "fr",
            "gb",
            "in",
            "jp",
            "mt",
            "mx",
            "sg",
            "us",
            "vn",
        )

        for country_code in curated_country_codes:
            valid_details = {
                (details["city"], details["state"], details["postal_code"])
                for details in ADDRESS_DETAILS_BY_COUNTRY[country_code.upper()]
            }

            for _ in range(100):
                address = generate_fake_address(country_code)
                self.assertIn(
                    (address.city, address.state, address.postal_code),
                    valid_details,
                )

    def test_curated_countries_use_city_specific_streets(self):
        curated_country_codes = (
            "ae",
            "ar",
            "au",
            "br",
            "ca",
            "cn",
            "de",
            "fr",
            "gb",
            "in",
            "jp",
            "lk",
            "mt",
            "mx",
            "sg",
            "us",
            "vn",
        )

        for country_code in curated_country_codes:
            street_names_by_city = STREET_NAMES_BY_COUNTRY_AND_CITY[
                country_code.upper()
            ]

            for _ in range(100):
                address = generate_fake_address(country_code)
                city_street_names = street_names_by_city[address.city]
                self.assertTrue(
                    any(street_name in address.street for street_name in city_street_names),
                    f"{country_code}: {address.street} did not match {address.city}",
                )

    def test_mexico_address_includes_matching_neighborhood(self):
        details_by_neighborhood = {
            details["neighborhood"]: details for details in ADDRESS_DETAILS_BY_COUNTRY["MX"]
        }

        for _ in range(100):
            address = generate_fake_address("mx")
            self.assertIsNotNone(address.neighborhood)
            expected = details_by_neighborhood[address.neighborhood]
            self.assertEqual(address.city, expected["city"])
            self.assertEqual(address.state, expected["state"])
            self.assertEqual(address.postal_code, expected["postal_code"])

    def test_us_address_includes_fake_invalid_ssn(self):
        address = generate_fake_address("us")

        self.assertIsNotNone(address.ssn)
        self.assertRegex(address.ssn, r"^9\d{2}-\d{2}-\d{4}$")

    def test_non_us_address_does_not_include_ssn(self):
        self.assertIsNone(generate_fake_address("lk").ssn)
        self.assertIsNone(generate_fake_address("mx").ssn)

    def test_phone_numbers_are_compact_with_country_code(self):
        expected_prefixes = {
            "fr": "+33",
            "mx": "+52",
            "lk": "+94",
            "us": "+1",
            "pl": "+48",
            "mt": "+356",
        }

        for country_code, prefix in expected_prefixes.items():
            for _ in range(25):
                phone = generate_fake_address(country_code).phone
                self.assertTrue(phone.startswith(prefix), phone)
                self.assertRegex(phone, r"^\+[0-9]+$")
                self.assertFalse(phone.startswith("+330"), phone)
                self.assertLessEqual(len(phone), 16, phone)

    def test_all_supported_country_phones_are_compact_international_numbers(self):
        for country_code in ("de", "fr", "gb", "lk", "mt", "mx", "pl", "us"):
            for _ in range(10):
                phone = generate_fake_address(country_code).phone
                self.assertRegex(phone, r"^\+[0-9]+$", f"{country_code}: {phone}")

    def test_calling_code_lookup_covers_phone_metadata_regions(self):
        missing = []
        for country in pycountry.countries:
            country_code = country.alpha_2
            if phonenumbers.country_code_for_region(country_code):
                if not get_calling_code(country_code):
                    missing.append(country_code)

        self.assertEqual([], missing)

    def test_all_phone_metadata_regions_generate_compact_phone_numbers(self):
        bad = []
        for country in pycountry.countries:
            country_code = country.alpha_2
            if not phonenumbers.country_code_for_region(country_code):
                continue

            phone = generate_fake_address(country_code).phone
            if not re.match(r"^\+[0-9]{4,15}$", phone):
                bad.append((country_code, phone))

        self.assertEqual([], bad)

    def test_generates_fake_eu_iban(self):
        fake_iban = generate_fake_iban("de")

        self.assertEqual(fake_iban.country.code, "DE")
        self.assertTrue(fake_iban.iban.startswith("DE"))
        self.assertFalse(fake_iban.iban.startswith("DE00"))
        self.assertEqual(len(fake_iban.iban), iban_length("DE"))
        self.assertNotIn(" ", fake_iban.iban)

        check_digits = fake_iban.iban[2:4]
        bban = fake_iban.iban[4:]
        self.assertNotEqual(check_digits, calculate_iban_check_digits("DE", bban))

    def test_fake_iban_rejects_non_eu_country(self):
        with self.assertRaises(ValueError):
            generate_fake_iban("us")

    def test_formats_fake_iban(self):
        formatted = format_fake_iban(generate_fake_iban("fr"))

        self.assertIn("France Random IBAN", formatted)
        self.assertIn("- IBAN (Random):", formatted)
        self.assertNotIn("intentionally invalid", formatted)


def iban_length(country_code):
    return 4 + sum(
        int(length) for length in re.findall(r"(\d+)[anc]", EU_IBAN_SPECS[country_code])
    )


if __name__ == "__main__":
    unittest.main()
