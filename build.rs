fn main() {
    pkg_config::Config::new()
        .atleast_version("2.6")
        .probe("mpv")
        .expect("Install libmpv development files and expose mpv.pc via pkg-config");
}
