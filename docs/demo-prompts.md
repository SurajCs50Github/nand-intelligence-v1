# NAND demo: copy-paste prompts

Full NAND, local brain (Qwen3.5 4B on the GPU, vision on). Copy each box into the NAND command box in order.
Times were measured on the development laptop unless marked **rehearse once**.

## Before the demo (5 minutes)

1. Plug the laptop in.
2. Open WhatsApp Desktop, signed in.
3. Open NAND's Chrome once (it stays signed in):

   ```powershell
   .\.venv\Scripts\python.exe run_nand.py --browser
   ```

4. Start NAND about a minute early and wait until the box says **Ready. Local brain on your GPU; nothing leaves this computer.** (~16 s):

   ```powershell
   .\.venv\Scripts\python.exe run_nand.py
   ```

5. Type `new` in the box so the demo starts with a clean conversation.

If anything hangs: **Esc** stops the task, `new` starts over, **Ctrl+Alt+Space** brings the box back.

## 1. "It's running on this laptop" (~5 s)

```
show me your hardware
```

Point at the GPU line: the AI itself is using that GPU right now.

## 2. Change the machine (2–6 s each)

```
switch to dark mode
```

```
set the volume to 30
```

## 3. Write in an app (about 20 s, then about 10 s)

```
make a new note and write a haiku about rain in it
```

```
now add a line at the end that says: written by NAND, on this laptop
```

NAND opens its own note file and writes into it through Windows accessibility, no typing robot, no mouse.

## 4. It can see (7–9 s; first look after start-up ~17 s)

```
what's on my screen?
```

## 5. The web (~5 s)

```
open example.com in the browser and tell me the page's main heading
```

Answer: "Example Domain".

## 6. WhatsApp live edit (**rehearse once**)

Use your own "Message yourself" chat so nothing goes to anyone else. Put WhatsApp next to the box so the class watches the draft change.

```
message <your name> (You) i am coming
```

(Use your own chat's name exactly as WhatsApp shows it, for example `Alex Kim (You)`.)

```
make it longer
```

```
make it sound like i love you
```

```
send it
```

Nothing is sent until a command says "send" (checked in code, not just asked of the AI).

## 7. Teach it a routine (~5 s to save, then one word)

```
make a routine called demo end: switch to light mode, set the volume to 20, say thank you for watching
```

```
demo end
```

## 8. Finale (**rehearse once**)

```
demo finale
```

Paints a "rainy night in Tokyo" wallpaper on the laptop, switches to dark mode, sets the mood, and speaks.

## 9. Proof nothing left the computer (instant, no AI call)

```
privacy report
```

## 10. Put everything back

```
undo
```

Restores wallpaper, theme, icons, volume, brightness and power mode.

## Backup prompts (all measured)

| If a step fails | Use this instead |
| --- | --- |
| Note writing is slow | `what time is it?` (~2 s) |
| Vision is slow | `what windows are open?` (~4 s) |
| WhatsApp misbehaves | `I'm presenting` (hides icons, mutes, performance mode), then `done presenting` |
| Anything else | `mute the sound` / `switch to light mode` |
