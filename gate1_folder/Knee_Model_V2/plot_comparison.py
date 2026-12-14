import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

BASE = r"C:\VIKZ\Knee_Model_V2"

def read_sto_mot(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    hdr = next(i for i, l in enumerate(lines) if l.strip().lower() == "endheader")
    return pd.read_csv(path, sep=r"\s+", skiprows=hdr + 1)

# 1. Load Passive Flexion (use py_verify_out if you ran day2_reproduce_verify.py, else Passive_Flexion root)
pf_dir = os.path.join(BASE, "Passive_Flexion", "py_verify_out")
if not os.path.exists(os.path.join(pf_dir, "Runner18_ForceReporter_forces.sto")):
    pf_dir = os.path.join(BASE, "Passive_Flexion")

pf_forces = read_sto_mot(os.path.join(pf_dir, "Runner18_ForceReporter_forces.sto"))
pf_states = read_sto_mot(os.path.join(pf_dir, "Runner18_states_degrees.mot"))

# Align states to force timestamps
pf_angle = np.interp(
    pf_forces["time"],
    pf_states["time"],
    pf_states["/jointset/knee_r/knee_angle_r/value"],
)
# Skip t < 0.05 s settling artifact
mask_pf = pf_forces["time"] > 0.05
pf_acl_tot = pf_forces["aACL"] + pf_forces["pACL"]

# 2. Load AP Laxity (0 to 90 deg)
angles = [0, 15, 30, 45, 60]
ap_peak_acl = []

fig, axes = plt.subplots(1, 2, figsize=(13, 5))

# Left plot: AP Laxity Total ACL Force vs Time for each flexion angle
for deg in angles:
    f_path = os.path.join(BASE, "AP_Laxity", f"ap{deg}_sim_ForceReporter_forces.sto")
    ap_f = read_sto_mot(f_path)
    mask = ap_f["time"] > 0.05
    tot_acl = ap_f["aACL"] + ap_f["pACL"]
    axes[0].plot(ap_f["time"][mask], tot_acl[mask], label=f"{deg}°")
    ap_peak_acl.append(tot_acl[mask].max())

axes[0].set_title("AP Laxity: Total ACL Force vs Time")
axes[0].set_xlabel("Time (s)")
axes[0].set_ylabel("Total ACL Force (N)")
axes[0].legend(title="Knee Flexion")
axes[0].grid(True, alpha=0.3)

# Right plot: Passive Flexion ACL Force vs Knee Angle + AP Laxity Peak ACL Force
axes[1].plot(
    pf_angle[mask_pf],
    pf_acl_tot[mask_pf],
    label="Passive Flexion (continuous)",
    linewidth=2,
)
axes[1].plot(
    angles,
    ap_peak_acl,
    "o--",
    label="AP Laxity (peak at each angle)",
    linewidth=2,
)
axes[1].set_title("Passive Flexion vs AP Laxity: ACL Force by Knee Angle")
axes[1].set_xlabel("Knee Flexion Angle (deg)")
axes[1].set_ylabel("Total ACL Force (N)")
axes[1].legend()
axes[1].grid(True, alpha=0.3)

plt.tight_layout()
plt.savefig(os.path.join(BASE, "passive_vs_ap_acl.png"), dpi=150)
plt.show()