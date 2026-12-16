# Vikzar Knee ACL Load Simulation Pipeline

End-to-end musculoskeletal simulation (`OpenSim` + `Knee_Model_V2`) and fast surrogate pipeline that estimates peak ACL load with a ±95% error band from public `OpenCap` recordings.

## Setup (5 min)
Requires **Miniconda / Anaconda** (Python 3.10+):
```bash
conda create -n vikzar_acl python=3.10 -y
conda activate vikzar_acl
pip install numpy pandas scikit-learn matplotlib pyyaml
```

## Run on Any Unseen Public OpenCap Recording (<2 sec)
Point `run_pipeline.py` at any OpenCap `.mot` file or trial/subject folder (or use the included `sample_data/`):
```bash
python run_pipeline.py --input sample_data --out gate4_output --compare-tiers
```
**Outputs:**
- Console summary: estimated peak ACL load (N & ×BW), ±95% error band, mechanical load tier (`Low` / `Moderate` / `High`), maneuver detection, and out-of-distribution warnings.
- `gate4_output/acl_estimate.json` & `gate4_output/acl_estimate_summary.png`

## Reproduce Held-Out Validation & Sensor Ablation (~10 sec)
Re-trains all surrogates on the 310 converged OpenSim cases (`23 train / 8 held-out test subjects`) and regenerates all CSV tables, models, and plots in `gate3_results/`:
```bash
python step2_train_surrogate.py --data gate3_physics_dataset.csv --out gate3_results
```
*(Optional: `step1_run_physics_sweep.py` reproduces the 310 OpenSim `Knee_Model_V2` simulations if OpenSim 4.6 is installed.)*

## Key Results (8 Held-Out Subjects, n = 80)
| Configuration | MAE (N) | RMSE (N) | R² | ±95% Band | Tier Acc |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Current (`2_Shin_Plus_EMG`) | 188.7 | 253.6 | 0.428 | ±497.0 N | 75.0% |
| **+ Thigh IMU (`3_Shin_Thigh_EMG`)** | **94.7** | **165.7** | **0.756** | **±324.6 N** | **90.0%** |
| Lab Upper Bound (`4_Full_Physics_Inputs`) | 65.5 | 106.7 | 0.899 | ±209.2 N | 97.5% |

**Hardware Recommendation:** **YES** — integrate a 6-axis MEMS IMU onto the existing thigh EMG strap PCB (~1–2 g, ~1–3% battery) to cut average ACL load error in half.

## Reports
- `reports/Vikzar_ACL_Executive_Memo.pdf` — 2-page non-engineer summary (trust boundaries & next steps)
- `reports/error_analysis.md` — held-out metrics & top 10 worst cases by name
- `reports/hardware_recommendation.md` — 1-IMU vs. 2-IMU sensitivity, 3D noise sweep & grams/battery trade-off
