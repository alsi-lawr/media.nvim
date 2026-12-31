{
  description = "Build and exercise media.nvim in Linux terminals";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/0a961f2ba865a8881a7689536f72d7a37a9b0c9b";

  outputs = { nixpkgs, ... }:
    let
      pkgs = nixpkgs.legacyPackages.x86_64-linux;
      checks = with pkgs; [
        rustc cargo rustfmt clippy pkg-config mpv-unwrapped.dev
        neovim luaPackages.luacheck python3 ffmpeg
      ];
      terminals = with pkgs; [
        alacritty kitty wezterm ghostty foot xfce4-terminal
        kdePackages.konsole xterm st rxvt-unicode contour zutty
      ];
    in
    {
      devShells.x86_64-linux.ci = pkgs.mkShell { packages = checks; };
      devShells.x86_64-linux.default = pkgs.mkShell {
        packages = with pkgs; checks ++ [
          pulseaudio systemd dbus procps sysstat fontconfig dejavu_fonts mesa-demos
          xorg-server xvfb-run xauth xdotool xwininfo xwd weston wayland-utils xwayland
        ] ++ terminals;

        MEDIA_BENCH_VERSIONS = builtins.concatStringsSep ", " (
          map (pkg: "${pkg.pname} ${pkg.version}") (
            (with pkgs; [ neovim mpv-unwrapped mesa xorg-server ]) ++ terminals
          )
        );

        MEDIA_X11 = "${pkgs.libx11}/lib/libX11.so.6";
        shellHook = ''
          export PATH="${./tests/bin}:$PATH"
        '';
      };
    };
}
