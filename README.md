# LLM-Guided Autonomous Maze Drone — with a Fine-Tuned Gemma Model

A simulated DJI Mavic 2 Pro in **Webots** that finds its way out of a maze by asking a language model which way to go. The main part of the project is a **fine-tuned Gemma 3 1B** model that runs **fully offline on a laptop** (Ollama, no API key). A large cloud model (**Google Gemini**, with camera input) serves as the comparison baseline.

> 🇹🇷 Türkçe açıklama için: [README_TR.md](README_TR.md)

<!-- DEMO: docs/t2_gemma.gif eklenecek -->

**Headline results**
- Fine-tuning raised the small model's junction-decision accuracy from **40 % to 59 %** on unseen mazes (13 M of 1 B parameters trained with LoRA).
- The fine-tuned model runs locally, solved **3 of 4** test mazes and **beat Gemini on one of them**, using sensor text only (no camera).
- The Gemini baseline (sensors + wide-angle camera) solved **16 / 16** runs with **33 % fewer steps than the right-hand wall-following rule**.

---

## System overview

```mermaid
flowchart LR
    S[4 distance sensors] --> M[Map & dead-end analysis]
    C[Wide-angle camera] -.->|Gemini only| P
    M --> P[Prompt builder]
    P --> L{MODEL_TURU}
    L -->|yerel| G1[Fine-tuned Gemma 3 1B<br/>Ollama, local]
    L -->|gemini| G2[Gemini API]
    G1 -->|"direction (JSON)"| K[Cell-move controller]
    G2 -->|"direction (JSON)"| K
    K --> F[PID flight control]
    F --> D((Mavic 2 Pro))
    D --> S
    D --> C
```

1. **Flight control.** PID loops for altitude, roll, pitch and yaw (adapted from the Webots Mavic 2 Pro example) plus GPS position hold; each command moves exactly one 2 m cell.
2. **Perception.** Four distance sensors report open directions and corridor length; a ≈160° wide-angle camera is used by the Gemini baseline.
3. **Map and dead-end marking.** The controller records visited cells. Before each question it checks every open direction: *can the goal or an unexplored cell be reached from there without passing back through the current cell?* If not, the model is told that direction is a confirmed dead end, plus the list of directions still worth exploring.
4. **Decision.** The model is asked only at junctions and answers `{"yon": "...", "neden": "..."}`.

## 1) Fine-tuning Gemma 3 1B (main part)

<p align="center">
  <img src="docs/t4_gemma.gif" alt="Fine-tuned Gemma t4" width="560"><br>
  <em>Fine-tuned Gemma 3 1B running fully offline on maze t4 (text only, 52 steps). Video sped up 24×.</em>
</p>

Gemini cannot be fine-tuned on the free API, so I fine-tuned Google's open model **Gemma 3 1B** (text only).

**Pipeline**
1. **Data** — `araclar/ft_veri_uret.py` generates 1000 new random 7×7 mazes with the same generator (the 4 test mazes are excluded) and drives a virtual drone through them. At every junction it records **exactly the text the real drone sends** (sensors, visit counts, path, dead-end warning, goal coordinates) and labels it with the direction a **BFS planner that knows the full map** would take — imitation learning from a privileged teacher. The virtual drone sometimes follows a mistaken greedy policy so the model also sees recovery situations. Result: **5,587 training** and 222 validation examples. Runs in under a second, no Webots needed.
2. **Training** — `gemma_labirent_finetune.ipynb` on a free Kaggle T4 GPU with **Unsloth**: LoRA (r = 16), 1 epoch, loss only on the answer tokens. **13 M of 1 B parameters (1.3 %)** were trained; loss fell from 0.68 to 0.03.
3. **Deployment** — exported to GGUF Q8_0 (1.07 GB), loaded with `ollama create gemma-labirent -f Modelfile`, selected with `MODEL_TURU = "yerel"`. The controller sends the same prompt format used in training; no internet or API key is needed.

**Junction decision accuracy** (held-out mazes)

| Model | Accuracy |
|---|---|
| Random choice | ~35 % |
| Base Gemma 3 1B | 40.0 % |
| "Move toward the goal" heuristic | 59 % |
| **Fine-tuned Gemma 3 1B** | **59.2 %** |

**In the maze** (cell steps; decoding is deterministic, so one run per maze)

| Maze | Shortest | Right-hand rule | Gemini (camera + sensors, mean of 4) | **Fine-tuned Gemma (text only)** |
|---|---|---|---|---|
| t1 | 6 | 44 | **10** | 66 |
| t2 | 8 | **22** | 53.5 | **42** |
| t3 | 6 | **14** | 18 | loop (failed) |
| t4 | 6 | 50 | **6** | 52 |

**Maze t4 side by side**

| Gemini (camera + sensors): 6 steps, 3× speed | Fine-tuned Gemma (text only): 52 steps, 24× speed |
|---|---|
| <img src="docs/t4_gemini.gif" width="320"> | <img src="docs/t4_gemma.gif" width="320"> |

Without the camera, the small model cannot see the green goal straight ahead and explores the right half of the maze first.

**What I learned from fine-tuning**
- **It works on its own task:** 40 % → 59 %, well above chance. But that equals a simple greedy heuristic: the teacher's choice often depends on information the drone cannot observe (the rest of the map), which caps what any model can learn from this input.
- **Missing vision hurts:** where both directions look equally good by coordinates (t1 start) or the goal is straight ahead (t4), Gemini used the green goal in the camera image; the text-only model could not.
- **It beat Gemini on t2** (42 vs 53.5): it never misread the visit history, a mistake Gemini made in one run.
- **New failure mode — oscillation:** on t3 it bounced between two junctions whose directions both still led to unexplored cells. Dead-end marking cannot block this, and deterministic decoding repeats the same choice. A simple anti-oscillation guard or training data with more back-and-forth states would be the next step.

## 2) Gemini baseline (sensors + wide-angle camera)

<p align="center">
  <img src="docs/t4_gemini.gif" alt="Gemini t4" width="560"><br>
  <em>Gemini baseline on maze t4 (shortest path, 6 steps). Video sped up 3×.</em>
</p>

Before fine-tuning I built and tuned the system with `gemini-3.5-flash-lite`. Four 7×7 mazes, 4 runs each.

| Maze | Shortest | Right-hand rule | LLM baseline | **Final (4 runs)** | **Mean** |
|---|---|---|---|---|---|
| t1 | 6 | 44 | 10 | 10, 10, 10, 10 | **10** |
| t2 | 8 | **22** | 56 | 82, 44, 44, 44 | 53.5 |
| t3 | 6 | 14 | 78 | 30, 14, 14, 14 | 18 |
| t4 | 6 | 50 | 6 | 6, 6, 6, 6 | **6** |
| **Total** | 26 | 130 | 150 | | **87.5** |

| Variant | Total steps | Outcome |
|---|---|---|
| LLM baseline | 150 | Near-optimal on some mazes, very poor on others |
| + general strategy hint in the prompt | worse on 2/2 mazes | Dropped |
| + dead-end marking (first version) | 118 | Helped, but had a bug (see below) |
| **+ dead-end marking (fixed) + open-direction list** | **87.5** (mean of 4 runs) | Final |

I also compared five information levels; "sensors + one wide-angle image" matched taking a photo in every direction while being about 30 % faster.

**Findings**
- **Precise facts beat general advice.** A general strategy hint made the model worse; a concrete, verified fact ("east leads to a fully explored dead end") was followed every time.
- **Wrong "facts" are followed too.** The first dead-end implementation marked the only way back to unexplored space as a dead end and the drone looped forever. Symbolic pre-processing is powerful, but its bugs go straight into the model's decisions.
- **Greedy coordinate bias.** In t2 the goal coordinates point north but the only entrance is from the south; every model, including a larger Gemini, chose north first.
- **Bimodal results.** One critical junction decides the outcome (t2: 44 or 82, never in between), so single runs can mislead.

## Limitations

- Simulation only, 7×7 mazes.
- The models know the goal coordinates; the right-hand rule does not.
- The fine-tuned model sees text only; the Gemini baseline also sees the camera image.
- Free-tier Gemini API: busy (503) and quota (429) errors can force a fallback to a smaller model.

## Repository structure

```
llm_labirent_dron/
├── worlds/
│   ├── labirent.wbt                 # 5x5 maze
│   └── labirent_7x7_t1..t4.wbt      # 7x7 test mazes
├── controllers/hover_kontrol/
│   ├── hover_kontrol.py             # flight control, sensors, map, dead-end marking
│   ├── llm_karar.py                 # prompt, Gemini API and local Ollama model
│   └── llm_test.py                  # Gemini key and model check
├── araclar/
│   ├── labirent_uret.py             # random maze generator (growing tree + loops)
│   └── ft_veri_uret.py              # fine-tuning data generator (BFS teacher)
└── gemma_labirent_finetune.ipynb    # Kaggle notebook: LoRA fine-tuning + GGUF export
```

## Getting started

**Requirements:** [Webots R2025a](https://cyberbotics.com/), Python 3.10+ (tested with 3.12). No extra Python packages are needed for the drone.

**A) Fine-tuned local model (default)**
1. Install [Ollama](https://ollama.com/download).
2. Generate data: `python araclar/ft_veri_uret.py` → `ft_veri/`.
3. Upload `ft_veri/*.jsonl` as a Kaggle dataset, import `gemma_labirent_finetune.ipynb`, enable GPU and Internet, attach the dataset, *Run All*.
4. Download the `.gguf` file and `Modelfile` into `model/`, then run `ollama create gemma-labirent -f Modelfile` in that folder.
5. In `llm_karar.py` set `MODEL_TURU = "yerel"`, open `worlds/labirent_7x7_t1.wbt` in Webots (**Tools → Preferences → Python command** = your Python) and press ▶.

**B) Gemini baseline**
1. Get a free [Gemini API key](https://aistudio.google.com/apikey) and paste it into `controllers/hover_kontrol/api_anahtari.txt` (in `.gitignore`, never commit it).
2. Set `MODEL_TURU = "gemini"` and press ▶.

**Settings**

| Setting | Meaning |
|---|---|
| `MODEL_TURU` (`llm_karar.py`) | `"yerel"` (fine-tuned Gemma via Ollama) or `"gemini"` (API) |
| `MOD` | `"llm"`, `"sag_duvar"` (right-hand rule), `"klavye"` (keyboard), `"liste"` (fixed commands) |
| `BILGI_SEVIYESI` | Information sent to Gemini, 1–5 (5 = sensors + one wide-angle image) |
| `CIKMAZ_ISARETLE` | Dead-end marking on/off |
| `STRATEJI_UYARISI` | General strategy hint on/off (made results worse) |

**Generate a new maze:** `python araclar/labirent_uret.py --boyut 7 --tohum 5 --dongu 0.12 --cikis orta`

## Acknowledgements

- Flight controller adapted from the **Webots Mavic 2 Pro example controller** by Cyberbotics Ltd. (Apache License 2.0).
- **Gemma 3** by Google (Gemma Terms of Use), fine-tuned with **Unsloth** on **Kaggle**, served with **Ollama**.
- Baseline decisions with the **Google Gemini API**.

## License

MIT. See [LICENSE](LICENSE). Parts derived from the Webots example keep their original Apache 2.0 notice; the fine-tuned model weights are not included and follow the Gemma Terms of Use.
