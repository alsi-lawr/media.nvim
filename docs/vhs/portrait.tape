Output target/portrait-frames/

Require nvim
Set Shell bash
Set Theme "Catppuccin Mocha"
Set FontFamily "DejaVu Sans Mono"
Set FontSize 13
Set LineHeight 1.08
Set Columns 120
Set Rows 36
Set CursorBlink false
Set Framerate 20
Set TypingSpeed 65ms

Hide
Type@1ms "nvim --clean -u docs/vhs/portrait.lua"
Enter
Sleep 1s
Type@1ms ":Media "
Show
Type "face.mp4"
Sleep 300ms
Enter
Sleep 7s
Type "q"
Sleep 500ms
Hide
Type@1ms ":qa!"
Enter
