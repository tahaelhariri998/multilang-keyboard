import unittest

from wordfreq import top_n_list, zipf_frequency

import main
import recognizer


class RecognizerRegressionTests(unittest.TestCase):
    def test_english_words_with_gh_are_recovered_from_arabic_layout(self):
        cases = {
            "قهلاف": "right",
            "ىهلاف": "night",
            "ةهلاف": "might",
            "مهلاف": "light",
            "فاخعلاف": "thought",
            "فاقخعلا": "through",
            "ثىخعلا": "enough",
            "لاقهلاف": "bright",
            "ثهلاف": "eight",
            "شمفاخعلا": "although",
        }
        for typed, expected in cases.items():
            with self.subTest(typed=typed):
                self.assertEqual(main.TypingMonitor._recognize(typed), (expected, "en"))

    def test_arabic_presentation_forms_map_to_english(self):
        self.assertEqual(main.TypingMonitor._recognize("\ufefbخخن"), ("book", "en"))
        self.assertEqual(main.TypingMonitor._recognize("\ufef7خخن"), (None, None))
        self.assertTrue(recognizer.has_arabic("\ufefbخخن"))
        self.assertEqual(recognizer.to_english("\ufefbخخن"), "book")

    def test_shifted_hamza_and_capslock_arabic_words_are_recovered(self):
        cases = {
            "Hkh": "أنا",
            "Ygn": "إلى",
            "hgNk": "الآن",
            "hBk": "الآن",
            "Hpl]": "أحمد",
            "Hvd]": "أريد",
            "Y`h": "إذا",
            "hG,g": "الأول",
            "SGHL": "سلام",
            "Sghl": "سلام",
        }
        for typed, expected in cases.items():
            with self.subTest(typed=typed):
                self.assertEqual(main.TypingMonitor._recognize(typed), (expected, "ar"))

    def test_trailing_punctuation_arabic_to_english_for_stems_of_three_or_more(self):
        self.assertEqual(main.TypingMonitor._recognize("اثممخو"), ("hello,", "en"))
        self.assertEqual(main.TypingMonitor._recognize("اثممخز"), ("hello.", "en"))

    def test_english_words_with_trailing_punctuation_are_never_corrupted(self):
        for token in ("of.", "a,", "a;", "i,", "s,", "d,", "t;", "r'", "l,", "p/", "o'", "uk;", "u."):
            with self.subTest(token=token):
                self.assertEqual(main.TypingMonitor._recognize(token), (None, None))

    def test_windows_shift_arabic_buffers_never_corrupt_real_arabic_words(self):
        for token in ("Hي", "Nخر", "خطH", "هى"):
            with self.subTest(token=token):
                self.assertEqual(main.TypingMonitor._recognize(token), (None, None))

    def test_code_tokens_urls_and_numbers_are_untouched(self):
        for token in ("main.py", "google.com", "v1.0", "arr[i]", "test.txt", "README.md", "user/repo"):
            with self.subTest(token=token):
                self.assertEqual(main.TypingMonitor._recognize(token), (None, None))

    def test_arabic_words_ending_with_dal_bracket_still_recover(self):
        for typed, expected in (("uk]", "عند"), ("u]]", "عدد"), ("Hp]", "أحد"), ("r]", "قد")):
            with self.subTest(typed=typed):
                self.assertEqual(main.TypingMonitor._recognize(typed), (expected, "ar"))

    def test_two_letter_collisions_are_protected(self):
        protected = (
            "gh", "td", "lk", "hg", "gl", "ig", "ls", "cd", "ui", "io", "id",
            "فخ", "هب", "شى", "هس", "خب", "شف", "سف", "رس", "خا", "ثي", "مث",
        )
        for token in protected:
            with self.subTest(token=token):
                self.assertEqual(recognizer.recognize(token), (None, None))

    def test_less_frequent_english_and_arabic_words_recover(self):
        for expected in (
            "progression", "rejection", "shuttle", "spotlight",
            "terrific", "debugger", "middleware", "placeholder",
        ):
            with self.subTest(expected=expected):
                typed = recognizer.to_arabic(expected)
                self.assertEqual(recognizer.recognize(typed), (expected, "en"))
        self.assertEqual(recognizer.recognize("ىخز"), ("no.", "en"))
        self.assertEqual(recognizer.recognize("لخز"), ("go.", "en"))

        for typed, expected in (
            ("pg,", "حلو"),
            ("p/;", "حظك"),
            ("sl;", "سمك"),
            ("sg;", "سلك"),
            ("vf'", "ربط"),
            ("kd,.", "نيوز"),
            ("pt/", "حفظ"),
            ("sr'", "سقط"),
            ("hgljwtp", "المتصفح"),
            ("jgrhzdh", "تلقائيا"),
            ("hojwhvhj", "اختصارات"),
            ("hghu]h]hj", "الاعدادات"),
            ("jidzm", "تهيئة"),
        ):
            with self.subTest(typed=typed):
                self.assertEqual(recognizer.recognize(typed), (expected, "ar"))

    def test_all_shifted_english_on_arabic_layout_recovers_with_source_layout(self):
        self.assertEqual(recognizer.recognize("HELLO", source_layout="ar"), ("HELLO", "en"))
        self.assertEqual(recognizer.recognize("OK", source_layout="ar"), ("OK", "en"))
        self.assertEqual(recognizer.recognize("HY", source_layout="ar"), (None, None))
        self.assertEqual(recognizer.recognize("SGHL", source_layout="ar"), (None, None))
        self.assertEqual(recognizer.recognize("HL", source_layout="ar"), (None, None))
        # Without source_layout='ar', pure ASCII English stays untouched.
        self.assertEqual(recognizer.recognize("HELLO"), (None, None))
        self.assertEqual(recognizer.recognize("OK"), (None, None))

        # Lowercase/symbol US-typed Arabic still recovers even if KWin/Fcitx5 desyncs source_layout='ar'.
        self.assertEqual(recognizer.recognize("sghl", source_layout="ar"), ("سلام", "ar"))
        self.assertEqual(recognizer.recognize("lvpfh", source_layout="ar"), ("مرحبا", "ar"))
        self.assertEqual(recognizer.recognize("hgg,pm", source_layout="ar"), ("اللوحة", "ar"))

    def test_benchmark_zero_false_positives_and_high_recall(self):
        en_top3k = top_n_list("en", 3000)
        en_top10k = top_n_list("en", 10000)
        ar_top10k = top_n_list("ar", 10000)

        fp_punct = [
            w + p
            for w in en_top3k
            for p in (",", ".", ";", "'", "/")
            if recognizer.recognize(w + p, zipf_fn=zipf_frequency)[1] == "ar"
        ]
        self.assertEqual(fp_punct, [])

        fp_en = [
            w for w in en_top10k
            if recognizer.recognize(w, zipf_fn=zipf_frequency)[1] == "ar"
        ]
        self.assertEqual(fp_en, [])

        fp_ar = [
            w for w in ar_top10k
            if recognizer.recognize(w, zipf_fn=zipf_frequency)[1] == "en"
        ]
        self.assertEqual(fp_ar, [])

        def sim_win_ar(word):
            out, i = [], 0
            while i < len(word):
                if word.startswith("لأ", i):
                    out.append("G")
                    i += 2
                elif word.startswith("لإ", i):
                    out.append("T")
                    i += 2
                elif word.startswith("لآ", i):
                    out.append("B")
                    i += 2
                elif word[i] == "أ":
                    out.append("H")
                    i += 1
                elif word[i] == "إ":
                    out.append("Y")
                    i += 1
                elif word[i] == "آ":
                    out.append("N")
                    i += 1
                else:
                    out.append(word[i])
                    i += 1
            return "".join(out)

        fp_win_shift = [
            (w, sim_win_ar(w))
            for w in ar_top10k[:5000]
            if sim_win_ar(w) != w
            and recognizer.recognize(sim_win_ar(w), zipf_fn=zipf_frequency) != (None, None)
        ]
        self.assertEqual(fp_win_shift, [])

        en_words = [w for w in en_top3k[:500] if w.isascii() and len(w) >= 3]
        en_hits = sum(
            1 for w in en_words
            if recognizer.recognize(recognizer.to_arabic(w), zipf_fn=zipf_frequency) == (w, "en")
        )
        self.assertGreater(en_hits / len(en_words), 0.98)

        en_rare = [
            w for w in top_n_list("en", 20000)[8000:20000:10]
            if w.isascii() and w.isalpha() and len(w) >= 3
        ]
        en_rare_hits = sum(
            1 for w in en_rare
            if recognizer.recognize(recognizer.to_arabic(w), zipf_fn=zipf_frequency) == (w, "en")
        )
        self.assertGreater(en_rare_hits / len(en_rare), 0.95)

        ar_to_en_shifted = dict(recognizer.ARABIC_TO_ENGLISH)
        ar_to_en_shifted.update({"أ": "H", "إ": "Y", "آ": "N"})

        def sim_type_ar_on_en(word):
            out, i = [], 0
            while i < len(word):
                if word.startswith("لأ", i):
                    out.append("G")
                    i += 2
                elif word.startswith("لإ", i):
                    out.append("T")
                    i += 2
                elif word.startswith("لآ", i):
                    out.append("B")
                    i += 2
                elif word.startswith("لا", i):
                    out.append("b")
                    i += 2
                else:
                    out.append(ar_to_en_shifted.get(word[i], word[i]))
                    i += 1
            return "".join(out)

        ar_words = [w for w in ar_top10k[:500] if len(w) >= 3 and recognizer.has_arabic(w)]
        ar_hits = sum(
            1 for w in ar_words
            if recognizer.recognize(sim_type_ar_on_en(w), zipf_fn=zipf_frequency)[1] == "ar"
        )
        self.assertGreater(ar_hits / len(ar_words), 0.95)

        ar_rare = [
            w for w in top_n_list("ar", 20000)[8000:20000:10]
            if len(w) >= 3 and recognizer.has_arabic(w) and all(c in ar_to_en_shifted for c in w)
        ]
        ar_rare_hits = sum(
            1 for w in ar_rare
            if recognizer.recognize(sim_type_ar_on_en(w), zipf_fn=zipf_frequency)[1] == "ar"
        )
        self.assertGreater(ar_rare_hits / len(ar_rare), 0.95)


if __name__ == "__main__":
    unittest.main()
