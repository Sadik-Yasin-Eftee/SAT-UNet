"""
Smoke test — validates the full pipeline using tiny synthetic NIfTI data.
Tests fold D (Canon) specifically since that is the weakest fold.
No real dataset required. Completes in < 2 minutes.

Usage:
    python smoke_test.py
"""

import os, sys, json, tempfile, shutil
import numpy as np
from pathlib import Path

PASS = "[PASS]"
FAIL = "[FAIL]"
results = []

def check(label, fn):
    try:
        fn()
        print(f"  {PASS}  {label}")
        results.append((label, True, ""))
    except Exception as e:
        print(f"  {FAIL}  {label}")
        print(f"         {e}")
        results.append((label, False, str(e)))

# ── 1. Imports ────────────────────────────────────────────────────────────────
print("\n── Imports ───────────────────────────────────────────────────────────")

def _import_torch():
    import torch
    assert torch.cuda.is_available(), (
        f"CUDA not available — PyTorch: {torch.__version__}. "
        "Reinstall: pip install torch torchvision torchaudio "
        "--index-url https://download.pytorch.org/whl/cu132"
    )

check("torch (CUDA)",    _import_torch)
check("nibabel",         lambda: __import__("nibabel"))
check("scipy",           lambda: __import__("scipy.ndimage", fromlist=["distance_transform_edt"]))
check("scikit-image",    lambda: __import__("skimage"))
check("pandas",          lambda: __import__("pandas"))
check("matplotlib",      lambda: __import__("matplotlib"))
check("tqdm",            lambda: __import__("tqdm"))
check("SimpleITK",       lambda: __import__("SimpleITK"))

# ── 2. Import from train.py ───────────────────────────────────────────────────
print("\n── train.py components ───────────────────────────────────────────────")

sys.path.insert(0, str(Path(__file__).parent))
try:
    from train import (
        get_config, SATUNet, CombinedLoss, MnMsDataset,
        dice_score, hd95_score, evaluate, save_curves,
        build_dataloaders, discover_patients, preprocess,
    )
    print(f"  {PASS}  import from train.py")
    results.append(("import train.py", True, ""))
except Exception as e:
    print(f"  {FAIL}  import from train.py: {e}")
    results.append(("import train.py", False, str(e)))
    sys.exit(1)

# ── 3. Synthetic dataset ──────────────────────────────────────────────────────
print("\n── Synthetic dataset (fold D / Canon) ───────────────────────────────")

import nibabel as nib
import torch

TMP = Path(tempfile.mkdtemp(prefix="sat_smoke_"))

VENDOR_FULL = {"A": "Siemens", "B": "Philips", "C": "GE", "D": "Canon"}

def make_patient(root, pid, split="Training", labeled=True, n_t=25, ed=0, es=9):
    sub = root / split / ("Labeled" if labeled else "") / pid
    sub.mkdir(parents=True, exist_ok=True)
    # Ensure at least ED/ES frames have foreground labels
    vol = np.random.rand(32, 32, 4, n_t).astype(np.float32)
    lbl = np.zeros((32, 32, 4, n_t), dtype=np.float32)
    # Put foreground only at ED and ES frames so filter works
    for t in [ed, es]:
        lbl[:, :, :, t] = np.random.randint(0, 4, (32, 32, 4)).astype(np.float32)
        lbl[:, :, :, t] = np.clip(lbl[:, :, :, t], 1, 3)  # ensure foreground
    nib.save(nib.Nifti1Image(vol, np.eye(4)), str(sub / f"{pid}_sa.nii"))
    nib.save(nib.Nifti1Image(lbl, np.eye(4)), str(sub / f"{pid}_sa_gt.nii"))
    return pid

def _make_data():
    import pandas as pd
    rows = []

    # Training patients: A, B, C each have 3 patients (these train fold D)
    for v in ["A", "B", "C"]:
        for j in range(3):
            pid = f"P{v}{j:02d}"
            ed, es = j, j + 5
            make_patient(TMP, pid, split="Training", labeled=True,
                         n_t=25, ed=ed, es=es)
            rows.append({"code": pid, "Vendor": VENDOR_FULL[v],
                         "ED": ed, "ES": es})

    # Vendor D (Canon) patients go into Validation (as in real dataset)
    for j in range(3):
        pid = f"PD{j:02d}"
        ed, es = 10 + j, 5 + j
        make_patient(TMP, pid, split="Validation", labeled=True,
                     n_t=30, ed=ed, es=es)
        rows.append({"code": pid, "Vendor": VENDOR_FULL["D"],
                     "ED": ed, "ES": es})

    # Test patients: vendor D (Canon) — the held-out fold
    for j in range(2):
        pid = f"TD{j:02d}"
        ed, es = 15, 8
        make_patient(TMP, pid, split="Testing", labeled=False,
                     n_t=30, ed=ed, es=es)
        rows.append({"code": pid, "Vendor": VENDOR_FULL["D"],
                     "ED": ed, "ES": es})

    # CSV must have 'code', 'Vendor', 'ED', 'ES' columns
    pd.DataFrame(rows).to_csv(TMP / "vendors.csv", index=False)

check("create synthetic NIfTI + CSV with ED/ES", _make_data)

# ── 4. discover_patients ──────────────────────────────────────────────────────
print("\n── discover_patients ─────────────────────────────────────────────────")

patients = {}
def _discover():
    global patients
    patients = discover_patients(str(TMP))
    assert len(patients) > 0, "No patients found"
    by_vendor = {}
    for info in patients.values():
        by_vendor.setdefault(info['vendor'], 0)
        by_vendor[info['vendor']] += 1
    print(f"         {len(patients)} patients: {by_vendor}")
    # Confirm ED/ES frames were picked up
    sample = next(iter(patients.values()))
    assert 'ed' in sample, "ED frame not stored in patient dict"
    assert 'es' in sample, "ES frame not stored in patient dict"
    print(f"         sample patient ED={sample['ed']}  ES={sample['es']}")

check("discover_patients (with ED/ES frames)", _discover)

# ── 5. Config + dataloaders for fold D ───────────────────────────────────────
print("\n── Config & dataloaders (fold=D) ─────────────────────────────────────")

cfg = get_config("D", fast_mode=True)   # ← fold D
cfg["data_root"]   = str(TMP)
cfg["ckpt_dir"]    = str(TMP / "ckpts")
cfg["results_dir"] = str(TMP / "results")
cfg["epochs"]      = 2
cfg["batch_size"]  = 2
cfg["img_size"]    = 32        # small for speed; real run uses 256
cfg["use_amp"]     = torch.cuda.is_available()
cfg["num_workers"] = 0         # keep workers=0 in test to avoid pickling overhead

os.makedirs(cfg["ckpt_dir"],    exist_ok=True)
os.makedirs(cfg["results_dir"], exist_ok=True)

train_loader = val_loader = test_loader = None

def _dataloaders():
    global train_loader, val_loader, test_loader
    train_loader, val_loader, test_loader = build_dataloaders(cfg, patients)
    assert len(train_loader.dataset) > 0, "train dataset is empty"
    assert len(test_loader.dataset)  > 0, "test dataset is empty — Canon patients missing"
    print(f"         train={len(train_loader.dataset)}  "
          f"val={len(val_loader.dataset)}  "
          f"test={len(test_loader.dataset)} slices")

check("build_dataloaders (fold D)", _dataloaders)

# ── 6. Model forward pass ─────────────────────────────────────────────────────
print("\n── Model ─────────────────────────────────────────────────────────────")

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
model  = None

def _model_build():
    global model
    model = SATUNet(in_c=1, num_classes=4, base=16, adaptive_tv=True, attn_ch=8).to(DEVICE)
    n = sum(p.numel() for p in model.parameters())
    print(f"         {n/1e6:.3f}M params  device={DEVICE}")

check("SATUNet build", _model_build)

def _forward():
    x   = torch.randn(2, 1, 32, 32).to(DEVICE)
    out = model(x)
    assert "logits"     in out, "missing logits"
    assert "weight_map" in out, "missing weight_map"
    assert out["logits"].shape == (2, 4, 32, 32)

check("forward pass", _forward)

# ── 7. Loss (Dice + CE + TV) ──────────────────────────────────────────────────
print("\n── Loss ──────────────────────────────────────────────────────────────")

def _loss():
    criterion = CombinedLoss(cfg)
    x   = torch.randn(2, 1, 32, 32).to(DEVICE)
    lbl = torch.randint(0, 4, (2, 32, 32)).to(DEVICE)
    out = model(x)
    L   = criterion(out, lbl)
    assert "total" in L and "dice" in L and "ce" in L and "tv" in L
    assert L["total"].item() > 0
    print(f"         total={L['total'].item():.4f}  "
          f"dice={L['dice'].item():.4f}  "
          f"ce={L['ce'].item():.4f}  "
          f"tv={L['tv'].item():.4f}")

check("CombinedLoss (dice+ce+tv)", _loss)

# ── 8. Mini training loop ─────────────────────────────────────────────────────
print("\n── Mini training loop (2 epochs, fold D) ─────────────────────────────")

def _train_loop():
    from train import run_epoch, quick_val_dice, WarmupCosineLR, build_state, save_ckpt

    criterion = CombinedLoss(cfg)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
    scheduler = WarmupCosineLR(optimizer, 1, 2, 1e-3)
    scaler    = torch.cuda.amp.GradScaler(enabled=cfg["use_amp"])

    for epoch in range(2):
        scheduler.step(epoch)
        tr = run_epoch(model, train_loader, criterion, optimizer,
                       scaler, DEVICE, cfg, training=True)
        vl = run_epoch(model, val_loader, criterion, optimizer,
                       scaler, DEVICE, cfg, training=False)
        vd = quick_val_dice(model, val_loader, DEVICE, cfg)
        print(f"         ep{epoch+1}  "
              f"train={tr['total']:.4f}  val={vl['total']:.4f}  dice={vd:.4f}")

    state = build_state(model, optimizer, scaler, 1, 0.5,
                        {"train_loss":[0.5,0.4], "val_loss":[0.5,0.4],
                         "val_dice":[0.3,0.4],   "lr":[1e-3,5e-4]},
                        0, cfg)
    save_ckpt(state, cfg, "D", "best")

check("2-epoch training loop + checkpoint save (fold D)", _train_loop)

# ── 9. Evaluate ───────────────────────────────────────────────────────────────
print("\n── Evaluate ──────────────────────────────────────────────────────────")

def _evaluate():
    res = evaluate(model, test_loader, cfg, DEVICE)
    print(f"         Mean DSC={res['Mean_DSC']:.4f}  HD95={res['Mean_HD95']:.2f}")

check("evaluate dice + hd95 (Canon test set)", _evaluate)

# ── 10. Results JSON + curves ─────────────────────────────────────────────────
print("\n── Results & curves ──────────────────────────────────────────────────")

def _save_results():
    dummy = {
        "fold": "D", "vendor": "Canon", "best_val_dice": 0.75,
        "epochs_trained": 2,
        "LV":  {"DSC": 0.86, "HD95": 3.4},
        "MYO": {"DSC": 0.77, "HD95": 6.3},
        "RV":  {"DSC": 0.61, "HD95": 10.9},
        "Mean_DSC": 0.75, "Mean_HD95": 6.9,
    }
    p = os.path.join(cfg["results_dir"], "fold_D_results.json")
    with open(p, "w") as f:
        json.dump(dummy, f, indent=2)
    assert os.path.exists(p)

check("save results JSON (fold D)", _save_results)

def _curves():
    history = {"train_loss": [0.9, 0.8], "val_loss": [0.9, 0.8],
               "val_dice":   [0.2, 0.3], "lr":       [1e-3, 5e-4]}
    save_curves(history, 0.3, cfg)

check("save training curves PNG", _curves)

# ── 11. summary_results.py ────────────────────────────────────────────────────
print("\n── summary_results.py ────────────────────────────────────────────────")

def _summary():
    src  = Path(__file__).parent / "summary_results.py"
    code = src.read_text(encoding="utf-8")
    code = code.replace(
        "str(Path(__file__).parent / 'Results')",
        f"r'{cfg['results_dir']}'"
    )
    exec(compile(code, str(src), "exec"), {})

check("summary_results.py (patched path)", _summary)

# ── Cleanup ───────────────────────────────────────────────────────────────────
shutil.rmtree(TMP, ignore_errors=True)

# ── Final report ──────────────────────────────────────────────────────────────
print("\n" + "═" * 55)
passed = sum(1 for _, ok, _ in results if ok)
total  = len(results)
print(f"  Result: {passed}/{total} checks passed")
if passed == total:
    print("  All good — safe to run:  python train.py --fold D --full")
else:
    print("  Fix failing checks before training.")
    for label, ok, msg in results:
        if not ok:
            print(f"    FAIL: {label}")
            print(f"          {msg}")
print("═" * 55)
