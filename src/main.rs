mod graphics;
mod pipe;
mod playback;

type Result<T> = std::result::Result<T, String>;

fn main() -> std::process::ExitCode {
    match pipe::serve() {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(message) => {
            eprintln!("{message}");
            std::process::ExitCode::FAILURE
        }
    }
}
