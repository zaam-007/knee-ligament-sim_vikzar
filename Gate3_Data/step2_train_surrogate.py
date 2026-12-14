"""Gate 3 Step 2: Train, benchmark, and evaluate fast Level-3 ACL load surrogate models
on held-out OpenCap subjects from the 336-case OpenSim physics dataset.

Outputs:
  - Model comparison & wearable sensor ablation CSVs
  - Named worst-case held-out predictions CSV
  - Parity, physics-sweep, and ablation/importance plots
  - Saved winning surrogate model (.pkl) + latency benchmark vs OpenSim
"""

import os
import pickle
import time
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


DATA_CSV = r"C:\VIKZ\Gate3_Data\gate3_physics_dataset.csv"
RES_DIR = r"C:\VIKZ\Gate3_Data\gate3_results"

FULL_FEATURES = [
    "mass_kg",
    "height_m",
    "speed_mps",
    "cut_angle_deg",
    "fatigue",
    "knee_flex_deg",
    "f_comp_N",
    "f_ant_N",
    "m_valgus_Nm",
    "m_ir_Nm",
    "quad_act",
]

WEARABLE_TIERS = {
    "1_Shin_Only_Proxy": ["mass_kg", "height_m", "speed_mps", "f_comp_N"],
    "2_Shin_Plus_EMG": ["mass_kg", "height_m", "speed_mps", "f_comp_N", "quad_act", "fatigue"],
    "3_Shin_Thigh_EMG": [
        "mass_kg",
        "height_m",
        "speed_mps",
        "cut_angle_deg",
        "knee_flex_deg",
        "peak_valgus_deg",
        "peak_rot_deg",
        "quad_act",
        "fatigue",
    ],
    "4_Full_Physics_Inputs": FULL_FEATURES,
}


def build_models():
    """Return candidate fast surrogate regressors."""
    return {
        "Ridge": make_pipeline(StandardScaler(), Ridge(alpha=1.0)),
        "RandomForest": RandomForestRegressor(n_estimators=300, min_samples_leaf=2, random_state=42, n_jobs=-1),
        "HistGBR": HistGradientBoostingRegressor(
            max_iter=300, max_depth=5, learning_rate=0.05, min_samples_leaf=8, random_state=42
        ),
        "MLP": make_pipeline(
            StandardScaler(),
            MLPRegressor(hidden_layer_sizes=(64, 32), max_iter=2000, random_state=42, early_stopping=True),
        ),
    }


def risk_tier(acl_n):
    """Map peak ACL load (N) to biomechanical risk tier."""
    return np.where(acl_n < 400.0, "Low (<400 N)", np.where(acl_n < 800.0, "Moderate (400-800 N)", "High (>=800 N)"))


def eval_predictions(y_true, y_pred):
    """Compute regression and risk-tier metrics."""
    resid = y_pred - y_true
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    mae = float(mean_absolute_error(y_true, y_pred))
    mape = float(np.mean(np.abs(resid) / np.maximum(y_true, 50.0)) * 100.0)
    r2 = float(r2_score(y_true, y_pred))
    band_95 = float(1.96 * np.std(resid))
    tier_acc = float(np.mean(risk_tier(y_true) == risk_tier(y_pred)) * 100.0)
    return {
        "mae_N": mae,
        "rmse_N": rmse,
        "mape_pct": mape,
        "r2": r2,
        "band95_N": band_95,
        "tier_acc_pct": tier_acc,
    }


def plot_physics_sweep(df, out_path):
    """Plot physics dataset patterns across cut angle, speed, knee flexion, and fatigue."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8))

    sc = ax1.scatter(
        df["cut_angle_deg"],
        df["peak_acl_N"],
        c=df["speed_mps"],
        cmap="viridis",
        alpha=0.75,
        edgecolors="k",
        linewidths=0.3,
        s=38,
    )
    cbar = plt.colorbar(sc, ax=ax1)
    cbar.set_label("Speed (m/s)")
    ax1.axhline(400, color="gray", linestyle=":", lw=1.0)
    ax1.axhline(800, color="crimson", linestyle="--", lw=1.0, label="High load threshold (800 N)")
    ax1.set_title("OpenSim Peak ACL Load: Running (0°) vs Cutting (15°–60°)", fontsize=10.5, fontweight="bold")
    ax1.set_xlabel("Cut Angle (deg)  [0° = Straight Running]")
    ax1.set_ylabel("Peak ACL Force (N)")
    ax1.legend(fontsize=8, loc="upper left")
    ax1.grid(alpha=0.3)

    df_plot = df.copy()
    df_plot["FatigueState"] = np.where(df_plot["fatigue"] >= 0.5, "Fatigued (>=0.5)", "Fresh (<0.5)")
    flex_vals = sorted(df_plot["knee_flex_deg"].unique())
    width = 0.35
    x = np.arange(len(flex_vals))
    for offset, label, color in [(-width / 2, "Fresh (<0.5)", "#1f77b4"), (width / 2, "Fatigued (>=0.5)", "#d62728")]:
        sub = df_plot[df_plot["FatigueState"] == label]
        means = [sub[sub["knee_flex_deg"] == d]["peak_acl_N"].mean() for d in flex_vals]
        sds = [sub[sub["knee_flex_deg"] == d]["peak_acl_N"].std() for d in flex_vals]
        ax2.bar(x + offset, means, yerr=sds, width=width, capsize=3, color=color, alpha=0.85, label=label)

    ax2.set_xticks(x)
    ax2.set_xticklabels([f"{d}°" for d in flex_vals])
    ax2.set_title("Peak ACL Load by Knee Flexion Angle & Fatigue", fontsize=10.5, fontweight="bold")
    ax2.set_xlabel("Stance Knee Flexion Angle")
    ax2.set_ylabel("Peak ACL Force (N, mean ± SD)")
    ax2.legend(fontsize=8)
    ax2.grid(axis="y", alpha=0.3)

    fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def plot_parity_and_residuals(test_df, best_name, metrics, out_path):
    """Plot held-out predicted vs OpenSim ACL load and per-subject residuals."""
    y_true = test_df["peak_acl_N"].values
    y_pred = test_df["pred_acl_N"].values
    resid = y_pred - y_true

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 5.0))
    lim = max(y_true.max(), y_pred.max()) * 1.06

    ax1.plot([0, lim], [0, lim], "k--", lw=1.6, label="Perfect match (y = x)")
    ax1.fill_between(
        [0, lim],
        [max(0, -metrics["band95_N"]), lim - metrics["band95_N"]],
        [metrics["band95_N"], lim + metrics["band95_N"]],
        color="#1f77b4",
        alpha=0.14,
        label=f"±95% band (±{metrics['band95_N']:.1f} N)",
    )
    cuts = test_df["maneuver"] == "cutting"
    ax1.scatter(y_true[~cuts], y_pred[~cuts], color="#2ca02c", s=45, alpha=0.85, label="Running (0°)")
    ax1.scatter(y_true[cuts], y_pred[cuts], color="#d62728", s=45, alpha=0.85, label="Cutting (15°–60°)")

    worst3 = test_df.assign(abs_err=np.abs(resid)).sort_values("abs_err", ascending=False).head(3)
    for _, wr in worst3.iterrows():
        ax1.annotate(
            wr["case_id"].replace("G3_", ""),
            (wr["peak_acl_N"], wr["pred_acl_N"]),
            xytext=(6, -6),
            textcoords="offset points",
            fontsize=7.5,
            color="#333333",
        )

    ax1.set_title(
        f"Held-Out Subjects Parity ({best_name})\nRMSE={metrics['rmse_N']:.1f} N, MAE={metrics['mae_N']:.1f} N, R²={metrics['r2']:.3f}",
        fontsize=10.5,
        fontweight="bold",
    )
    ax1.set_xlabel("OpenSim Physics ACL Load (N)")
    ax1.set_ylabel("Surrogate Predicted ACL Load (N)")
    ax1.set_xlim(0, lim)
    ax1.set_ylim(0, lim)
    ax1.legend(fontsize=8, loc="upper left")
    ax1.grid(alpha=0.3)

    subjs = sorted(test_df["subject"].unique())
    subj_resids = [resid[test_df["subject"] == s] for s in subjs]
    ax2.boxplot(subj_resids, tick_labels=subjs, showfliers=True)
    ax2.axhline(0.0, color="k", linestyle="--", lw=1.2)
    ax2.set_title("Held-Out Prediction Residuals (Pred - OpenSim) by Subject", fontsize=10.5, fontweight="bold")
    ax2.set_xlabel("Held-Out Test Subject")
    ax2.set_ylabel("Residual Error (N)")
    ax2.tick_params(axis="x", rotation=25)
    ax2.grid(axis="y", alpha=0.3)

    fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def plot_ablation_and_importance(ablation_df, imp_df, out_path):
    """Plot wearable sensor tier ablation RMSE and permutation feature importance."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.6))

    y_pos = np.arange(len(ablation_df))
    colors = ["#7f7f7f", "#ff7f0e", "#1f77b4", "#2ca02c"]
    bars = ax1.barh(y_pos, ablation_df["rmse_N"], color=colors[: len(ablation_df)], alpha=0.9)
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(ablation_df["tier"])
    ax1.invert_yaxis()
    ax1.set_xlabel("Held-Out Test RMSE (N)  [Lower is better]")
    ax1.set_title("Wearable Sensor Ablation (Held-Out Subjects)", fontsize=10.5, fontweight="bold")
    ax1.grid(axis="x", alpha=0.3)
    for bar, r2 in zip(bars, ablation_df["r2"]):
        ax1.text(bar.get_width() + 3, bar.get_y() + bar.get_height() / 2, f"{bar.get_width():.1f} N (R²={r2:.2f})", va="center", fontsize=8)
    ax1.set_xlim(0, ablation_df["rmse_N"].max() * 1.28)

    y_imp = np.arange(len(imp_df))
    ax2.barh(y_imp, imp_df["importance_mean"], xerr=imp_df["importance_std"], color="#1f77b4", alpha=0.88, capsize=3)
    ax2.set_yticks(y_imp)
    ax2.set_yticklabels(imp_df["feature"])
    ax2.invert_yaxis()
    ax2.set_xlabel("RMSE Increase When Shuffled (N)")
    ax2.set_title("Permutation Feature Importance (Held-Out Subjects)", fontsize=10.5, fontweight="bold")
    ax2.grid(axis="x", alpha=0.3)

    fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def main():
    os.makedirs(RES_DIR, exist_ok=True)
    df = pd.read_csv(DATA_CSV)
    df = df[df["sim_ok"] == True].copy().reset_index(drop=True)

    train_df = df[df["split"] == "train"].copy().reset_index(drop=True)
    test_df = df[df["split"] == "test"].copy().reset_index(drop=True)
    assert set(train_df["subject"]).isdisjoint(set(test_df["subject"])), "Subject leakage detected!"

    print(f"Loaded {len(df)} valid physics cases: {len(train_df)} train ({train_df['subject'].nunique()} subj), {len(test_df)} held-out test ({test_df['subject'].nunique()} subj)")
    print(f"OpenSim runtime median={df['sim_time_s'].median():.2f}s, mean={df['sim_time_s'].mean():.2f}s per case")
    print(f"Peak ACL range: {df['peak_acl_N'].min():.1f} - {df['peak_acl_N'].max():.1f} N (mean {df['peak_acl_N'].mean():.1f} N)")

    X_train = train_df[FULL_FEATURES]
    y_train = train_df["peak_acl_N"].values
    groups_train = train_df["subject"].values
    X_test = test_df[FULL_FEATURES]
    y_test = test_df["peak_acl_N"].values

    gkf = GroupKFold(n_splits=5)
    model_rows = []
    fitted_models = {}

    for name, model in build_models().items():
        cv_rmses = []
        for tr_i, va_i in gkf.split(X_train, y_train, groups_train):
            m_cv = build_models()[name]
            m_cv.fit(X_train.iloc[tr_i], y_train[tr_i])
            preds_va = m_cv.predict(X_train.iloc[va_i])
            cv_rmses.append(float(np.sqrt(mean_squared_error(y_train[va_i], preds_va))))

        model.fit(X_train, y_train)
        t0 = time.perf_counter()
        for _ in range(50):
            y_pred = model.predict(X_test)
        inf_ms = ((time.perf_counter() - t0) / 50.0) / len(X_test) * 1000.0

        mets = eval_predictions(y_test, y_pred)
        model_rows.append(
            {
                "model": name,
                "cv5_rmse_N": round(float(np.mean(cv_rmses)), 2),
                **{k: round(v, 3) for k, v in mets.items()},
                "latency_ms_per_case": round(inf_ms, 5),
            }
        )
        fitted_models[name] = (model, y_pred, mets)

    comp_df = pd.DataFrame(model_rows).sort_values("rmse_N").reset_index(drop=True)
    comp_df.to_csv(os.path.join(RES_DIR, "surrogate_model_comparison.csv"), index=False)

    best_name = comp_df.iloc[0]["model"]
    best_model, best_pred, best_mets = fitted_models[best_name]
    with open(os.path.join(RES_DIR, "best_acl_surrogate.pkl"), "wb") as f:
        pickle.dump({"model_name": best_name, "features": FULL_FEATURES, "model": best_model}, f)

    # Save held-out predictions and worst 10 cases by name
    test_out = test_df.copy()
    test_out["pred_acl_N"] = np.round(best_pred, 2)
    test_out["resid_N"] = np.round(best_pred - y_test, 2)
    test_out["abs_err_N"] = np.round(np.abs(best_pred - y_test), 2)
    test_out["true_tier"] = risk_tier(y_test)
    test_out["pred_tier"] = risk_tier(best_pred)
    test_out.to_csv(os.path.join(RES_DIR, "heldout_predictions.csv"), index=False)

    worst_df = test_out.sort_values("abs_err_N", ascending=False).head(10)[
        ["case_id", "subject", "maneuver", "speed_mps", "cut_angle_deg", "fatigue", "knee_flex_deg", "peak_acl_N", "pred_acl_N", "resid_N", "abs_err_N"]
    ]
    worst_df.to_csv(os.path.join(RES_DIR, "worst_cases_heldout.csv"), index=False)

    # Wearable sensor ablation using the same model family (HistGBR / RandomForest)
    ablation_rows = []
    for tier_name, feat_cols in WEARABLE_TIERS.items():
        m_tier = build_models()[best_name]
        m_tier.fit(train_df[feat_cols], y_train)
        p_tier = m_tier.predict(test_df[feat_cols])
        tm = eval_predictions(y_test, p_tier)
        ablation_rows.append({"tier": tier_name, "n_features": len(feat_cols), **{k: round(v, 3) for k, v in tm.items()}})
    ablation_df = pd.DataFrame(ablation_rows)
    ablation_df.to_csv(os.path.join(RES_DIR, "wearable_sensor_ablation.csv"), index=False)

    # Permutation importance on held-out subjects (RMSE drop)
    perm = permutation_importance(
        best_model, X_test, y_test, scoring="neg_root_mean_squared_error", n_repeats=20, random_state=42
    )
    imp_df = (
        pd.DataFrame(
            {
                "feature": FULL_FEATURES,
                "importance_mean": perm.importances_mean,
                "importance_std": perm.importances_std,
            }
        )
        .sort_values("importance_mean", ascending=False)
        .reset_index(drop=True)
    )
    imp_df.to_csv(os.path.join(RES_DIR, "feature_importance.csv"), index=False)

    # Plots
    plot_physics_sweep(df, os.path.join(RES_DIR, "gate3_physics_sweep_overview.png"))
    plot_parity_and_residuals(test_out, best_name, best_mets, os.path.join(RES_DIR, "gate3_surrogate_parity_and_worst.png"))
    plot_ablation_and_importance(ablation_df, imp_df, os.path.join(RES_DIR, "gate3_ablation_and_importance.png"))

    print(f"\n=== SURROGATE MODEL COMPARISON (Held-Out Subjects, n={len(test_df)}) ===")
    print(comp_df.to_string(index=False))
    print("\n=== WEARABLE SENSOR ABLATION (Held-Out Subjects) ===")
    print(ablation_df.to_string(index=False))
    print("\n=== TOP 5 WORST HELD-OUT CASES BY NAME ===")
    print(worst_df.head(5).to_string(index=False))


if __name__ == "__main__":
    main()
