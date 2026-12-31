Output target/portrait-frames/

Require nvim
Set Shell bash
Set Theme "Catppuccin Mocha"
Set WindowBar ColorfulRight
Set WindowBarSize 16
Set BorderRadius 9
Set Padding 0
Set Margin 40
Set MarginFill "docs/vhs/window-shadow.png"
Set FontFamily "DejaVu Sans Mono"
Set FontSize 13
Set LineHeight 1.08
Set Width 1070
Set Height 682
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
Sleep 3s
# The screenshot makes VHS export its window bar and corner mask.
Screenshot target/portrait.png
Sleep 4s
Type "q"
Sleep 500ms
Hide
Type@1ms ":qa!"
Enter
