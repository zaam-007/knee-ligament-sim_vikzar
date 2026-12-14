"""Step 4: Evaluate OpenSim IMU IK outputs against Gait120-EMG reference kinematics.

Generates:
  - Per-trial and aggregated angle-error tables (RMSE, Bias, Dynamic RMSE, Peak Error, Pearson r)
  - Per-subject breakdown (S001-S005) and named worst-case list
  - Diagnostic plots (waveform overlays, worst-case & drift-over-time, per-subject RMSE bars)
"""

import glob
import os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


REF_ROOT = r"C:\VIKZ\Gate2_Data\Gait120-EMG\Gait120_001_to_010"
IMU_OUT_ROOT = r"C:\VIKZ\Gate2_Data\imu_ik_out"
RES_DIR = r"C:\VIKZ\Gate2_Data\gate2_results"

COORDS = [
    "knee_angle_r",
    "knee_angle_l",
    "hip_flexion_r",
    "hip_flexion_l",
    "hip_adduction_r",
    "hip_adduction_l",
    "hip_rotation_r",
    "hip_rotation_l",
    "ankle_angle_r",
    "ankle_angle_l",
    "pelvis_tilt",
    "pelvis_list",
    "pelvis_rotation",
]

PRIMARY_COORDS = [
    "knee_angle_r",
    "hip_flexion_r",
    "hip_adduction_r",
    "hip_rotation_r",
    "ankle_angle_r",
    "knee_angle_l",
    "hip_flexion_l",
    "ankle_angle_l",
    "pelvis_tilt",
]


def read_mot(path):
    """Read an OpenSim .mot file and return (columns, data_array)."""
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    h = next(i for i, l in enumerate(lines) if l.strip() == "endheader")
    cols = lines[h + 1].strip().split("\t")
    rows = [
        [float(x) for x in r.strip().split("\t")]
        for r in lines[h + 2 :]
        if r.strip()
    ]
    return cols, np.asarray(rows, dtype=np.float64)


def compute_metrics(t_ref, x_ref, t_imu, x_imu, wrap_360=False):
    """Interpolate IMU signal onto reference timestamps and compute error metrics."""
    xi = np.interp(t_ref, t_imu, x_imu)
    diff = xi - x_ref
    if wrap_360:
        diff = (diff + 180.0) % 360.0 - 180.0
        xi_aligned = x_ref + diff
    else:
        xi_aligned = xi

    rmse = float(np.sqrt(np.mean(diff ** 2)))
    bias = float(np.mean(diff))
    dyn_rmse = float(np.std(diff))
    peak_err = float(abs(np.max(np.abs(xi_aligned)) - np.max(np.abs(x_ref))))
    r = float(np.corrcoef(xi_aligned, x_ref)[0, 1]) if np.std(xi_aligned) > 1e-8 and np.std(x_ref) > 1e-8 else np.nan
    return rmse, bias, dyn_rmse, peak_err, r, diff


def evaluate_mode(mode):
    """Evaluate all paired IMU IK vs reference trials for 'clean' or 'noisy'."""
    imu_files = sorted(glob.glob(os.path.join(IMU_OUT_ROOT, mode, "S*", "Trial*", "Step*_imu_ik.mot")))
    records = []
    knee_r_errors = {}

    for imu_path in imu_files:
        rel = os.path.relpath(imu_path, os.path.join(IMU_OUT_ROOT, mode))
        subj, trial, fname = rel.split(os.sep)
        step_label = fname.replace("_imu_ik.mot", "").lower()  # e.g., step01
        ref_path = os.path.join(REF_ROOT, subj, "JointAngle", "LevelWalking", trial, f"{step_label}.mot")

        c_ref, d_ref = read_mot(ref_path)
        c_imu, d_imu = read_mot(imu_path)
        t_ref, t_imu = d_ref[:, 0], d_imu[:, 0]

        for coord in COORDS:
            sign = -1.0 if coord in ("knee_angle_r", "knee_angle_l") else 1.0
            x_ref = d_ref[:, c_ref.index(coord)] * sign
            x_imu = d_imu[:, c_imu.index(coord)]
            wrap = coord.startswith("pelvis_")
            rmse, bias, dyn_rmse, peak_err, r, diff = compute_metrics(t_ref, x_ref, t_imu, x_imu, wrap_360=wrap)

            records.append(
                {
                    "mode": mode,
                    "subject": subj,
                    "trial": trial,
                    "step": step_label,
                    "case_id": f"{subj}/{trial}/{step_label}",
                    "coord": coord,
                    "rmse_deg": rmse,
                    "bias_deg": bias,
                    "dyn_rmse_deg": dyn_rmse,
                    "peak_err_deg": peak_err,
                    "pearson_r": r,
                }
            )
            if coord == "knee_angle_r":
                # Resample error onto normalized 0-100% step phase for drift visualization
                phase_grid = np.linspace(0.0, 1.0, 100)
                t_norm = (t_ref - t_ref[0]) / max(t_ref[-1] - t_ref[0], 1e-9)
                knee_r_errors[f"{subj}/{trial}/{step_label}"] = np.interp(phase_grid, t_norm, np.abs(diff))

    df = pd.DataFrame(records)
    summary = (
        df.groupby("coord", sort=False)
        .agg(
            n_trials=("rmse_deg", "count"),
            rmse_mean=("rmse_deg", "mean"),
            rmse_sd=("rmse_deg", "std"),
            bias_mean=("bias_deg", "mean"),
            dyn_rmse_mean=("dyn_rmse_deg", "mean"),
            peak_err_mean=("peak_err_deg", "mean"),
            r_mean=("pearson_r", "mean"),
        )
        .reset_index()
    )
    return df, summary, knee_r_errors


def plot_waveform_overlay(out_path):
    """Plot unseen S001/Trial02/step01 Reference vs Clean IMU vs Noisy IMU."""
    subj, trial, step = "S001", "Trial02", "step01"
    ref_p = os.path.join(REF_ROOT, subj, "JointAngle", "LevelWalking", trial, f"{step}.mot")
    cln_p = os.path.join(IMU_OUT_ROOT, "clean", subj, trial, "Step01_imu_ik.mot")
    nsy_p = os.path.join(IMU_OUT_ROOT, "noisy", subj, trial, "Step01_imu_ik.mot")

    c_ref, d_ref = read_mot(ref_p)
    c_cln, d_cln = read_mot(cln_p)
    c_nsy, d_nsy = read_mot(nsy_p)
    t_pct = 100.0 * (d_ref[:, 0] - d_ref[0, 0]) / (d_ref[-1, 0] - d_ref[0, 0])

    plot_joints = [
        ("knee_angle_r", "Right Knee Flexion (knee_angle_r)", True),
        ("hip_flexion_r", "Right Hip Flexion (hip_flexion_r)", False),
        ("ankle_angle_r", "Right Ankle Dorsiflexion (ankle_angle_r)", False),
        ("hip_adduction_r", "Right Hip Adduction (hip_adduction_r)", False),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(11, 7), sharex=True)
    for ax, (coord, title, neg_ref) in zip(axes.ravel(), plot_joints):
        xr = d_ref[:, c_ref.index(coord)] * (-1.0 if neg_ref else 1.0)
        xc = np.interp(d_ref[:, 0], d_cln[:, 0], d_cln[:, c_cln.index(coord)])
        xn = np.interp(d_ref[:, 0], d_nsy[:, 0], d_nsy[:, c_nsy.index(coord)])

        ax.plot(t_pct, xr, "k-", lw=2.2, label="Optical Reference")
        ax.plot(t_pct, xc, "--", color="#1f77b4", lw=1.8, label="Synthetic IMU (Clean)")
        ax.plot(t_pct, xn, "-", color="#d62728", lw=1.6, alpha=0.85, label="Synthetic IMU (Noisy)")
        ax.set_title(title, fontsize=10, fontweight="bold")
        ax.set_ylabel("Angle (deg)")
        ax.grid(alpha=0.3)

    axes[1, 0].set_xlabel("Step Cycle (%)")
    axes[1, 1].set_xlabel("Step Cycle (%)")
    axes[0, 0].legend(fontsize=8, loc="best")
    fig.suptitle(f"Gate 2 Kinematics Validation: {subj} {trial} {step} (Unseen Trial)", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def plot_worst_and_drift(df_noisy, knee_r_errors, out_path):
    """Plot worst-case knee_angle_r overlay alongside normalized-time error band across all 45 trials."""
    worst_row = df_noisy[df_noisy["coord"] == "knee_angle_r"].sort_values("rmse_deg", ascending=False).iloc[0]
    subj, trial, step = worst_row["subject"], worst_row["trial"], worst_row["step"]
    step_cap = step.capitalize()

    ref_p = os.path.join(REF_ROOT, subj, "JointAngle", "LevelWalking", trial, f"{step}.mot")
    nsy_p = os.path.join(IMU_OUT_ROOT, "noisy", subj, trial, f"{step_cap}_imu_ik.mot")
    c_ref, d_ref = read_mot(ref_p)
    c_nsy, d_nsy = read_mot(nsy_p)
    t_pct = 100.0 * (d_ref[:, 0] - d_ref[0, 0]) / (d_ref[-1, 0] - d_ref[0, 0])
    xr = -d_ref[:, c_ref.index("knee_angle_r")]
    xn = np.interp(d_ref[:, 0], d_nsy[:, 0], d_nsy[:, c_nsy.index("knee_angle_r")])

    err_mat = np.vstack(list(knee_r_errors.values()))
    mean_err = err_mat.mean(axis=0)
    sd_err = err_mat.std(axis=0)
    worst_curve = knee_r_errors[worst_row["case_id"]]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.5))
    ax1.plot(t_pct, xr, "k-", lw=2.2, label="Optical Reference")
    ax1.plot(t_pct, xn, "-", color="#d62728", lw=1.8, label="Synthetic IMU (Noisy)")
    ax1.set_title(
        f"Worst-Case Knee Flexion: {worst_row['case_id']}\nRMSE = {worst_row['rmse_deg']:.2f} deg, r = {worst_row['pearson_r']:.3f}",
        fontsize=10,
        fontweight="bold",
    )
    ax1.set_xlabel("Step Cycle (%)")
    ax1.set_ylabel("Knee Flexion (deg)")
    ax1.grid(alpha=0.3)
    ax1.legend(fontsize=8)

    phase = np.linspace(0, 100, err_mat.shape[1])
    ax2.plot(phase, mean_err, color="#1f77b4", lw=2.0, label="Mean |Error| (45 trials)")
    ax2.fill_between(phase, np.maximum(0, mean_err - sd_err), mean_err + sd_err, color="#1f77b4", alpha=0.2, label="±1 SD")
    ax2.plot(phase, worst_curve, color="#d62728", lw=1.4, linestyle="--", label=f"Worst ({worst_row['case_id']})")
    ax2.axhline(5.0, color="gray", linestyle=":", lw=1.2, label="5 deg target bound")
    ax2.set_title("Right Knee Absolute Error Across Step Cycle (Noisy)", fontsize=10, fontweight="bold")
    ax2.set_xlabel("Step Cycle (%)")
    ax2.set_ylabel("|IMU - Ref| Error (deg)")
    ax2.grid(alpha=0.3)
    ax2.legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def plot_subject_bars(df_noisy, out_path):
    """Plot per-subject RMSE mean ± SD for key lower-limb sagittal joints."""
    joints = ["knee_angle_r", "hip_flexion_r", "ankle_angle_r", "knee_angle_l"]
    sub = df_noisy[df_noisy["coord"].isin(joints)]
    piv_mean = sub.groupby(["subject", "coord"])["rmse_deg"].mean().unstack()[joints]
    piv_sd = sub.groupby(["subject", "coord"])["rmse_deg"].std().unstack()[joints]

    ax = piv_mean.plot(kind="bar", yerr=piv_sd, capsize=3, figsize=(9.5, 4.8), width=0.75)
    ax.axhline(5.0, color="gray", linestyle="--", lw=1.0, label="5 deg bound")
    ax.set_title("Gate 2 Per-Subject RMSE (Noisy Synthetic IMU vs Optical Reference)", fontsize=11, fontweight="bold")
    ax.set_ylabel("RMSE (deg)")
    ax.set_xlabel("Subject")
    ax.set_xticklabels(piv_mean.index, rotation=0)
    ax.grid(axis="y", alpha=0.3)
    ax.legend(fontsize=8, ncol=2)
    plt.tight_layout()
    plt.savefig(out_path, dpi=160)
    plt.close()


def main():
    os.makedirs(RES_DIR, exist_ok=True)
    df_clean, sum_clean, _ = evaluate_mode("clean")
    df_noisy, sum_noisy, knee_r_err_noisy = evaluate_mode("noisy")

    df_clean.to_csv(os.path.join(RES_DIR, "per_trial_errors_clean.csv"), index=False)
    df_noisy.to_csv(os.path.join(RES_DIR, "per_trial_errors_noisy.csv"), index=False)
    sum_clean.to_csv(os.path.join(RES_DIR, "summary_table_clean.csv"), index=False)
    sum_noisy.to_csv(os.path.join(RES_DIR, "summary_table_noisy.csv"), index=False)

    # Per-subject summary for noisy primary joints
    subj_sum = (
        df_noisy[df_noisy["coord"].isin(["knee_angle_r", "hip_flexion_r", "hip_adduction_r", "ankle_angle_r", "knee_angle_l"])]
        .groupby(["subject", "coord"])["rmse_deg"]
        .agg(["mean", "std", "max"])
        .reset_index()
    )
    subj_sum.to_csv(os.path.join(RES_DIR, "subject_summary_noisy.csv"), index=False)

    # Top 5 worst knee_angle_r cases (noisy)
    worst_knee = (
        df_noisy[df_noisy["coord"] == "knee_angle_r"]
        .sort_values("rmse_deg", ascending=False)
        .head(5)[["case_id", "rmse_deg", "bias_deg", "dyn_rmse_deg", "peak_err_deg", "pearson_r"]]
    )
    worst_knee.to_csv(os.path.join(RES_DIR, "worst_cases_noisy.csv"), index=False)

    # Calibration-held-out (excluding Trial01/step01) summary for noisy
    heldout_noisy = df_noisy[df_noisy["trial"] != "Trial01"]
    sum_heldout = (
        heldout_noisy.groupby("coord", sort=False)
        .agg(
            n_trials=("rmse_deg", "count"),
            rmse_mean=("rmse_deg", "mean"),
            rmse_sd=("rmse_deg", "std"),
            bias_mean=("bias_deg", "mean"),
            dyn_rmse_mean=("dyn_rmse_deg", "mean"),
            peak_err_mean=("peak_err_deg", "mean"),
            r_mean=("pearson_r", "mean"),
        )
        .reset_index()
    )
    sum_heldout.to_csv(os.path.join(RES_DIR, "summary_table_noisy_heldout_trials.csv"), index=False)

    # Generate plots
    plot_waveform_overlay(os.path.join(RES_DIR, "gate2_waveform_overlay.png"))
    plot_worst_and_drift(df_noisy, knee_r_err_noisy, os.path.join(RES_DIR, "gate2_worst_case_and_drift.png"))
    plot_subject_bars(df_noisy, os.path.join(RES_DIR, "gate2_subject_rmse_bar.png"))

    print("=== CLEAN SYNTHETIC IMU SUMMARY (45 trials, S001-S005) ===")
    print(sum_clean[sum_clean["coord"].isin(PRIMARY_COORDS)].to_string(index=False, float_format=lambda x: f"{x:.2f}"))
    print("\n=== NOISY SYNTHETIC IMU SUMMARY (45 trials, S001-S005) ===")
    print(sum_noisy[sum_noisy["coord"].isin(PRIMARY_COORDS)].to_string(index=False, float_format=lambda x: f"{x:.2f}"))
    print("\n=== WORST 5 CASES (Noisy knee_angle_r RMSE) ===")
    print(worst_knee.to_string(index=False, float_format=lambda x: f"{x:.2f}"))


if __name__ == "__main__":
    main()
