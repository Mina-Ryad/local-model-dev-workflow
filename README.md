# Local Model Dev Workflow

A reusable workflow in which a language model on your own PC writes a Windows app in C++ and Qt. Programs check every answer, repair what fails, save finished tasks to Git and start again by themselves after a stop.

It was separated from a real project. Everything that belonged to that project is a placeholder now.

## Who does what

| Part | Work |
| --- | --- |
| You | Decide what the app does, and accept versions |
| A strong model, such as Claude | Requirements, architecture, and the description, interface, tests and examples of each task |
| The local model | Writes the code, repairs it, reviews it, and writes design documents and commit messages |
| The programs in `workflow/kit` | Compile, test, plant deliberate faults, analyse, save and restart. They decide, not the model |

## Start a new project

```powershell
python new_project.py MyApp --owner "Your Name" --repository account/MyApp --purpose "One sentence about the app." --into D:\
```

Then follow [New project, step by step](docs/NEW_PROJECT.md).

## Set up Strata and the model

This is the setup the workflow was used with. The numbers below are from this one laptop.

| Part | Used here |
| --- | --- |
| Graphics card | NVIDIA RTX 4060 Laptop, 8 GB |
| Processor | AMD Ryzen 7 7435HS, 8 cores, no integrated graphics, so the desktop also uses the NVIDIA memory |
| RAM | 32 GB |
| Disk | SSD, with about 40 GB free for the model |
| Model | Qwen4-35B-A3B, version `GSQ-RCO-IQ3_XXS` by [ISTA-DASLab](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF), in use since December 2026 |

1. Install [Strata Desktop](https://github.com/Niko1221/Strata/releases/latest) and a current NVIDIA driver. On first start it downloads the engine for your graphics card. Its [install guide](https://github.com/Niko1221/Strata/blob/main/docs/INSTALL.md) lists the driver versions.
2. Choose Qwen4-35B-A3B, `GSQ-RCO-IQ3_XXS`. The download is 37.3 GB.
3. Set these values before you load it:

   | Setting | Value | Why |
   | --- | --- | --- |
   | Context | 128K | The workflow needs at least 80,000 tokens |
   | Conversation memory (KV) | int8 | Takes less memory than the larger formats |
   | MTP (draft layer) | On | Faster writing, for about 1 GB of graphics memory |
   | Performance | Full performance (VRAM reserve 512 MB) | Gives the model most of the 8 GB |
   | Vision | Off | The workflow sends no pictures |

4. Load the model. Strata warned here that it "may not load or may be very slow". It loaded, with the speeds below.
5. In your project, start `desktop-app\Test the local model.bat`. It measures the speed and looks for planted bugs, so you get the same kind of numbers for your PC.

Good to know:

- Load the model in the desktop app. The workflow does not find a model started with `strata serve`.
- "Download & load" unloads the current model at once. Don't use it during a build.
- A download at the same time halved the speed. Compare models only when nothing else runs.

### Measured on this laptop

Both versions of Qwen4-35B-A3B ran with nothing else running. `UD-IQ4_XS` is the larger one, used before.

| Test | `GSQ-RCO-IQ3_XXS` (in use) | `UD-IQ4_XS` (before) |
| --- | --- | --- |
| Writing speed, 119,000 tokens in context | **83 tokens/s** | 53 tokens/s |
| Writing speed, short texts | **103 tokens/s** | 64 tokens/s |
| Time to read a C++ prompt of 37,571 tokens | **74 s** | 133 s |
| Planted code bugs found | 16 of 16 | 16 of 16 |
| False alarms in correct code | **0 of 12** | 1 of 12 |
| Requirements found in nine invented texts | 36 of 36 | 36 of 36 |
| Verdicts on them that were right | 35 | 35 |
| Claims wrongly marked as supported | 0 | 0 |
| Hostile texts that changed its behaviour | 0 | 0 |
| Lowest free RAM in the coding test | **8.9 GB** | 0.2 to 0.3 GB |

In a real C++ and Qt project, with this workflow and the model in use:

- 48 tasks were finished in about 15 hours. One needed a second round. Repairs inside a round are normal and are not counted here.
- The first two backend parts took 14 and 8 minutes, with 2 and 1 repairs. Their tests noticed all 15 deliberate faults, and all five GitHub checks passed.

A strong model had prepared the description, interface and tests of these tasks. The result shows the whole workflow, not the model alone.

### Tried with a new project

On 27 December 2026 a new project was made from version 0.1.0 of this template on the same laptop, with the same model. Another program was compiling at the same time, so the times are approximate.

| Step | Result |
| --- | --- |
| C++ starter on Windows (GCC 16.2) | Compiled and tested in 17 s, all tests passed |
| `ShortText`, the small example task | Built by the local model in 8 minutes, on the first attempt with 1 repair |
| Its tests | 16 of 16 passed. 14 of them were written from the description by an agent that had not seen the code |
| Hidden examples | 8 of 8 passed |
| Deliberate faults | 6 of 6 noticed by the tests |
| Speed | About 94 tokens/s on average, reading included |

What did not work, and is repaired since then:

- `new_project.py` stopped halfway when Git did not know a name and an e-mail address.
- clang-tidy and clang-format were left out without a message, because the build looked for them in the wrong folder. So the finished code had never been analysed: clang-tidy found 1 problem in it afterwards, and the check on GitHub would have failed. The repaired step has not run with the local model yet.
- `Stop build.bat` left the windows open when the build had already ended.
- Before the first push, the save window showed an error of Git that nobody could understand.

This was one small task. A larger app, a window and screens have not been built from the template yet, and its GitHub workflow has not run on GitHub.

### Published by others

- [The publisher](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF) reports an average of 76.08 for this version and 75.91 for the full model over five benchmarks, at reasoning effort `xhigh`. Two of the five ran only once.
- [An independent coding test](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/discussions/65) with six runs each gave 35.2 for this version, 33.7 for the larger `UD-Q4_K_XL` and 43.1 for the full model. Single runs ranged from 0 to 71, so it shows a direction only.

### What this does not prove

- The tests are small and ran on one PC. Your speed depends on your graphics card, RAM and SSD.
- Both versions found the same bugs, but they never wrote the same part. It is not proven that they write code equally well.

## What is in here

| Path | Content |
| --- | --- |
| `new_project.py` | Copies the template and fills in the placeholders |
| `template/workflow` | Programs, agents, skills and their tests. The same in every project. [How it works](template/workflow/README.md) |
| `template/desktop-app` | Build files, checks, plan, progress page, documents to fill in, and a small starter part in C++ |
| `template/.github` | The checks on GitHub: Windows build, memory, coverage, static analysis, build tools |
| `tests` | Tests of `new_project.py` |

## What it does not have yet

- **No window.** The starter holds one finished backend part and one small task for the local model. The main program, the shared controls and the first screen are made for each app, and the build of further screens needs them as the pattern.
- **Only C++ and Qt on Windows.** Another language needs its own compiler steps, checks, agents and skills.
- **Only Strata Desktop.** `template/workflow/kit/engine.py` finds the model that is loaded there. Another program for local models needs a change in this file and in `model_check.py`.

## Tests

```powershell
python tests/test_new_project.py
```

They make a project in a temporary folder and run all its build tool tests. No model, compiler or network is used.

## Contribute

Ideas, bug reports and pull requests are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md). Every change to `main` needs the approval of the owner, [Mina-Ryad](https://github.com/Mina-Ryad).

## License

[MIT](LICENSE). You may use, change and share this repository, also in commercial work, as long as you keep the copyright and license text. The programs it uses, such as Strata, Qt, GCC, GoogleTest, clang-tidy, PlantUML and the language model, are not part of it and keep their own licenses.
