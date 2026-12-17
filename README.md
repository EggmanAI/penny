# Penny

Penny is a pencil who lives on your Windows screen, talks with you, and draws while she teaches.

[![Penny draws while she explains](media/penny-demo.gif)](media/penny-demo.mp4)

**[Watch the video with sound](media/penny-demo.mp4)** (3 and a half minutes). The answers, her voice and the lesson drawings are Penny's own; I'm the one asking. The waits and one failed try at opening a PDF are cut.

<details>
<summary><b>What a lesson feels like</b></summary>

You have a tricky page open and you speak out loud:

> **You:** Hey Penny, explain this.
>
> **Penny:** Sure. Let's look at the middle part first. *(she circles it by hand on your screen while she talks)*
>
> **You:** Wait, take me to the blackboard.
>
> *(a full-screen blackboard rolls down and she picks up chalk)*
>
> **Penny:** Here is how the pieces fit together. Now draw it back for me.
>
> *(she hands you the pen, you sketch your answer, and she checks it)*
>
> **Penny:** The left side is spot on. Right here on the right, this line goes the other way.

You can interrupt her at any moment. Just start talking and she stops and listens.

</details>

## What she can do

- **Draws on your screen** while she explains, over whatever you have open.
- **Shares a whiteboard with you**, and checks what you draw.
- **Studies PDFs with you**: highlights, fills in answers, and never changes your file.
- **Lets you interrupt.** Start talking and she stops and listens.
- **Quizzes you**, and asks again later about what you missed.

<details>
<summary><b>Everything she can do</b></summary>

- **Draw right on your screen.** She explains out loud and sketches by hand, stroke by stroke, over whatever window you have open.
- **A real whiteboard.** Say "open the whiteboard". You get a pen, a highlighter, an eraser, eight colours, undo and as many pages as you like; she writes and draws next to you. Make it white, dark, a school blackboard, a notebook or a night sky, with dots, a grid or lines. Closing it keeps everything, and one button saves all pages as a PDF.
- **A desk for your PDFs.** Say "put this PDF on the desk". The page lies large in front of you both, with free space next to it: she highlights, fills in answers by hand and draws beside it, and so can you. It is all there next time, and your file is never changed.
- **She knows when to use them.** Ask something small and she explains it right where you are. Ask for a whole unit and she takes you to the board by herself.
- **Write maths like on paper.** Real powers, stacked fractions, roots and integrals in her handwriting, and she says them in words: "e to the x".
- **Study any PDF with you.** Open it in Chrome, Edge or Acrobat. She knows every page, highlights the exact words, writes answers next to them by hand, and goes to the right page. The marks stay on the words when you scroll and are there next time. Your PDF file itself is never changed.
- **Hand you the pen.** When she asks you to draw it back, she looks at what you drew, tells you what you got right, and fixes the exact spot that is wrong.
- **Quizzes that stick.** Answer with buttons, out loud, or by drawing. When you miss something, she remembers it and asks you again after 10 minutes, then a day, then longer.
- **Natural conversation.** Talk over her whenever a question pops up; she stops immediately and listens.
- **Small tasks on your PC.** Ask her to open a site or set a timer. Anything risky asks for your permission first.

</details>

## Setup

You need Windows 10 or 11, about 3 GB of free disk space, and a microphone. Headphones work best so her voice does not leak back into your mic.

1. Download the project folder and unzip it somewhere you can find it.
2. Right-click `setup.ps1` and choose **Run with PowerShell**.
3. Wait for setup to finish installing what Penny needs. It downloads about 1 GB.
4. Penny opens and asks which AI should think for her. The easiest is **Connect OpenRouter**: sign in, click Authorize, done.
5. Say "Hey Penny, explain this."

To pick another model later, right-click her icon by the clock and choose "Change model".

<details>
<summary><b>Which AI to connect, and what it costs</b></summary>

**Penny works best with Claude.** She was built and tested with Claude Sonnet, and it is picked for you when you connect.

Penny needs an AI model to think. You choose, and you can change it at any time (right-click her icon by the clock, then Settings).

| Option | How | Cost |
| --- | --- | --- |
| **OpenRouter** (easiest) | Click Connect and sign in. One account for Claude, GPT, Gemini and many more | You pay for what you use; a few models are free |
| **Anthropic, OpenAI or Google** | Paste an API key | You pay for what you use |
| **Ollama** | Install it and pick a model that can see pictures | Free, and nothing leaves your PC. Needs a strong PC |

As a rough idea: with Claude Sonnet a question costs about one cent, so an hour of studying is around fifty cents. Smaller models cost much less. Set a spending limit on your account to be safe.

A Claude or ChatGPT *subscription* does not work here. Their makers do not allow other apps to use it.

</details>

## How finished is this?

This is an early version, made for Windows 10 and 11.

- Works best with Claude: that is what she was built and tested with, on one PC.
- GPT, Gemini and local models can be connected, but nobody has tried a whole lesson with them yet. Connecting through OpenRouter or a key was only checked with stand-ins. Please open an issue if something does not work.
- Penny listens to English.

<details>
<summary><b>Things to say</b></summary>

| Say this | What Penny does |
| --- | --- |
| "Hey Penny, explain this" | Looks at what is on your screen and talks you through it while drawing |
| "Take me to the blackboard" | Opens a full-screen blackboard, notebook, or night sky |
| "Quiz me on this" | Asks questions you can answer by clicking, speaking, or drawing |
| "Set a timer for 10 minutes" | Starts a timer on your PC |
| "Open ..." | Opens a website for you |

</details>

## Privacy

- **Hearing and speaking stay on your PC.** Penny listens with NVIDIA Parakeet and speaks with Kokoro right on your machine. The sound of your voice is never sent anywhere.
- **What the model gets.** When you talk to Penny, the words you said (as text), the last few minutes of your conversation, the text of the PDF in front of you and, when your question seems to need it, a picture of your screen go to the model you chose. Say "Penny" once to start: from then on you talk normally, and she goes on listening for a minute and a half after each answer (15 minutes on the blackboard or in a PDF). While the pencil is on your screen, she is listening, and something you say to someone else in the room can be sent too. After that nothing is sent until you say "Penny" again. If you never want to say her name, switch on "Always listen" in the settings; it uses more tokens and sends more of what is said around you.
- **Risky actions ask first.** Before doing anything sensitive on your PC, Penny checks with you.

<details>
<summary><b>Questions people ask</b></summary>

### She does not hear me

Check that your microphone is selected and unmuted in Windows. Headphones help a lot, especially when you want to talk over Penny while she is speaking.

### She is slow

Hearing and speaking run on your own PC, and replies come from the model you chose. A cloud model is usually faster than a local Ollama model on an older PC, and closing heavy apps frees up memory for voice and local models.

### Can she do my homework?

Penny is built to help you understand the work, not just hand over answers. She explains step by step, lets you draw or say your own attempt, shows what is right and what needs fixing, and comes back to quiz you on the parts you missed.

</details>

## How to help

Penny is open source. If you run into a bug, have an idea for a study world or lesson tool, or want to fix something in the code, open an issue or a pull request on GitHub.

## Licence and thanks

Penny is released under the MIT licence.

Penny would not exist without two open-source projects, both under the MIT licence:

- **[Open Skydive](https://github.com/Anil-matcha/open-skydive)** by Anil Matcha and contributors: the voice-and-screen agent this project started from.
- **[Freefall](https://github.com/walidboulanouar/freefall)** by Walid Boulanouar and contributors: the engine inside Penny that sees the screen and works the mouse and keyboard (in `src/freefall`).

Like them, Penny is an open-source alternative to OpenAI Skydive, made for learning. She is an independent project and has nothing to do with OpenAI.

Her ears and voice: local speech powered by [NVIDIA Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) (CC BY 4.0) and [Kokoro](https://github.com/thewh1teagle/kokoro-onnx).
