# Video Analyzing Tool

Turns a video of manual work into a time study: every step with its start, end, name and category (**VA**, **ENVA** or **NVA**), as a web page, an Excel file and a printable report.

It runs on a normal Windows laptop. No cloud, no paid service, and the videos never leave the computer.

![A result page, with made-up data](docs/result.png)

*The picture shows made-up data.*

> **Status: research prototype.** On videos it had never seen, the category was right about 70% of the time. A person should check the steps before the numbers are used.

## What it does

| Category | Meaning |
|---|---|
| **VA**, value added | a tool works on the product: staple, screw, nail, cut, tape, box |
| **ENVA**, essential but not value added | needed handling: placing, aligning, folding, loading the gun, moving material |
| **NVA**, not value added | away from the station, waiting, searching, idle |

- **Finds the steps** and names them, for example "Stapling fabric along edge".
- **Marks what it is not sure of**, so a person knows which steps to look at first.
- **Separates observed time and cycle time**, for one or more pieces.
- **Lists areas of improvement**: where time is lost, how often, an idea, and the most that could be saved.
- **Compares** two videos of the same job, and **balances a line** against the takt time.
- **Learns the rules from people**: when an engineer changes a rule on the website, it counts at once for every video.
- **Measures itself**: steps checked by a person give a score of how often the tool was right.

It was built for furniture work: cladding, carpentry, binding and packing.

## How it works

```mermaid
flowchart LR
    V[Video] --> F[Picture every 0.5 s]
    V --> S[Sound]
    F --> A[SigLIP 2<br>the scene and the hands]
    F --> B[DINOv2<br>shapes and objects]
    F --> C[RT-DETR v2<br>people]
    F --> M[Motion]
    A & B & C & M & S --> T[MS-TCN<br>time-aware network]
    T --> K[VA / ENVA / NVA<br>every half second]
    K --> Q[Qwen3-VL 2B<br>names each step]
    Q --> R[Rules<br>engineer, tools, parts]
    R --> O[Web page, Excel, report]
```

1. **Look and listen.** Twice a second, ready-made models turn the picture and the sound into 3,240 numbers. These models are used as they are.
2. **Decide.** A small time-aware network (MS-TCN), trained on labelled videos, reads the whole sequence and gives each half second an action and a category. One picture is often not enough: holding a staple gun looks the same just before and during stapling.
3. **Describe.** Qwen3-VL 2B, fine-tuned with LoRA and stored in 8 bit, looks at four pictures of each step and writes its name. Where step 2 is less than 60% sure, it also decides the category.
4. **Apply the rules.** Fixed rules come last: what the engineer decided, which tools belong to the job, and which parts the product has. Steps checked by a person are never changed.

## Results

20 videos, 132 minutes, 19 jobs. Each job was scored by a model that had not seen it in training. The number is the share of time with the right category.

| Method | Right |
|---|---|
| Always saying "VA" (the score to beat) | 54.4% |
| Logistic regression on pictures and sound | 62.2% |
| MS-TCN | 65.5% |
| MS-TCN with upright video, people tracking and actions | 67.9% |
| **The same, with Qwen3-VL where it is less than 60% sure** | **70.4%** |

What to know about these numbers:

- **The labels are not perfect.** They were drafted by an AI tool, not with a stopwatch. In a blind check of 36 moments, about 3 in 4 were right, which limits how high any score can go.
- **Results differ by video**, from 46% to 86% for the network alone.
- **New products are harder.** The training videos show bed parts only. On chair videos the category was right only 37% of the time.
- **Step names are less reliable than categories.** By eye, about 14 of 21 random steps were described correctly.
- V-JEPA 2, a video model, was also tested. It added almost nothing, so it is left out.

## What is not in this repository

The videos, the label sheets and the **trained weights** are private and not included. The website starts without them, but it cannot analyse a video until you train the network on your own labelled videos (see below).

## Setup

You need Windows 10 or 11, Python 3.12 and about 16 GB of RAM. An Intel graphics chip makes it faster but is not required.

```bat
git clone https://github.com/Yagneshbalineni77/Video-Analyzing-Tool.git
cd Video-Analyzing-Tool
SETUP.bat
.venv\Scripts\python.exe code\get_models.py
```

`SETUP.bat` makes a private Python environment and installs the packages. `get_models.py` downloads the public models (about 0.5 GB) into `models\`.

Then start the website with `START WEBSITE.bat`. It opens http://127.0.0.1:8770 and can only be reached from the same computer. There is no sign-in, so do not open it to a network as it is.

## Train it on your own videos

1. Put the videos and their label sheets into `data\`. The format is described in [data/README.md](data/README.md).
2. Run `python kaggle\make_data_zip.py` and upload `kaggle\data.zip` to Kaggle as a **private** dataset.
3. Open `kaggle\train.ipynb` on Kaggle with GPU T4 x2, add the dataset, and run it. Put `final_model.pt` from its results into `models\`. The website can now analyse videos, with general step names.
4. Optional, for detailed step names: run `kaggle\describe.ipynb` the same way and unpack its results. Then run:

```bat
.venv\Scripts\python.exe code\get_models.py --describer
.venv\Scripts\python.exe kaggle\install_describer.py <results folder> <score in %>
```

The first command downloads another 2.5 GB. The detailed names need about 3.3 GB of free memory. With less, the website uses the general names and says so.

Tools and parts that are new to your factory go into `app\engine\tools.py` and `rules\products.json`. The products in this repository are examples.

## Folders

| Folder | Contents |
|---|---|
| `app` | the website: `app.py` (server and queue), `engine\` (video to steps to Excel), `web\` (the pages, plain HTML, CSS and JavaScript) |
| `code` | experiments on the laptop, `get_models.py`, and two helpers: `pick_videos.py` sorts a big folder of videos by filming quality, `from_phone.py` copies videos from a phone over Wi-Fi |
| `kaggle` | training on a free GPU. Edit the `.py` files, then run the `build_*.py` files to make the notebooks again |
| `rules` | the products and their parts |
| `data`, `models` | empty here, see the README in each |

## Tests

```bat
.venv\Scripts\python.exe app\test_site.py
```

This checks the logic of the website, the rules and the Excel file. It needs no models and no videos.

## Built with

Python, Flask, OpenVINO, PyTorch, PyAV, OpenCV and XlsxWriter.

| Model | Used for | Licence |
|---|---|---|
| [SigLIP 2 base](https://huggingface.co/google/siglip2-base-patch16-224) | the scene and the hands | Apache 2.0 |
| [DINOv2 small](https://huggingface.co/facebook/dinov2-small) | shapes and objects | Apache 2.0 |
| [RT-DETR v2](https://huggingface.co/PekingU/rtdetr_v2_r18vd) | finding people | Apache 2.0 |
| [Qwen3-VL 2B](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) | step names | Apache 2.0 |

## Next steps

- Train on sofa and chair videos, with labels checked by a person.
- Follow one worker when several are in the picture.
- Recognise small tools, such as scissors, more reliably.
