//! A tool whose help goes to the wrong stream.

mod words;

/// What `--help` prints.
const USAGE: &str = "usage: demo-tool";

fn main() {
    if std::env::args().any(|a| a == "--help") {
        eprintln!("{USAGE}");
        std::process::exit(2);
    }
    println!("{}", words::shout());
}
