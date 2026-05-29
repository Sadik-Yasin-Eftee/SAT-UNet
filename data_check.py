"""
Data quality check — runs in < 1 minute.
Validates dataset structure, image stats, label distribution,
foreground filtering, and a mini forward pass before full training.

Usage:
    python data_check.py
"""

import sys, warnings
from pathlib import Path
import numpy as np
import nibabel as nib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

warnings.filterwarnings('ignore')
sys.path.insert(0, str(Path(__file__).parent))

VENDOR_NAME = {'A': 'Siemens', 'B': 'Philips', 'C': 'GE', 'D': 'Canon'}
DATA_ROOT   = Path(__file__).parent / 'Dataset' / 'MnM'
OUT_DIR     = Path(__file__).parent / 'data_check_output'
OUT_DIR.mkdir(exist_ok=True)

PASS = "[PASS]"
FAIL = "[FAIL]"
WARN = "[WARN]"

# ── 1. CSV: vendor + ED/ES frame lookup ───────────────────────────────────────
print("\n── 1. CSV & vendor assignment ────────────────────────────────────────")

csv_files = list(DATA_ROOT.rglob('*.csv'))
if not csv_files:
    print(f"  {FAIL}  No CSV found in {DATA_ROOT}")
    sys.exit(1)

df = pd.read_csv(csv_files[0])
print(f"  {PASS}  CSV loaded: {csv_files[0].name}  ({len(df)} rows)")

id_col  = next((c for c in df.columns if 'code' in c.lower() or 'id' in c.lower()), df.columns[0])
ven_col = next((c for c in df.columns if 'vendor' in c.lower()), None)
ed_col  = next((c for c in df.columns if c.strip().upper() == 'ED'), None)
es_col  = next((c for c in df.columns if c.strip().upper() == 'ES'), None)

if ven_col is None:
    print(f"  {FAIL}  No vendor column found"); sys.exit(1)

norm = {'SIEMENS':'A','PHILIPS':'B','GE':'C','CANON':'D',
        'A':'A','B':'B','C':'C','D':'D'}

vendor_lookup = {}
frame_lookup  = {}
unmapped      = []

for _, row in df.iterrows():
    pid = str(row[id_col]).strip()
    v   = str(row[ven_col]).strip().upper()
    mapped = norm.get(v)
    if mapped:
        vendor_lookup[pid] = mapped
    else:
        unmapped.append(v)
        vendor_lookup[pid] = 'A'
    if ed_col and es_col:
        try:
            frame_lookup[pid] = {'ed': int(row[ed_col]), 'es': int(row[es_col])}
        except (ValueError, TypeError):
            pass

counts = {v: sum(1 for x in vendor_lookup.values() if x == v) for v in 'ABCD'}
print(f"         Vendor counts from CSV:")
for v, n in counts.items():
    print(f"           {v} ({VENDOR_NAME[v]:8s}): {n} patients")

if unmapped:
    print(f"  {WARN}  {len(unmapped)} unmapped vendor values: {set(unmapped)}")
else:
    print(f"  {PASS}  All vendor values mapped correctly")

if frame_lookup:
    print(f"  {PASS}  ED/ES frame indices loaded for {len(frame_lookup)} patients")
else:
    print(f"  {WARN}  No ED/ES frame columns found — will default to frame 0")

# ── 2. Folder structure (Training + Validation + Testing) ─────────────────────
print("\n── 2. Folder structure ───────────────────────────────────────────────")

for split in ['Training', 'Validation', 'Testing']:
    p = DATA_ROOT / split
    if p.exists():
        n = sum(1 for x in p.rglob('*_sa.nii'))
        g = sum(1 for x in p.rglob('*_sa_gt.nii'))
        print(f"  {PASS}  {split}/  — {n} image files, {g} GT files")
    else:
        print(f"  {WARN}  {split}/ folder not found")

labeled = DATA_ROOT / 'Training' / 'Labeled'
if labeled.exists():
    n = sum(1 for x in labeled.iterdir() if x.is_dir())
    print(f"  {PASS}  Training/Labeled/ — {n} patient folders")

# ── 3. Collect patients from ALL labeled sources ───────────────────────────────
print("\n── 3. Sample data quality (2 patients per vendor) ───────────────────")

all_patients = {}  # vendor -> [patient_dir, ...]
for split in ['Training', 'Validation', 'Testing']:
    for sub in ['Labeled', '']:
        base = DATA_ROOT / split / sub if sub else DATA_ROOT / split
        if not base.exists(): continue
        for patient_dir in sorted(base.iterdir()):
            if not patient_dir.is_dir(): continue
            sa = sorted(patient_dir.glob('*_sa.nii'))
            gt = sorted(patient_dir.glob('*_sa_gt.nii'))
            if not sa or not gt: continue
            pid = patient_dir.name
            v   = vendor_lookup.get(pid, None)
            if v:
                all_patients.setdefault(v, []).append((pid, patient_dir))

print(f"         Labeled patients found across all splits:")
for v in 'ABCD':
    n = len(all_patients.get(v, []))
    flag = PASS if n > 0 else FAIL
    print(f"           {flag}  {v} ({VENDOR_NAME[v]:8s}): {n} patients")

# ── 4. Check 2 patients per vendor using correct ED frame ─────────────────────
slice_counts = {v: {'total': 0, 'fg': 0} for v in 'ABCD'}
class_pixels = {0: 0, 1: 0, 2: 0, 3: 0}
bad_patients = []

for vendor in 'ABCD':
    plist = all_patients.get(vendor, [])[:2]
    if not plist:
        print(f"  {FAIL}  No {VENDOR_NAME[vendor]} patients found")
        continue

    for pid, patient_dir in plist:
        sa_files = sorted(patient_dir.glob('*_sa.nii'))
        gt_files = sorted(patient_dir.glob('*_sa_gt.nii'))
        if not sa_files or not gt_files:
            bad_patients.append(pid); continue

        try:
            img = nib.load(str(sa_files[0])).get_fdata(dtype=np.float32)
            lbl = nib.load(str(gt_files[0])).get_fdata(dtype=np.float32).astype(np.int64)
        except Exception as e:
            print(f"  {FAIL}  {pid}: {e}"); bad_patients.append(pid); continue

        n_t = img.shape[3] if img.ndim == 4 else 1
        ed  = frame_lookup.get(pid, {}).get('ed', 0)
        ed  = min(ed, n_t - 1)

        # Use the correct ED frame
        vol   = img[..., ed] if img.ndim == 4 else img    # H W Z
        lbl_t = lbl[..., ed] if lbl.ndim == 4 else lbl

        p1, p99  = np.percentile(vol, 1), np.percentile(vol, 99)
        vol_norm = np.clip((vol - p1) / (p99 - p1 + 1e-8), 0, 1)

        n_slices = vol.shape[2]
        fg_slices = sum(1 for z in range(n_slices) if lbl_t[:,:,z].max() > 0)
        unique_labels = sorted(np.unique(lbl_t).tolist())

        slice_counts[vendor]['total'] += n_slices
        slice_counts[vendor]['fg']    += fg_slices
        for c in [0,1,2,3]:
            class_pixels[c] += int((lbl_t == c).sum())

        flag = PASS if max(unique_labels) > 0 else WARN
        print(f"  {flag}  {pid} ({VENDOR_NAME[vendor]}) | "
              f"shape={img.shape} | ED frame={ed} | "
              f"labels={unique_labels} | fg_slices={fg_slices}/{n_slices}")

if bad_patients:
    print(f"\n  {FAIL}  Unreadable: {bad_patients}")

# ── 5. Foreground slice filter stats ──────────────────────────────────────────
print("\n── 5. Foreground slice filter ────────────────────────────────────────")
for v in 'ABCD':
    t = slice_counts[v]['total']
    f = slice_counts[v]['fg']
    if t == 0: continue
    pct  = 100 * f / t
    flag = PASS if pct > 30 else WARN
    print(f"  {flag}  {VENDOR_NAME[v]:8s}: {f}/{t} slices have foreground ({pct:.0f}%)")

# ── 6. Class balance ──────────────────────────────────────────────────────────
print("\n── 6. Label class balance ────────────────────────────────────────────")
total_px = sum(class_pixels.values())
names = {0:'Background', 1:'LV', 2:'MYO', 3:'RV'}
for c, name in names.items():
    pct  = 100 * class_pixels[c] / max(total_px, 1)
    flag = WARN if (c > 0 and pct < 1) else PASS
    print(f"  {flag}  Class {c} ({name:10s}): {pct:5.1f}% of pixels")

# ── 7. Save sample slice images using correct ED frame ────────────────────────
print("\n── 7. Saving sample slice images ─────────────────────────────────────")

LABEL_COLORS = np.array([[0,0,0],[255,0,0],[0,255,0],[0,0,255]], dtype=np.uint8)

for vendor in 'ABCD':
    plist = all_patients.get(vendor, [])[:1]
    if not plist: continue
    pid, patient_dir = plist[0]
    sa_files = sorted(patient_dir.glob('*_sa.nii'))
    gt_files = sorted(patient_dir.glob('*_sa_gt.nii'))
    if not sa_files or not gt_files: continue

    img   = nib.load(str(sa_files[0])).get_fdata(dtype=np.float32)
    lbl   = nib.load(str(gt_files[0])).get_fdata(dtype=np.float32).astype(np.int64)
    n_t   = img.shape[3] if img.ndim == 4 else 1
    ed    = min(frame_lookup.get(pid, {}).get('ed', 0), n_t - 1)
    vol   = img[..., ed] if img.ndim == 4 else img
    lbl_t = lbl[..., ed] if lbl.ndim == 4 else lbl

    fg_per_slice = [(lbl_t[:,:,z] > 0).sum() for z in range(vol.shape[2])]
    best_z = int(np.argmax(fg_per_slice))

    p1, p99   = np.percentile(vol[:,:,best_z], 1), np.percentile(vol[:,:,best_z], 99)
    img_slice = np.clip((vol[:,:,best_z] - p1) / (p99 - p1 + 1e-8), 0, 1)
    lbl_slice = lbl_t[:,:,best_z]

    fig, axes = plt.subplots(1, 2, figsize=(8, 4))
    fig.suptitle(f"{pid} ({VENDOR_NAME[vendor]}) — ED frame {ed}, slice {best_z}", fontsize=11)
    axes[0].imshow(img_slice, cmap='gray'); axes[0].set_title('Image'); axes[0].axis('off')
    lbl_rgb = LABEL_COLORS[np.clip(lbl_slice, 0, 3)]
    axes[1].imshow(img_slice, cmap='gray')
    axes[1].imshow(lbl_rgb, alpha=0.5)
    axes[1].set_title('Label  R=LV  G=MYO  B=RV'); axes[1].axis('off')
    plt.tight_layout()
    out_path = OUT_DIR / f"sample_{vendor}_{pid}.png"
    plt.savefig(out_path, dpi=100, bbox_inches='tight')
    plt.close()
    print(f"  {PASS}  Saved → {out_path.name}")

# ── 8. Mini forward pass ──────────────────────────────────────────────────────
print("\n── 8. Mini forward pass (model + loss) ───────────────────────────────")
try:
    import torch
    from train import get_config, SATUNet, CombinedLoss

    cfg    = get_config('A', fast_mode=True)
    DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    model  = SATUNet(in_c=1, num_classes=4, base=64, adaptive_tv=True, attn_ch=16).to(DEVICE)
    crit   = CombinedLoss(cfg)

    x   = torch.randn(4, 1, 224, 224).to(DEVICE)
    lbl_t = torch.randint(0, 4, (4, 224, 224)).to(DEVICE)
    with torch.cuda.amp.autocast(enabled=torch.cuda.is_available()):
        out = model(x)
        L   = crit(out, lbl_t)

    print(f"  {PASS}  Forward pass OK | "
          f"total={L['total'].item():.4f}  "
          f"dice={L['dice'].item():.4f}  "
          f"ce={L['ce'].item():.4f}")
    print(f"  {PASS}  Device: {DEVICE}")
    if torch.cuda.is_available():
        mem = torch.cuda.memory_allocated() / 1e9
        print(f"  {PASS}  GPU memory used: {mem:.2f} GB")
except Exception as e:
    print(f"  {FAIL}  {e}")

# ── Summary ───────────────────────────────────────────────────────────────────
print("\n" + "═" * 55)
print(f"  Sample images saved to: {OUT_DIR}")
print(f"  Open the PNGs — labels must overlap the heart structures.")
if bad_patients:
    print(f"  WARNING: {len(bad_patients)} unreadable patient(s) — see above.")
print("═" * 55)
