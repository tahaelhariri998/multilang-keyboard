import unittest

from wordfreq import top_n_list

import main
import settings
import spellchecker


class SpellcheckerWordTests(unittest.TestCase):
    def test_english_and_arabic_word_typos_recover(self):
        en_cases = [
            ("teh", "the"),
            ("recieve", "receive"),
            ("definately", "definitely"),
            ("seperate", "separate"),
            ("langauge", "language"),
            ("keybaord", "keyboard"),
            ("progamming", "programming"),
        ]
        for raw, expected in en_cases:
            with self.subTest(raw=raw):
                rep, lang, reason = spellchecker.spellcheck_live_word(raw)
                self.assertEqual((rep, lang, reason), (expected, "en", "spelling"))

        ar_cases = [
            ("المتسفح", "المتصفح"),
            ("البرناج", "البرنامج"),
            ("لاكن", "لكن"),
            ("هاذا", "هذا"),
            ("ذالك", "ذلك"),
            ("استحدام", "استخدام"),
            ("اللوحه", "اللوحة"),
            ("املائى", "إملائي"),
            ("كمبوتر", "كمبيوتر"),
            ("مههمة", "مهمة"),
            ("تطببيق", "تطبيق"),
        ]
        for raw, expected in ar_cases:
            with self.subTest(raw=raw):
                rep, lang, reason = spellchecker.spellcheck_live_word(raw)
                self.assertEqual((rep, lang, reason), (expected, "ar", "spelling"))

        self.assertEqual(
            spellchecker.spellcheck_live_word("proogram"),
            ("program", "en", "spelling"),
        )
        for valid_double in ("ممتاز", "اللغة", "book", "letter", "committed"):
            with self.subTest(valid_double=valid_double):
                self.assertEqual(spellchecker.spellcheck_live_word(valid_double)[0], None)

    def test_ambiguous_arabic_typo_lists_suggestions_without_live_autofix(self):
        self.assertEqual(spellchecker.spellcheck_live_word("التدقق"), (None, None, ""))
        lang, suggestions, auto_fix = spellchecker.suggest_word("التدقق")
        self.assertEqual(lang, "ar")
        self.assertFalse(auto_fix)
        self.assertTrue(
            any(cand in suggestions for cand in ("التحقق", "التدقيق", "التدفق"))
        )

    def test_zero_false_positives_on_valid_minimal_pairs_code_and_5k_benchmark(self):
        protected = [
            "كتابه",
            "مشكله",
            "عمله",
            "علي",
            "الكاتبة",
            "الوجه",
            "المياه",
            "اللذين",
            "يُكتب",
            "Hحمد",
            "خطH",
            "camelCase",
            "snake_case",
            "API",
            "PyInstaller",
            "KDE",
            "Taha",
            "Wayland",
            "Linux",
            "v1.2.0",
            "https://example.com",
        ]
        for token in protected:
            with self.subTest(token=token):
                self.assertEqual(spellchecker.spellcheck_live_word(token)[0], None)

        # Custom dictionary suppresses corrections cleanly.
        self.assertEqual(
            spellchecker.spellcheck_live_word("teh", custom_words={"teh"}),
            (None, None, ""),
        )

        # Curated contraction/archaic entries intentionally normalized are allowed here.
        expected_curated = set(spellchecker.COMMON_ENGLISH_TYPOS) | set(
            spellchecker._CONTRACTION_MAP
        )
        en5k = top_n_list("en", 5000)
        fp_en = [
            w
            for w in en5k
            if w not in expected_curated
            and spellchecker.spellcheck_live_word(w)[0] is not None
        ]
        self.assertEqual(fp_en, [])

        expected_ar = set(spellchecker.COMMON_ARABIC_TYPOS)
        ar5k = top_n_list("ar", 5000)
        fp_ar = [
            w
            for w in ar5k
            if w not in expected_ar
            and spellchecker._arabic_al_ha_fix(w, strict_live=True) is None
            and spellchecker.spellcheck_live_word(w)[0] is not None
        ]
        self.assertEqual(fp_ar, [])


class SpellcheckerSentenceAndMonitorTests(unittest.TestCase):
    def test_cross_layout_vs_in_language_typo_arbitration(self):
        monitor = main.TypingMonitor(lambda _status: None)
        # Establish English sentence context, then type "thd" (typo for "the"):
        self.assertEqual(monitor.evaluate_word("read"), (None, None, False, ""))
        rep, lang, switch_layout, kind = monitor.evaluate_word("thd")
        self.assertEqual((rep, lang, switch_layout, kind), ("the", "en", False, "spelling"))

        # Establish Arabic sentence context, then type "عقى" (typo for "على"):
        monitor.reset_sentence()
        self.assertEqual(monitor.evaluate_word("الكتاب"), (None, None, False, ""))
        rep, lang, switch_layout, kind = monitor.evaluate_word("عقى")
        self.assertEqual((rep, lang, switch_layout, kind), ("على", "ar", False, "spelling"))

        # Real wrong-layout words still switch layouts!
        monitor.reset_sentence()
        self.assertEqual(monitor.evaluate_word("hgg,pm"), ("اللوحة", "ar", True, "layout"))
        self.assertEqual(monitor.evaluate_word("اثممخ"), ("hello", "en", True, "layout"))

    def test_live_sentence_context_rules_and_toggles(self):
        monitor = main.TypingMonitor(lambda _status: None)
        self.assertEqual(monitor.evaluate_word("Hello", boundary=" "), (None, None, False, ""))
        self.assertEqual(monitor.evaluate_word("world", boundary="."), (None, None, False, ""))
        rep, lang, switch_layout, kind = monitor.evaluate_word("this")
        self.assertEqual((rep, lang, switch_layout, kind), ("This", "en", False, "sentence"))

        # Standalone lowercase 'i' capitalizes after English prose, NOT after code keywords.
        self.assertEqual(monitor.evaluate_word("and"), (None, None, False, ""))
        self.assertEqual(monitor.evaluate_word("i"), ("I", "en", False, "sentence"))
        self.assertEqual(monitor.evaluate_word("for"), (None, None, False, ""))
        self.assertEqual(monitor.evaluate_word("i"), (None, None, False, ""))

        # Arabic contextual follow-up and live 'a' capitalization at sentence start.
        monitor.reset_sentence()
        monitor.evaluate_word("Hello", boundary=".")
        self.assertEqual(monitor.evaluate_word("a"), ("A", "en", False, "sentence"))

        monitor.reset_sentence()
        monitor.evaluate_word("ان")
        self.assertEqual(
            monitor.evaluate_word("شالله"),
            ("شاء الله", "ar", False, "sentence"),
        )

        # Respects disabled settings independently.
        off_cfg = settings.AppSettings(auto_layout_switch=False, spellcheck_enabled=False)
        off_mon = main.TypingMonitor(lambda _status: None, settings=off_cfg)
        self.assertEqual(off_mon.evaluate_word("اثممخ"), (None, None, False, ""))
        self.assertEqual(off_mon.evaluate_word("teh"), (None, None, False, ""))

        layout_only = settings.AppSettings(auto_layout_switch=True, spellcheck_enabled=False)
        lo_mon = main.TypingMonitor(lambda _status: None, settings=layout_only)
        self.assertEqual(lo_mon.evaluate_word("اثممخ"), ("hello", "en", True, "layout"))
        self.assertEqual(lo_mon.evaluate_word("teh"), (None, None, False, ""))

    def test_check_text_and_correct_text_full_sentences(self):
        ar_text = "انشاء الله و لكن و لاكن في في مرحبا ، كيف"
        self.assertEqual(
            spellchecker.correct_text(ar_text),
            "إن شاء الله ولكن ولكن في مرحبا، كيف",
        )

        en_text = "this is a apple and i should of read the the book. a user, an hour, and an Uber work well."
        corrected_en = spellchecker.correct_text(en_text)
        self.assertEqual(
            corrected_en,
            "This is an apple and I should have read the book. A user, an hour, and an Uber work well.",
        )

        mixed_res = spellchecker.check_text("this is sghl and teh المتسفح")
        kinds = {issue.kind for issue in mixed_res.issues}
        self.assertEqual(kinds, {"layout", "spelling", "sentence"})
        self.assertEqual(mixed_res.corrected, "This is سلام and the المتصفح")


if __name__ == "__main__":
    unittest.main()
