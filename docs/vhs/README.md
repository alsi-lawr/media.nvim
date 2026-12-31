# Record the portrait preview

Use Neovim, DejaVu Sans Mono, Go, ttyd 1.7.7 or later, Chrome or Chromium,
and FFmpeg with the `libwebp_anim` encoder. Keep the
[VHS fork](https://github.com/alsi-lawr/vhs/tree/feat/xterm6-capture-modes) in `../vhs`.

1. Save the [source video](../../benchmarks/terminal-playback.md#source-video) as `benchmarks/input/face.mp4`.
2. Move any previous `target/portrait-frames` directory aside.
3. Run these commands from the project root.

   ```sh
   cargo build --release --locked
   go build -C ../vhs -mod=readonly -o "$PWD/target/vhs" .
   TMPDIR="$PWD/target" target/vhs --capture-mode=legacy docs/vhs/portrait.tape
   ffmpeg -y -framerate 20 -i target/portrait-frames/frame-text-%05d.png \
     -c:v libwebp_anim -lossless 1 -loop 0 docs/assets/portrait.webp
   ```

The [tape](portrait.tape) runs [a clean Neovim session](portrait.lua) with silent playback.
FFmpeg encodes the terminal frames losslessly to keep the colour blocks sharp.
