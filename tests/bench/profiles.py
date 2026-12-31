"""Fresh processes on the same display backend and font where available."""

from pathlib import Path
from subprocess import check_output


def command(name, pt, out):
    font = "DejaVu Sans Mono"
    px = round(pt * 96 / 72)
    size = "120x36"
    if name == "contour":
        (out / "contour.yml").write_text(f"""default_profile: main
profiles:
    main:
        size_indicator_on_resize: false
        terminal_size:
            columns: 120
            lines: 36
        font:
            size: {pt}
            regular:
                family: {font}
""")
    if name == "wezterm":
        (out / "wez.lua").write_text(f"""local wez = require 'wezterm'
return {{font=wez.font('{font}'), font_size={pt}, initial_cols=120, initial_rows=36,
         check_for_updates=false, enable_tab_bar=false, enable_wayland=false,
         window_padding={{left=0,right=0,top=0,bottom=0}}}}
""")
    fontdir = Path(check_output(["fc-match", "-f", "%{file}", font], text=True)).parent
    options = {
        "alacritty": [
            "-vv",
            "--config-file",
            "/dev/null",
            "-o",
            "general.ipc_socket=false",
            "-o",
            "window.dimensions.columns=120",
            "-o",
            "window.dimensions.lines=36",
            "-o",
            f'font.normal.family="{font}"',
            "-o",
            f"font.size={pt}.0",
            "-e",
        ],
        "kitty": [
            "--debug-rendering",
            "--config",
            "NONE",
            "-o",
            "linux_display_server=x11",
            "-o",
            "remember_window_size=no",
            "-o",
            "initial_window_width=120c",
            "-o",
            "initial_window_height=36c",
            "-o",
            f"font_family={font}",
            "-o",
            f"font_size={pt}",
        ],
        "wezterm": [
            "--config-file",
            str(out / "wez.lua"),
            "start",
            "--always-new-process",
            "--cwd",
            str(Path.cwd()),
            "--",
        ],
        "ghostty": [
            "--config-default-files=false",
            "--gtk-single-instance=false",
            "--window-width=120",
            "--window-height=36",
            "--window-decoration=false",
            f"--font-family={font}",
            f"--font-size={pt}",
            "-e",
        ],
        "foot": ["-F", "-c", "/dev/null", "-f", f"{font}:pixelsize={px}"],
        "xfce4-terminal": [
            "--disable-server",
            "--hide-menubar",
            "--hide-scrollbar",
            "--geometry=" + size,
            f"--font={font} {pt}",
            "-x",
        ],
        "konsole": [
            "--separate",
            "--builtin-profile",
            "--hide-menubar",
            "--hide-toolbars",
            "-p",
            f"Font={font},{pt},-1,5,50,0,0,0,0,0",
            "-p",
            "TerminalColumns=120",
            "-p",
            "TerminalRows=36",
            "-e",
        ],
        "xterm": ["-fa", font, "-fs", str(pt), "-geometry", size, "-e"],
        "st": ["-f", f"{font}:pixelsize={px}", "-g", size, "-e"],
        "urxvt": ["-fn", f"xft:{font}:pixelsize={px}", "-geometry", size, "-e"],
        "contour": [
            "terminal",
            "config",
            str(out / "contour.yml"),
            "early-exit-threshold",
            "0",
            "working-directory",
            str(Path.cwd()),
        ],
        "zutty": [
            "-fontpath",
            str(fontdir),
            "-font",
            "DejaVuSansMono",
            "-fontsize",
            str(px),
            "-geometry",
            size,
            "-glinfo",
            "-e",
        ],
    }
    return [name, *options[name]]
