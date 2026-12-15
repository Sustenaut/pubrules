//! The words the tool prints.

/// The greeting.
pub fn greeting() -> &'static str {
    "hello"
}

pub fn shout() -> String {
    greeting().to_uppercase()
}
