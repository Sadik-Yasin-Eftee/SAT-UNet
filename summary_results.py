"""
Run this after all 4 folds to print the LODO summary table.
Usage: python summary_results.py
"""
import os, json, glob
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

RESULTS_DIR = str(Path(__file__).parent / 'Results')
VENDOR_NAME = {'A':'Siemens','B':'Philips','C':'GE','D':'Canon'}

result_files = sorted(glob.glob(os.path.join(RESULTS_DIR, 'fold_*_results.json')))

if not result_files:
    print("No result files found. Run train.py for all 4 folds first.")
else:
    all_res = {}
    for fp in result_files:
        with open(fp) as f:
            r = json.load(f)
        all_res[r['fold']] = r

    print(f"Results found for folds: {sorted(all_res.keys())}\n")

    rows = []
    for fid in sorted(all_res):
        r = all_res[fid]
        rows.append({
            'Fold':     f"{fid} ({r.get('vendor','?')})",
            'LV DSC':   f"{r['LV']['DSC']:.4f}",
            'MYO DSC':  f"{r['MYO']['DSC']:.4f}",
            'RV DSC':   f"{r['RV']['DSC']:.4f}",
            'Mean DSC': f"{r['Mean_DSC']:.4f}",
            'HD95(mm)': f"{r['Mean_HD95']:.2f}",
        })
    print(pd.DataFrame(rows).to_string(index=False))

    if len(all_res) == 4:
        lv   = np.array([all_res[k]['LV']['DSC']  for k in all_res])
        myo  = np.array([all_res[k]['MYO']['DSC'] for k in all_res])
        rv   = np.array([all_res[k]['RV']['DSC']  for k in all_res])
        mean = np.array([all_res[k]['Mean_DSC']   for k in all_res])
        hd   = np.array([all_res[k]['Mean_HD95']  for k in all_res])

        print(f"\n{'═'*48}")
        print(f"  LODO Summary — Mean ± Std (4 folds)")
        print(f"{'─'*48}")
        print(f"  LV  DSC  : {lv.mean():.4f}  ±  {lv.std():.4f}")
        print(f"  MYO DSC  : {myo.mean():.4f}  ±  {myo.std():.4f}")
        print(f"  RV  DSC  : {rv.mean():.4f}  ±  {rv.std():.4f}")
        print(f"  Mean DSC : {mean.mean():.4f}  ±  {mean.std():.4f}")
        print(f"  HD95     : {hd.mean():.2f}   ±  {hd.std():.2f}  mm")
        print(f"{'═'*48}")

        fig, axes = plt.subplots(1, 2, figsize=(13, 5))
        fig.suptitle('LODO Results — SAT-UNet', fontsize=13, fontweight='bold')

        x     = np.arange(4)
        w     = 0.25
        folds = sorted(all_res.keys())
        ax    = axes[0]
        ax.bar(x-w, [all_res[k]['LV']['DSC']  for k in folds], w, label='LV',  color='#4C72B0', alpha=0.85)
        ax.bar(x,   [all_res[k]['MYO']['DSC'] for k in folds], w, label='MYO', color='#DD8452', alpha=0.85)
        ax.bar(x+w, [all_res[k]['RV']['DSC']  for k in folds], w, label='RV',  color='#55A868', alpha=0.85)
        ax.set_xticks(x)
        ax.set_xticklabels([f"{k}\n({VENDOR_NAME[k]})" for k in folds])
        ax.set_ylim(0.5, 1.0); ax.set_ylabel('Dice Score')
        ax.set_title('Per-Fold Per-Class Dice'); ax.legend(); ax.grid(axis='y', alpha=0.3)

        means_v = [lv.mean(), myo.mean(), rv.mean(), mean.mean()]
        stds_v  = [lv.std(),  myo.std(),  rv.std(),  mean.std()]
        bars = axes[1].bar(['LV','MYO','RV','Mean'], means_v, yerr=stds_v,
                           capsize=7, color=['#4C72B0','#DD8452','#55A868','#C44E52'],
                           alpha=0.85, error_kw={'linewidth':2})
        axes[1].set_ylim(0.5, 1.0); axes[1].set_ylabel('Dice Score')
        axes[1].set_title('Mean ± Std (all 4 folds)'); axes[1].grid(axis='y', alpha=0.3)
        for bar, v in zip(bars, means_v):
            axes[1].text(bar.get_x()+bar.get_width()/2, bar.get_height()+0.008,
                         f'{v:.3f}', ha='center', va='bottom', fontsize=10, fontweight='bold')

        plt.tight_layout()
        out = os.path.join(RESULTS_DIR, 'lodo_summary.png')
        plt.savefig(out, dpi=150, bbox_inches='tight')
        plt.show()
        print(f"\n✓ Summary chart saved → {out}")
