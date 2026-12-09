use std::collections::HashSet;
use std::time::{Duration, Instant};

pub const IDLE_RESET_DURATION: Duration = Duration::from_secs(8);

pub struct PendingReplacement {
    pub backspaces: usize,
    pub text: String,
    pub hwnd: isize,
    pub switch_requested: bool,
    pub target_language: u32,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TypedUnit {
    pub text: String,
    pub display_backspaces: usize,
}

#[derive(Default)]
pub struct HookState {
    pub typed_units: Vec<TypedUnit>,
    pub skip_until_boundary: bool,
    pub last_hwnd: isize,
    pub last_key_time: Option<Instant>,
    pub modifiers: HashSet<u32>,
    pub shift_keys: HashSet<u32>,
    pub suppressed_keys: HashSet<u32>,
    pub pending: Option<PendingReplacement>,
}

impl HookState {
    pub fn on_hwnd_or_idle(&mut self, hwnd: isize, now: Instant) {
        if self.last_hwnd != hwnd {
            self.last_hwnd = hwnd;
            self.clear_word();
            self.skip_until_boundary = false;
        } else if self
            .last_key_time
            .is_some_and(|last| now.saturating_duration_since(last) > IDLE_RESET_DURATION)
        {
            self.clear_word();
            self.skip_until_boundary = false;
        }
        self.last_key_time = Some(now);
    }

    pub fn push_text(&mut self, text: &str) {
        self.push_text_with_backspaces(text, text.chars().count());
    }

    pub fn push_text_with_backspaces(&mut self, text: &str, display_backspaces: usize) {
        let mut chars = text.chars();
        if let Some(first) = chars.next() {
            if chars.next().is_none() {
                self.typed_units.push(TypedUnit {
                    text: first.to_string(),
                    display_backspaces: display_backspaces.max(1),
                });
                return;
            }
        }
        let unit_count = text.chars().count();
        if unit_count == 0 {
            return;
        }
        if display_backspaces == unit_count {
            for ch in text.chars() {
                self.typed_units.push(TypedUnit {
                    text: ch.to_string(),
                    display_backspaces: 1,
                });
            }
        } else {
            self.typed_units.push(TypedUnit {
                text: text.to_owned(),
                display_backspaces: display_backspaces.max(1),
            });
        }
    }

    pub fn backspace(&mut self) {
        let Some(last) = self.typed_units.last_mut() else {
            return;
        };
        if last.display_backspaces > 1 {
            let char_len = last.text.chars().count();
            if char_len > 1 {
                last.text.pop();
                last.display_backspaces -= 1;
                return;
            }
            if matches!(last.text.as_str(), "G" | "T" | "B") && last.display_backspaces == 2 {
                // Deleting 'أ'/'إ'/'آ' from shifted Windows Arabic ligature "لأ"/"لإ"/"لآ" leaves 'ل' ('g').
                last.text = "g".to_owned();
                last.display_backspaces = 1;
                return;
            }
        }
        self.typed_units.pop();
    }

    pub fn word(&self) -> String {
        let mut out = String::new();
        for unit in &self.typed_units {
            out.push_str(&unit.text);
        }
        out
    }

    pub fn backspaces(&self) -> usize {
        self.typed_units.iter().map(|u| u.display_backspaces).sum()
    }

    pub fn clear_word(&mut self) {
        self.typed_units.clear();
    }
}

pub fn is_digit_char(character: char) -> bool {
    character.is_ascii_digit()
        || ('\u{0660}'..='\u{0669}').contains(&character)
        || ('\u{06F0}'..='\u{06F9}').contains(&character)
}

pub fn is_identifier_connector(character: char) -> bool {
    matches!(
        character,
        '_' | '@' | '+' | '=' | '\\' | '#' | '$' | '%' | '&' | '*'
    )
}

pub fn is_word_break_reset(character: char) -> bool {
    matches!(
        character,
        ' ' | '\u{00A0}' | '\t' | '\n' | '\r' | '!' | '?' | '؟' | '،' | '؛' | '(' | ')' | '{'
            | '}' | '"' | '«' | '»'
    )
}

pub fn is_word_character(character: char) -> bool {
    // Digits are intentionally excluded; Arabic diacritics are kept inside words.
    !is_digit_char(character)
        && (character.is_alphabetic()
            || ('\u{064B}'..='\u{065F}').contains(&character)
            || character == '\u{0670}'
            || matches!(
                character,
                '\'' | '’' | '-' | '`' | '[' | ']' | ';' | ',' | '.' | '/'
            ))
}

pub fn safe_vk_index(vk_code: u32) -> Option<usize> {
    if vk_code < 256 {
        Some(vk_code as usize)
    } else {
        None
    }
}

pub fn encode_utf16_units(text: &str) -> Vec<u16> {
    text.encode_utf16().collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lam_alef_counts_as_two_backspaces_and_single_backspace_deletes_alef() {
        let mut state = HookState::default();
        // On Windows Arabic 101, physical 'b' produces "لا" (2 Unicode chars).
        state.push_text("لا");
        state.push_text("خ");
        state.push_text("خ");
        state.push_text("ن");
        assert_eq!(state.word(), "لاخخن");
        assert_eq!(state.backspaces(), 5);

        state.backspace();
        assert_eq!(state.word(), "لاخخ");
        assert_eq!(state.backspaces(), 4);

        // Removing 'ا' leaves 'ل' just like Windows editor Backspace does.
        let mut lam_only = HookState::default();
        lam_only.push_text("لا");
        lam_only.backspace();
        assert_eq!(lam_only.word(), "ل");
        assert_eq!(lam_only.backspaces(), 1);
    }

    #[test]
    fn digits_are_excluded_from_word_characters() {
        for ch in '0'..='9' {
            assert!(!is_word_character(ch));
        }
        assert!(!is_word_character('٥'));
        assert!(is_word_character('a'));
        assert!(is_word_character('ض'));
        assert!(is_word_character(';'));
    }

    #[test]
    fn hwnd_change_and_idle_timeout_clear_buffered_word() {
        let mut state = HookState::default();
        let t0 = Instant::now();
        state.on_hwnd_or_idle(100, t0);
        state.push_text("اثممخ");
        assert_eq!(state.word(), "اثممخ");

        // Changing foreground window clears buffer immediately.
        state.on_hwnd_or_idle(200, t0 + Duration::from_millis(50));
        assert!(state.word().is_empty());

        // Exceeding idle timeout clears buffer.
        state.push_text("sghl");
        state.on_hwnd_or_idle(200, t0 + IDLE_RESET_DURATION + Duration::from_secs(1));
        assert!(state.word().is_empty());
    }

    #[test]
    fn vk_index_bounds_are_enforced() {
        assert_eq!(safe_vk_index(0), Some(0));
        assert_eq!(safe_vk_index(255), Some(255));
        assert_eq!(safe_vk_index(256), None);
        assert_eq!(safe_vk_index(u32::MAX), None);
    }

    #[test]
    fn shifted_arabic_ligature_tracks_two_backspaces_and_single_backspace_leaves_lam() {
        let mut state = HookState::default();
        // On Windows Arabic 101, Shift+G emits "لأ" (2 UTF-16 code units) while detection uses "G".
        state.push_text_with_backspaces("G", 2);
        state.push_text("p");
        state.push_text("l");
        state.push_text("]");
        assert_eq!(state.word(), "Gpl]");
        assert_eq!(state.backspaces(), 5);

        let mut lig = HookState::default();
        lig.push_text_with_backspaces("G", 2);
        assert_eq!(lig.backspaces(), 2);
        lig.backspace();
        assert_eq!(lig.word(), "g");
        assert_eq!(lig.backspaces(), 1);
    }

    #[test]
    fn diacritics_are_word_chars_and_digits_are_detected() {
        assert!(is_word_character('\u{064E}')); // fatha
        assert!(is_word_character('\u{0651}')); // shadda
        assert!(is_digit_char('5'));
        assert!(is_digit_char('٥'));
        assert!(is_identifier_connector('_'));
        assert!(is_word_break_reset(' '));
        assert!(!is_word_break_reset('.'));
    }

    #[test]
    fn utf16_units_encode_bmp_and_surrogate_pairs() {
        let units = encode_utf16_units("hello 😀 ");
        assert_eq!(units.len(), 9);
        assert_eq!(units[6], 0xD83D);
        assert_eq!(units[7], 0xDE00);
        assert_eq!(units[8], b' ' as u16);
    }
}
