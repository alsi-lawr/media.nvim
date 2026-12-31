# Terminal and Neovim costs

The headless test saves the output of the helper. The other tests
send this output at 30 frames per second. The direct test sends it
to the terminal. The replay test sends it through Neovim.

## Test procedure

1. [Run the playback test](terminal-playback.md#full-test).
2. Open the [Nix shell](../tests/terminals.md) with `nix develop`.
3. Set `run` to the playback run directory.
4. Create an output directory for the three tests.

   ```sh
   mkdir -p benchmarks/controls
   out=$(mktemp -d benchmarks/controls/run-XXXXXXXX)
   clip="$run/3840/marked.mp4"
   ```

5. Save the output of the helper.

   ```sh
   python3 -B tests/bench/matrix.py "$clip" "$out/headless" headless max
   ```

6. Send the output to Alacritty.

   ```sh
   python3 -B tests/bench/matrix.py "$clip" "$out/direct" alacritty max --mode direct --drawings "$out/headless/drawings"
   ```

7. Send the same output through Neovim.

   ```sh
   python3 -B tests/bench/matrix.py "$clip" "$out/replay" alacritty max --mode replay --drawings "$out/headless/drawings"
   ```

8. Compare the process costs in each `result.json` file.
9. Compare the screen samples from the direct test and the replay test.

## Separate tests

Use a new output directory for each test.

| Option | Task |
|---|---|
| `--pt 18` | Change the font size to 18 points. |
| `--mode palette` | Check terminal colors. |
| `--zink path/to/vulkan-icd.json` | Test Alacritty with the GPU through Mesa Zink. |
